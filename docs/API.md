# Runtime API

RelayGate exposes controlled routes at:

```text
/v1/routes/{route-slug}
```

The data plane is available on HTTPS port 443 by default. The management console and `/api/` endpoints are available only on the separate, IP-allowlisted management listener (port 9443 by default).

Every caller authenticates with its own client key:

```http
X-Gateway-Key: rg_...
```

The gateway accepts JSON and `application/x-www-form-urlencoded` bodies. It also accepts query parameters for inbound `GET` or `DELETE` calls. The caller never supplies a provider hostname, provider credential, upstream path or fixed provider values.

## Generic provider route

A provider defines where the encrypted credential is added:

```json
{
  "auth_type": "header",
  "auth_name": "apiKey",
  "auth_prefix": "",
  "static_headers": {
    "accept-language": "fa"
  },
  "response_success_field": "status",
  "response_success_value": "success",
  "response_id_field": "referenceID",
  "allow_private": false
}
```

A route fixes the upstream method (`GET`, `POST`, `PUT`, `PATCH` or `DELETE`) and request format (`json`, `form` or `query`). It maps caller fields and fixed values to the provider request.

The optional success response field checks the provider's JSON body after HTTP 2xx. A mismatch, a missing field or invalid JSON marks the request failed. The ID field copies a scalar provider reference into `provider_message_id`. If the success field is blank, success means HTTP 2xx only. The request log records field names and shapes, missing mapped inputs, the response check and masked recipient (when the route sets `recipient_field`); it never stores payload values, credentials or the raw provider response.

Example mapping:

```json
{
  "mobile": "mobile",
  "params": "params"
}
```

Example fixed values:

```json
{
  "method": "sms",
  "templateID": 22218
}
```

Caller request:

```json
{
  "mobile": "+989121234567",
  "params": ["value-1", "value-2", "value-3"]
}
```

Resulting JSON provider request:

```json
{
  "method": "sms",
  "templateID": 22218,
  "mobile": "+989121234567",
  "params": ["value-1", "value-2", "value-3"]
}
```

For a provider that requires its credential in the URL path, select **Route path placeholder** and use `{{credential}}` in the route path. The value is URL-encoded by the gateway and is never supplied by the caller.

## Standard response

```json
{
  "success": true,
  "request_id": "c40f2d3d-9fb2-4ee2-8331-08cdfb4f2cdd",
  "route": "notification-template",
  "provider": "Messaging provider",
  "provider_message_id": "ref-123",
  "provider_status": "200",
  "response_check": "matched",
  "latency_ms": 184,
  "error_code": null
}
```

Plain response mode returns `REQUEST_ACCEPTED` with HTTP 200 or `REQUEST_FAILED` with HTTP 502.
