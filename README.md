# RelayGate 1.0.10

RelayGate is a self-hosted outbound API credential broker. Internal systems call a controlled route; RelayGate validates the caller and payload, retrieves the encrypted provider credential, and calls the mapped external API.

This project is deliberately **not** a failover engine. Every route maps one client to one selected provider and operation.

## Included in 1.0

- React administration console with dashboard, providers, clients, routes, request logs, audit log and security settings.
- FastAPI control plane and gateway runtime.
- PostgreSQL with Alembic schema migrations.
- Generic HTTPS adapter with header, query or path credentials; static headers; JSON, form or query requests; and fixed request values.
- AES-256-GCM encryption for provider credentials.
- HMAC-only storage for client API keys; a key is displayed once.
- Argon2 administrator passwords, HttpOnly session cookies and optional TOTP authenticator login.
- Source IP/CIDR restrictions per client.
- Request counts by client, masked recipients, latency, provider status and administrative audit records.
- Dashboard periods for the last 24 hours, 7 days, 30 days or all retained request history, refreshed every 30 seconds.
- Docker Compose hardening, TLS edge proxy, health checks and automatic restart.
- Interactive Bash installer, failure trap, persistent install log and diagnostic command.
- Standalone and existing-reverse-proxy deployment modes.
- Separate data and management planes: route calls on 443 and an IP-allowlisted console on 9443 by default.

## Architecture

```mermaid
flowchart TD
    C["Internal clients"] -->|"Data plane :443"| E["Nginx edge"]
    A["Administrator"] -->|"Management plane :9443"| E
    E --> U["React console"]
    E --> G["FastAPI gateway"]
    G -->|"Docker DNS: postgres:5432"| D[("PostgreSQL")]
    G -->|"HTTPS + decrypted runtime credential"| P["Selected API provider"]
```

Only the proxy publishes host ports. The data plane exposes only `/v1/routes/{route-slug}`. Login, admin APIs, health details and the React console exist only on the separate management listener, which has an installer-generated IP/CIDR allowlist. PostgreSQL and the backend have no host port.

## Host requirements

- Ubuntu 22.04 or newer
- 2 vCPU, 2 GB RAM minimum; 4 GB recommended
- 4 GB free disk minimum; size the disk for log retention and backups
- DNS record for the gateway hostname
- PEM certificate/full chain and matching private key
- Outbound TCP/443 to container registries during an online build and to configured providers at runtime

The installer can install Docker Engine and Docker Compose v2. It does not install an Ubuntu container. The Bash script prepares the host and starts application containers.

## Install

Extract the release, enter its directory and choose one deployment mode.

### Dedicated address: RelayGate owns ports 80 and 443

```bash
sudo ./scripts/install.sh --mode standalone
```

The installer asks for the assigned machine IP, FQDN, TLS files and the administrator source IP/CIDR. Compose binds the data plane to `IP:80/443` and the management console to `IP:9443` by default.

Example:

```text
https://gateway.example.com/v1/routes/example  data plane
https://gateway.example.com:9443               management console
```

A caller allowed to use port 443 cannot reach the login page or administration API. Port 9443 is independently restricted by the generated Nginx allowlist and should also be restricted by the host/network firewall.

### Existing Nginx already owns port 443

```bash
sudo ./scripts/install.sh --mode reverse-proxy
```

The default internal listeners are `127.0.0.1:8080` and `127.0.0.1:8443`. The installer automatically:

- checks the existing host Nginx configuration;
- refuses to overwrite an unrelated virtual host using the same domain;
- backs up a previously managed RelayGate site;
- creates and enables the new `server_name` virtual host;
- runs `nginx -t`;
- reloads Nginx only after validation succeeds; and
- restores the previous configuration if validation or reload fails.

The installed file is named similar to:

```text
/etc/nginx/sites-available/relaygate-gateway-example-com.conf
```

No manual Nginx step is required. Use `--no-host-nginx` only when another server or configuration-management system owns the external reverse proxy; in that case the installer writes `/srv/relaygate/host-nginx-example.conf` instead.

This mode is how several domains share one machine and port 443:

