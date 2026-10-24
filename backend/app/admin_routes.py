from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .adapters.generic_http import GenericHttpAdapter
from .audit import add_audit
from .db import get_db
from .models import AuditLog, Client, Provider, RequestLog, Route, User
from .schemas import (
    AuditLogView,
    ClientCreate,
    ClientCreated,
    ClientUpdate,
    ClientView,
    ProviderCreate,
    ProviderUpdate,
    ProviderView,
    RequestLogView,
    RouteCreate,
    RouteUpdate,
    RouteView,
)
from .security import current_user, encrypt_secret, generate_client_key, hash_client_key


router = APIRouter(prefix="/api/admin", tags=["administration"])


def commit_or_conflict(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=message)


def validate_route_policy(db: Session, *, client_id: int, provider_id: int, operation: str) -> None:
    client = db.get(Client, client_id)
    provider = db.get(Provider, provider_id)
    if not client or not provider:
        raise HTTPException(status_code=400, detail="Client or provider does not exist")
    if provider.kind != "generic_http" or operation != "generic":
        raise HTTPException(status_code=400, detail="Routes must use the generic HTTPS provider")


def normalize_provider_config(kind: str, base_url: str, config: dict) -> dict:
    if not isinstance(base_url, str) or not base_url:
        raise HTTPException(status_code=400, detail="Provider base URL is required")
    if not isinstance(config, dict):
        raise HTTPException(status_code=400, detail="Provider configuration must be an object")
    try:
        GenericHttpAdapter.validate_configuration(base_url, config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "auth_type": config.get("auth_type", "header"),
        "auth_name": str(config.get("auth_name", "Authorization")),
        "auth_prefix": str(config.get("auth_prefix", "Bearer ")),
        "static_headers": config.get("static_headers", {}),
        "allow_private": bool(config.get("allow_private", False)),
        "response_success_field": config.get("response_success_field", ""),
        "response_success_value": config.get("response_success_value", ""),
        "response_id_field": config.get("response_id_field", ""),
    }


@router.get("/dashboard")
def dashboard(
    window_hours: int = Query(24),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if window_hours not in (0, 24, 168, 720):
        raise HTTPException(status_code=422, detail="window_hours must be 0, 24, 168 or 720")
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=window_hours) if window_hours else None
    period = (RequestLog.created_at >= since,) if since else ()
    total = db.scalar(select(func.count(RequestLog.id)).where(*period)) or 0
    successful = db.scalar(
        select(func.count(RequestLog.id)).where(*period, RequestLog.status == "success")
    ) or 0
    avg_latency = db.scalar(select(func.avg(RequestLog.latency_ms)).where(*period))
    active_routes = db.scalar(select(func.count(Route.id)).where(Route.enabled.is_(True))) or 0
    active_providers = db.scalar(select(func.count(Provider.id)).where(Provider.enabled.is_(True))) or 0

    by_client_rows = db.execute(
        select(RequestLog.client_name, func.count(RequestLog.id))
        .where(*period)
        .group_by(RequestLog.client_name)
        .order_by(desc(func.count(RequestLog.id)))
        .limit(8)
    ).all()
    recent = db.scalars(select(RequestLog).order_by(desc(RequestLog.created_at)).limit(8)).all()
    return {
        "window_hours": window_hours,
        "total_requests": total,
        "successful_requests": successful,
        "failed_requests": total - successful,
        "success_rate": round((successful / total * 100), 1) if total else None,
        "average_latency_ms": round(float(avg_latency), 1) if avg_latency is not None else None,
        "active_routes": active_routes,
        "active_providers": active_providers,
        "requests_by_client": [{"name": row[0], "count": row[1]} for row in by_client_rows],
        "recent_requests": [RequestLogView.model_validate(item).model_dump(mode="json") for item in recent],
    }


@router.get("/providers", response_model=list[ProviderView])
def list_providers(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Provider).order_by(Provider.name)).all()


