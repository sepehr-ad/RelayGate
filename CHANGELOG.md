# Changelog

## 1.0.10

- Fixed dashboard query validation: browser query strings now parse as numeric period values.
- Display readable API validation errors instead of `[object Object]` in the administration console.
- Added coverage for string-to-integer period parsing to catch the 1.0.9 regression.

## 1.0.9

- Added 24-hour, 7-day, 30-day and all-history periods to dashboard counts, success rate, latency and client traffic.
- Clarified that recent requests and request logs show historical records even when the selected metric period is empty.
- Replaced misleading zero-traffic success and latency values with a dash; added automatic 30-second refresh and a manual refresh control.

## 1.0.8

- Added configurable JSON success checks and provider message ID extraction; HTTP 200 with a failed provider outcome is now reported as a failure when configured.
- Added Edit actions for providers, routes and clients, preserving encrypted provider credentials when left blank.
- Kept forms open until their close button or Cancel is used.
- Added safe request field shapes, missing mappings, response check details and masked recipients to the request log GUI.
- Switched installer prompts to Bash readline on a terminal so Backspace works consistently.
- Allowed the documented gateway HTTP methods through Nginx and disabled data-plane URL access logs to avoid recording sensitive query values.

## 1.0.7

- Replaced the provider-specific adapter with one generic HTTPS provider model.
- Added credential placement in headers, query parameters or a controlled path placeholder.
- Added static provider headers and JSON, form and query request formats.
- Added outbound `GET`, `POST`, `PUT`, `PATCH` and `DELETE` methods; inbound gateway routes also accept those methods.
- Existing provider-specific records are migrated to generic routes during database upgrade.

## 1.0.6

- Added safe delete actions for routes, clients and providers.
- Providers and clients referenced by a route return a clear conflict instead of deleting dependent configuration.
- Route deletion preserves historical request logs and records an audit event.
- Simplified the dashboard product description.

## 1.0.5

- Fixed the edge proxy restart loop caused by dropping capabilities required by the official Nginx root-master/non-root-worker lifecycle.
- The proxy now receives only `CHOWN`, `DAC_OVERRIDE`, `KILL`, `SETGID` and `SETUID`; container listeners remain above port 1024, so `NET_BIND_SERVICE` is not granted.

## 1.0.4

- Fixed Alembic startup failure when a generated PostgreSQL password contains characters that URL-encode to percent escapes such as `%2F` or `%2B`.
- Database URLs are now passed directly to SQLAlchemy instead of through ConfigParser interpolation.

## 1.0.3

- Split the data plane and management plane onto separate TLS listeners.
- Port 443 now exposes only controlled `/v1/routes/` calls; GUI and admin paths return 404.
- The management console uses port 9443 by default and requires an installer-generated IP/CIDR allowlist.
- Management and data proxy-header trust are configured independently.
- Installer readiness now checks container health without exposing health endpoints on the data plane.

## 1.0.2

- Fixed the non-root frontend restart loop by moving all Nginx runtime files to a writable tmpfs.
- Fixed non-root backend access to Compose file-backed secrets with a dedicated host group.
- Installation failures and diagnostics now print logs separately for every service.

## 1.0.1

- Reverse-proxy installation now configures the host Nginx virtual host automatically.
- Added domain conflict detection and protection for unmanaged Nginx files.
- Added automatic backup, `nginx -t`, reload and rollback on failure.
- Added `--no-host-nginx` for externally managed reverse proxies.
- Clarified that new GUI routes do not require later Nginx changes.

## 1.0.0

- Initial Docker Compose release.
- React administration console and FastAPI runtime.
- PostgreSQL schema migrations.
- Encrypted provider credentials and one-time client keys.
- Generic authenticated HTTPS adapter and GUI mapping.
- TOTP administrator authentication.
- Request metrics, masked logs, audit trail and retention.
- Standalone and existing-reverse-proxy installers with diagnostics.