| Public domain | Host Nginx upstream |
|---|---|
| `gateway.example.com` | `https://127.0.0.1:8443` |
| `automation.example.com` | `http://127.0.0.1:5678` |
| `portal.example.com` | `http://127.0.0.1:9000` |

Nginx chooses the upstream by TLS SNI and `server_name`; all three public services can use port 443.

Adding or changing providers, clients and routes later does **not** rewrite Nginx. All runtime endpoints live below the single gateway hostname at `/v1/routes/{route-slug}`, so those changes are handled entirely by the GUI and database.

### Non-interactive arguments

```bash
sudo ./scripts/install.sh \
  --mode reverse-proxy \
  --bind-ip 127.0.0.1 \
  --http-port 8080 \
  --https-port 8443 \
  --management-bind-ip 192.168.10.50 \
  --management-port 9443 \
  --management-allow 192.168.10.25/32,192.168.20.0/24 \
  --fqdn gateway.example.com \
  --tls-cert /etc/ssl/example.fullchain.pem \
  --tls-key /etc/ssl/example.key
```

Do not pass API provider credentials to the installer. Add them later through the encrypted administration console.

## First configuration

1. Open `https://gateway.example.com:9443` from an allowed management address and sign in with the generated administrator password.
2. Change the administrator password and enable authenticator OTP in **Security**.
3. Add a generic HTTPS provider, its base URL and encrypted credential placement.
4. Add one client for each calling system. Copy its generated key immediately.
5. Add a route and select one client, provider, upstream method and request format.
6. Update the calling system to use the generated RelayGate route.

For every route, the caller sends only the fields you map. RelayGate selects the external path, method, fixed values and credential placement.

```bash
curl -X POST 'https://gateway.example.com/v1/routes/notification-template' \
  -H 'X-Gateway-Key: rg_REPLACE_ONCE' \
  -H 'Content-Type: application/json' \
  --data '{"mobile":"+989121234567","params":["value-1","value-2","value-3"]}'
```

See [docs/API.md](docs/API.md) for ADSelfService and n8n examples, and [docs/INSTALL_FA.md](docs/INSTALL_FA.md) for the Persian deployment guide.

The Persian administrator guide is available as [Confluence Storage Format XML](docs/RelayGate_Admin_Guide_FA.confluence.xml). Follow [the import instructions](docs/CONFLUENCE_FA.md) when adding it to a Confluence page.

## Operations

```bash
sudo gatewayctl status
sudo gatewayctl health
sudo gatewayctl logs 200
sudo gatewayctl diagnose
sudo gatewayctl backup
sudo gatewayctl restart
sudo gatewayctl rebuild
```

Installation logs are stored under `/var/log/relaygate/`. Application data is under `/srv/relaygate/`.

The installer reports the exact failed step, command and line. If containers have started, it also prints their status and recent logs. `gatewayctl diagnose` checks resources, listening ports, Docker, container health, local readiness, DNS and provider connectivity.

## Secret and backup model

- Provider credentials are encrypted in PostgreSQL with AES-256-GCM.
- The encryption master key, database password and session key live under `/srv/relaygate/secrets/`. They are readable only by host root and the dedicated `relaygate-secrets` group that is attached to the non-root backend container.
- Client API keys are not recoverable from the database; only an HMAC is stored.
- OTPs, message bodies and raw credentials are not written to request logs.
- Request metadata is retained for 90 days; audit data for 365 days.

`gatewayctl backup` creates a compressed database dump. A usable disaster-recovery backup also requires an approved encrypted backup of `/srv/relaygate/secrets/` and the TLS material. Never copy those files into Git or an unencrypted archive. Do not replace `master_key` on an existing database; encrypted provider credentials would become unreadable.

## Current product boundary

Version 1.0.10 provides one bootstrap administrator, a controlled generic HTTPS adapter and configurable JSON response checks. It does not yet include multi-tenant RBAC, OAuth client credentials, mTLS clients, per-recipient quotas, clustered high availability, arbitrary response transformations or automatic provider failover. These are extension points, not hidden claims.

The provider adapter interface, route model and Alembic migrations are structured so those capabilities can be added without changing the caller-facing route contract.
