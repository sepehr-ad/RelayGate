from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AdapterResult:
    success: bool
    http_status: int
    provider_status: str | None = None
    provider_message_id: str | None = None
    response_check: str = "http_only"
    request_shape: dict | None = None
    outbound_shape: dict | None = None
    missing_fields: list[str] | None = None
    error_code: str | None = None
    safe_response: dict[str, Any] | None = None
