import ipaddress
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: str
    totp_enabled: bool


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=200)


class TotpVerify(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class ProviderCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal["generic_http"] = "generic_http"
    base_url: str
    secret: str = Field(min_length=1, max_length=4096)
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("Provider base URL must use HTTPS")
        return value.rstrip("/")


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    base_url: str | None = None
    secret: str | None = Field(default=None, min_length=1, max_length=4096)
    config: dict[str, Any] | None = None
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("Provider base URL must use HTTPS")
        return value.rstrip("/") if value else value


class ProviderView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    kind: str
    base_url: str
    config: dict[str, Any]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class ClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    allowed_ips: list[str] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("allowed_ips")
    @classmethod
    def validate_allowed_ips(cls, values: list[str]) -> list[str]:
        if len(values) > 100:
            raise ValueError("A client can have at most 100 IP rules")
        normalized: list[str] = []
        for value in values:
            try:
                normalized.append(str(ipaddress.ip_network(value, strict=False)))
            except ValueError as exc:
                raise ValueError(f"Invalid IP address or CIDR: {value}") from exc
        return normalized


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    allowed_ips: list[str] | None = None
    enabled: bool | None = None

    @field_validator("allowed_ips")
    @classmethod
    def validate_allowed_ips(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return values
        return ClientCreate.validate_allowed_ips(values)


class ClientView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    api_key_prefix: str
    allowed_ips: list[str]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class ClientCreated(ClientView):
    api_key: str


class RouteCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,119}$")
    client_id: int
    provider_id: int
    operation: Literal["generic"] = "generic"
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "POST"
    path: str = "/"
    input_mapping: dict[str, str] = Field(default_factory=dict)
    fixed_values: dict[str, Any] = Field(default_factory=dict)
    payload_format: Literal["json", "form", "query"] = "json"
    recipient_field: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,99}$")
    response_mode: Literal["json", "plain"] = "json"
    max_body_bytes: int = Field(default=16384, ge=1024, le=1048576)
    enabled: bool = True

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        if not value.startswith("/") or value.startswith("//") or ".." in value or "://" in value:
            raise ValueError("Route path must be a safe relative path")
        return value


class RouteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    client_id: int | None = None
    provider_id: int | None = None
    operation: Literal["generic"] | None = None
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] | None = None
    path: str | None = None
    template: str | None = None
    sender: str | None = None
    input_mapping: dict[str, str] | None = None
    fixed_values: dict[str, Any] | None = None
    payload_format: Literal["json", "form", "query"] | None = None
    recipient_field: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,99}$")
    response_mode: Literal["json", "plain"] | None = None
    max_body_bytes: int | None = Field(default=None, ge=1024, le=1048576)
    enabled: bool | None = None

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str | None) -> str | None:
        if value is not None and (not value.startswith("/") or value.startswith("//") or ".." in value or "://" in value):
            raise ValueError("Route path must be a safe relative path")
        return value


class RouteView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    client_id: int
    provider_id: int
    operation: str
    method: str
    path: str
    input_mapping: dict[str, str]
    fixed_values: dict[str, Any]
    payload_format: str
    recipient_field: str | None
    response_mode: str
    max_body_bytes: int
    enabled: bool
    created_at: datetime
    updated_at: datetime


class RequestLogView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_id: str
    route_slug: str
    client_name: str
    provider_name: str
    source_ip: str
    receptor_masked: str | None
    status: str
    http_status: int
    provider_status: str | None
    provider_message_id: str | None
    response_check: str | None
    request_shape: dict[str, str] | None
    outbound_shape: dict[str, str] | None
    missing_fields: list[str] | None
    latency_ms: int
    error_code: str | None
    created_at: datetime


class AuditLogView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor: str
    action: str
    entity_type: str
    entity_id: str
    details: dict[str, Any]
    source_ip: str
    created_at: datetime
