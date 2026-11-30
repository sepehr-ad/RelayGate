import asyncio
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .base import AdapterResult


HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]{1,100}$")
JSON_FIELD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z_][A-Za-z0-9_-]*){0,5}$")


def field_shape(values: dict[str, Any]) -> dict[str, str]:
    """Keep structural diagnostics without storing any request values."""
    result = {}
    for name, value in list(values.items())[:100]:
        if isinstance(value, list):
            result[name] = f"array[{len(value)}]"
        elif isinstance(value, dict):
            result[name] = "object"
        elif value is None:
            result[name] = "null"
        elif isinstance(value, bool):
            result[name] = "boolean"
        elif isinstance(value, (int, float)):
            result[name] = "number"
        else:
            result[name] = "string"
    return result


def json_field(body: dict[str, Any], field: str) -> Any:
    value: Any = body
    for segment in field.split("."):
        if not isinstance(value, dict) or segment not in value:
            return None
        value = value[segment]
    return value


class GenericHttpAdapter:
    kind = "generic_http"

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = httpx.Timeout(timeout, connect=5.0)

    @staticmethod
    def validate_configuration(base_url: str, provider_config: dict[str, Any]) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Provider base URL must be a clean HTTPS URL")
        auth_type = provider_config.get("auth_type", "header")
        if auth_type not in {"header", "query", "path"}:
            raise ValueError("Credential placement must be header, query or path")
        auth_name = str(provider_config.get("auth_name", "Authorization"))
        if auth_type in {"header", "query"} and not HEADER_NAME_RE.fullmatch(auth_name):
            raise ValueError("Credential header or query name is invalid")
        auth_prefix = str(provider_config.get("auth_prefix", "Bearer "))
        if len(auth_prefix) > 80 or "\r" in auth_prefix or "\n" in auth_prefix:
            raise ValueError("Credential prefix is invalid")
        static_headers = provider_config.get("static_headers", {})
        if not isinstance(static_headers, dict) or len(static_headers) > 30:
            raise ValueError("Static headers must be an object with at most 30 entries")
        for name, value in static_headers.items():
            if not HEADER_NAME_RE.fullmatch(str(name)):
                raise ValueError("A static header name is invalid")
            if str(name).lower() in {"host", "content-length", "content-type", "authorization"}:
                raise ValueError("This static header is managed by the gateway")
            if len(str(value)) > 2048 or "\r" in str(value) or "\n" in str(value):
                raise ValueError("A static header value is invalid")
        success_field = provider_config.get("response_success_field", "")
        expected = provider_config.get("response_success_value", "")
        id_field = provider_config.get("response_id_field", "")
        for field in (success_field, id_field):
            if not isinstance(field, str) or (field and not JSON_FIELD_RE.fullmatch(field)):
                raise ValueError("Response field must be a JSON field name or dotted path")
        if not isinstance(expected, str) or len(expected) > 120:
            raise ValueError("Expected response value must be text up to 120 characters")
        if bool(success_field) != bool(expected):
            raise ValueError("Set both the success response field and expected value")

    @classmethod
    def validate_destination(cls, base_url: str, provider_config: dict[str, Any]) -> str:
        cls.validate_configuration(base_url, provider_config)
        parsed = urlparse(base_url)
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError("Provider hostname has no usable address")
        if not bool(provider_config.get("allow_private", False)):
            for item in addresses:
                ip = ipaddress.ip_address(item[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise ValueError("Private or reserved upstream address is not allowed")
        # Use the validated address for the actual connection. A second DNS
        # lookup by the HTTP transport could otherwise resolve to a local IP.
        return addresses[0][4][0]

    @staticmethod
    def build_url(base_url: str, path: str, secret: str, auth_type: str) -> str:
        if not path.startswith("/") or path.startswith("//") or ".." in path or "://" in path:
            raise ValueError("Route path must be a safe relative path")
        if auth_type == "path":
            if "{{credential}}" not in path:
                raise ValueError("Path credential placement requires {{credential}} in the route path")
            path = path.replace("{{credential}}", quote(secret, safe=""))
        return f"{base_url.rstrip('/')}{path}"

    @staticmethod
    def query_items(values: dict[str, Any]) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for key, value in values.items():
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, (dict, list)):
                        raise ValueError("Query values must be scalar values or arrays of scalar values")
                    items.append((str(key), str(item)))
            elif isinstance(value, (dict, tuple)):
                raise ValueError("Query values must be scalar values or arrays of scalar values")
            else:
                items.append((str(key), str(value)))
        return items

    async def execute(
        self,
        *,
        base_url: str,
        secret: str,
        provider_config: dict[str, Any],
        route: Any,
        payload: dict[str, Any],
    ) -> AdapterResult:
        address = await asyncio.to_thread(self.validate_destination, base_url, provider_config)
        auth_type = str(provider_config.get("auth_type", "header"))
        url = self.build_url(base_url, route.path, secret, auth_type)
        parsed_url = httpx.URL(url)
        destination = parsed_url.copy_with(host=address)

        outgoing: dict[str, Any] = dict(route.fixed_values or {})
        missing_fields = [incoming for incoming in (route.input_mapping or {}) if incoming not in payload]
        for incoming, outgoing_name in (route.input_mapping or {}).items():
            if incoming in payload:
                outgoing[outgoing_name] = payload[incoming]

        headers = {"Accept": "application/json"}
        headers.update({str(name): str(value) for name, value in (provider_config.get("static_headers") or {}).items()})
        headers["Host"] = parsed_url.netloc.decode("ascii")
        query: list[tuple[str, str]] = []
        if auth_type == "header":
            headers[str(provider_config.get("auth_name", "Authorization"))] = f"{provider_config.get('auth_prefix', 'Bearer ')}{secret}"
        elif auth_type == "query":
            query.append((str(provider_config.get("auth_name", "api_key")), secret))

        request_kwargs: dict[str, Any] = {"headers": headers, "params": query}
        if route.payload_format == "json":
            request_kwargs["json"] = outgoing
        elif route.payload_format == "form":
            request_kwargs["data"] = outgoing
        elif route.payload_format == "query":
            request_kwargs["params"] = query + self.query_items(outgoing)
        else:
            return AdapterResult(False, 500, error_code="INVALID_PAYLOAD_FORMAT")

        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False, trust_env=False) as client:
                response = await client.request(
                    route.method, destination, extensions={"sni_hostname": parsed_url.host}, **request_kwargs
                )
        except httpx.TimeoutException:
            return AdapterResult(False, 504, error_code="PROVIDER_TIMEOUT")
        except (httpx.RequestError, ValueError):
            return AdapterResult(False, 502, error_code="PROVIDER_UNREACHABLE")

        success = 200 <= response.status_code < 300
        response_check = "http_only" if success else "http_error"
        message_id = None
        success_field = provider_config.get("response_success_field", "")
        id_field = provider_config.get("response_id_field", "")
        error_code = None if success else "PROVIDER_HTTP_ERROR"
        if success and (success_field or id_field):
            try:
                if len(response.content) > 65536:
                    raise ValueError("Provider response is too large")
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError("Provider response is not an object")
            except (ValueError, UnicodeDecodeError):
                success = False
                response_check = "invalid_json"
                error_code = "PROVIDER_RESPONSE_INVALID_JSON"
            else:
                if success_field:
                    actual = json_field(body, success_field)
                    if actual is None:
                        success = False
                        response_check = "missing_field"
                        error_code = "PROVIDER_RESPONSE_MISSING_FIELD"
                    elif str(actual) != provider_config["response_success_value"]:
                        success = False
                        response_check = "mismatch"
                        error_code = "PROVIDER_RESPONSE_MISMATCH"
                    else:
                        response_check = "matched"
                if id_field:
                    raw_id = json_field(body, id_field)
                    if isinstance(raw_id, (str, int)) and len(str(raw_id)) <= 100:
                        message_id = str(raw_id)
        return AdapterResult(
            success,
            200 if success else 502,
            provider_status=str(response.status_code),
            provider_message_id=message_id,
            response_check=response_check,
            request_shape=field_shape(payload),
            outbound_shape=field_shape(outgoing),
            missing_fields=missing_fields[:100],
            error_code=error_code,
        )