@router.post("/providers", response_model=ProviderView, status_code=201)
def create_provider(
    payload: ProviderCreate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    provider_config = normalize_provider_config(payload.kind, payload.base_url, payload.config)
    provider = Provider(
        name=payload.name,
        kind=payload.kind,
        base_url=payload.base_url,
        secret_encrypted=encrypt_secret(payload.secret),
        config=provider_config,
        enabled=payload.enabled,
    )
    db.add(provider)
    db.flush()
    add_audit(db, request, user, "provider.created", "provider", provider.id, {"name": provider.name, "kind": provider.kind})
    commit_or_conflict(db, "Provider name already exists")
    db.refresh(provider)
    return provider


@router.put("/providers/{provider_id}", response_model=ProviderView)
def update_provider(
    provider_id: int,
    payload: ProviderUpdate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    provider = db.get(Provider, provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    updates = payload.model_dump(exclude_unset=True)
    secret = updates.pop("secret", None)
    for key, value in updates.items():
        setattr(provider, key, value)
    if secret:
        provider.secret_encrypted = encrypt_secret(secret)
    provider.config = normalize_provider_config(provider.kind, provider.base_url, provider.config)
    add_audit(db, request, user, "provider.updated", "provider", provider.id, {"fields": list(updates) + (["secret"] if secret else [])})
    commit_or_conflict(db, "Provider name already exists")
    db.refresh(provider)
    return provider


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    provider = db.get(Provider, provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    try:
        GenericHttpAdapter.validate_configuration(provider.base_url, provider.config)
    except ValueError as exc:
        return {"success": False, "validation_only": True, "error_code": str(exc)}
    return {"success": True, "validation_only": True, "message": "Configuration is valid; run a route to test the provider."}


@router.delete("/providers/{provider_id}", status_code=204)
def delete_provider(
    provider_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    provider = db.get(Provider, provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    route_count = db.scalar(select(func.count(Route.id)).where(Route.provider_id == provider_id)) or 0
    if route_count:
        raise HTTPException(status_code=409, detail=f"Delete the provider's {route_count} route(s) first")
    add_audit(db, request, user, "provider.deleted", "provider", provider.id, {"name": provider.name})
    db.delete(provider)
    db.commit()


@router.get("/clients", response_model=list[ClientView])
def list_clients(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Client).order_by(Client.name)).all()


@router.post("/clients", response_model=ClientCreated, status_code=201)
def create_client(
    payload: ClientCreate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    api_key = generate_client_key()
    client = Client(
        name=payload.name,
        description=payload.description,
        api_key_hash=hash_client_key(api_key),
        api_key_prefix=api_key[:10],
        allowed_ips=payload.allowed_ips,
        enabled=payload.enabled,
    )
    db.add(client)
    db.flush()
    add_audit(db, request, user, "client.created", "client", client.id, {"name": client.name})
    commit_or_conflict(db, "Client name already exists")
    db.refresh(client)
    view = ClientView.model_validate(client).model_dump()
    return {**view, "api_key": api_key}


@router.put("/clients/{client_id}", response_model=ClientView)
def update_client(
    client_id: int,
    payload: ClientUpdate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(client, key, value)
    add_audit(db, request, user, "client.updated", "client", client.id, {"fields": list(updates)})
    commit_or_conflict(db, "Client name already exists")
    db.refresh(client)
    return client


@router.post("/clients/{client_id}/rotate-key")
def rotate_client_key(
    client_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    api_key = generate_client_key()
    client.api_key_hash = hash_client_key(api_key)
    client.api_key_prefix = api_key[:10]
    add_audit(db, request, user, "client.key_rotated", "client", client.id)
    db.commit()
    return {"api_key": api_key, "api_key_prefix": client.api_key_prefix}


@router.delete("/clients/{client_id}", status_code=204)
def delete_client(
    client_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    route_count = db.scalar(select(func.count(Route.id)).where(Route.client_id == client_id)) or 0
    if route_count:
        raise HTTPException(status_code=409, detail=f"Delete the client's {route_count} route(s) first")
    add_audit(db, request, user, "client.deleted", "client", client.id, {"name": client.name})
    db.delete(client)
    db.commit()


@router.get("/routes", response_model=list[RouteView])
def list_routes(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Route).order_by(Route.name)).all()


@router.post("/routes", response_model=RouteView, status_code=201)
def create_route(
    payload: RouteCreate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    validate_route_policy(
        db,
        client_id=payload.client_id,
        provider_id=payload.provider_id,
        operation=payload.operation,
    )
    route = Route(**payload.model_dump())
    db.add(route)
    db.flush()
    add_audit(db, request, user, "route.created", "route", route.id, {"slug": route.slug})
    commit_or_conflict(db, "Route slug already exists")
    db.refresh(route)
    return route


@router.put("/routes/{route_id}", response_model=RouteView)
def update_route(
    route_id: int,
    payload: RouteUpdate,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    route = db.get(Route, route_id)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    updates = payload.model_dump(exclude_unset=True)
    validate_route_policy(
        db,
        client_id=updates.get("client_id", route.client_id),
        provider_id=updates.get("provider_id", route.provider_id),
        operation=updates.get("operation", route.operation),
    )
    for key, value in updates.items():
        setattr(route, key, value)
    add_audit(db, request, user, "route.updated", "route", route.id, {"fields": list(updates)})
    commit_or_conflict(db, "Route slug already exists")
    db.refresh(route)
    return route


@router.delete("/routes/{route_id}", status_code=204)
def delete_route(
    route_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    route = db.get(Route, route_id)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    add_audit(db, request, user, "route.deleted", "route", route.id, {"name": route.name, "slug": route.slug})
    db.delete(route)
    db.commit()


@router.get("/logs/requests", response_model=list[RequestLogView])
def request_logs(
    limit: int = Query(default=100, ge=1, le=500),
    status: str | None = None,
    client: str | None = None,
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(RequestLog)
    if status:
        query = query.where(RequestLog.status == status)
    if client:
        query = query.where(RequestLog.client_name == client)
    return db.scalars(query.order_by(desc(RequestLog.created_at)).limit(limit)).all()


@router.get("/logs/audit", response_model=list[AuditLogView])
def audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)).all()
