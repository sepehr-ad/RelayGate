import ipaddress
import json
import logging
import time
import uuid
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .adapters.generic_http import GenericHttpAdapter, field_shape
from .config import get_settings
from .db import get_db
from .models import RequestLog, Route
from .security import decrypt_secret, request_ip, verify_client_key


router = APIRouter(prefix="/v1", tags=["gateway"])
settings = get_settings()
logger = logging.getLogger("relaygate.runtime")


def mask_receptor(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) < 7:
        return "***"
    return f"{value[:4]}***{value[-4:]}"


def source_allowed(source_ip: str, allowed_ips: list[str]) -> bool:
    if not allowed_ips:
        return True
    try:
        address = ipaddress.ip_address(source_ip)
        return any(address in ipaddress.ip_network(rule, strict=False) for rule in allowed_ips)
    except ValueError:
        return False


def record_request(
    db: Session,
    *,
    request_id: str,
    route: Route,
    source_ip: str,
    status: str,
    http_status: int,
    latency_ms: int,
    receptor: str | None = None,
    provider_status: str | None = None,
    provider_message_id: str | None = None,
    error_code: str | None = None,
    response_check: str | None = None,
    request_shape: dict[str, str] | None = None,
    outbound_shape: dict[str, str] | None = None,
    missing_fields: list[str] | None = None,
) -> None:
    db.add(
        RequestLog(
            request_id=request_id,
            route_id=route.id,
            route_slug=route.slug,
            client_name=route.client.name,
            provider_name=route.provider.name,
            source_ip=source_ip,
            receptor_masked=mask_receptor(receptor),
            status=status,
            http_status=http_status,
            provider_status=provider_status,
            provider_message_id=provider_message_id,
            latency_ms=latency_ms,
            error_code=error_code,
            response_check=response_check,
            request_shape=request_shape,
            outbound_shape=outbound_shape,
            missing_fields=missing_fields,
        )
    )
    db.commit()


async def decode_payload(request: Request, max_bytes: int) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="Request body is too large")
    content_type = request.headers.get("content-type", "").lower()
    try:
        if request.method in {"GET", "DELETE"} and not raw:
            parsed = {}
            for key, value in request.query_params.multi_items():
                if key not in parsed:
                    parsed[key] = value
                elif isinstance(parsed[key], list):
                    parsed[key].append(value)
                else:
                    parsed[key] = [parsed[key], value]
        elif "application/json" in content_type:
            parsed = json.loads(raw or b"{}")
        elif "application/x-www-form-urlencoded" in content_type:
            parsed = {key: values[-1] for key, values in parse_qs(raw.decode("utf-8"), keep_blank_values=True).items()}
        else:
            raise HTTPException(status_code=415, detail="Use JSON or application/x-www-form-urlencoded")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid request body")
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="Request body must be an object")
    return parsed


@router.api_route("/routes/{slug}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def execute_route(
    slug: str,
    request: Request,
    x_gateway_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    # The gateway owns this identifier. Accepting a caller-provided ID would let
    # a client intentionally reuse a unique value and disrupt request logging.
    request_id = str(uuid.uuid4())
    route = db.scalar(
        select(Route)
        .options(joinedload(Route.client), joinedload(Route.provider))
        .where(Route.slug == slug, Route.enabled.is_(True))
    )
    if not route or not route.client.enabled or not route.provider.enabled:
        raise HTTPException(status_code=404, detail="Route not found")

    source_ip = request_ip(request)
    if not source_allowed(source_ip, route.client.allowed_ips):
        record_request(db, request_id=request_id, route=route, source_ip=source_ip, status="rejected", http_status=403, latency_ms=int((time.perf_counter()-started)*1000), error_code="SOURCE_IP_DENIED")
        raise HTTPException(status_code=403, detail="Source IP is not allowed")
    if not x_gateway_key or not verify_client_key(x_gateway_key, route.client.api_key_hash):
        record_request(db, request_id=request_id, route=route, source_ip=source_ip, status="rejected", http_status=401, latency_ms=int((time.perf_counter()-started)*1000), error_code="INVALID_CLIENT_CREDENTIAL")
        raise HTTPException(status_code=401, detail="Invalid client credential")

    payload: dict[str, Any] = {}
    result = None
    recipient_field = route.recipient_field or "receptor"
    try:
        payload = await decode_payload(request, route.max_body_bytes)
        secret = decrypt_secret(route.provider.secret_encrypted)
        if route.provider.kind == "generic_http":
            result = await GenericHttpAdapter(settings.request_timeout_seconds).execute(
                base_url=route.provider.base_url,
                secret=secret,
                provider_config=route.provider.config,
                route=route,
                payload=payload,
            )
        else:
            raise HTTPException(status_code=500, detail="Provider adapter is unavailable")
    except HTTPException as exc:
        record_request(
            db,
            request_id=request_id,
            route=route,
            source_ip=source_ip,
            status="rejected" if exc.status_code in {400, 413, 415} else "failed",
            http_status=exc.status_code,
            latency_ms=int((time.perf_counter() - started) * 1000),
            receptor=str(payload.get(recipient_field, "")) or None,
            request_shape=field_shape(payload),
            error_code="INVALID_REQUEST",
        )
        raise
    except Exception:
        logger.exception("Gateway execution failed request_id=%s route=%s", request_id, route.slug)
        result = None

    latency_ms = int((time.perf_counter() - started) * 1000)
    success = bool(result and result.success)
    record_request(
        db,
        request_id=request_id,
        route=route,
        source_ip=source_ip,
        status="success" if success else "failed",
        http_status=result.http_status if result else 500,
        provider_status=result.provider_status if result else None,
        provider_message_id=result.provider_message_id if result else None,
        receptor=str(payload.get(recipient_field, "")) or None,
        latency_ms=latency_ms,
        error_code=result.error_code if result else "INTERNAL_GATEWAY_ERROR",
        response_check=result.response_check if result else None,
        request_shape=result.request_shape if result and result.request_shape is not None else field_shape(payload),
        outbound_shape=result.outbound_shape if result else None,
        missing_fields=result.missing_fields if result else None,
    )

    if route.response_mode == "plain":
        return PlainTextResponse("REQUEST_ACCEPTED" if success else "REQUEST_FAILED", status_code=200 if success else 502)
    return JSONResponse(
        {
            "success": success,
            "request_id": request_id,
            "route": route.slug,
            "provider": route.provider.name,
            "provider_message_id": result.provider_message_id if result else None,
            "provider_status": result.provider_status if result else None,
            "response_check": result.response_check if result else None,
            "latency_ms": latency_ms,
            "error_code": result.error_code if result else "INTERNAL_GATEWAY_ERROR",
        },
        status_code=200 if success else 502,
    )
