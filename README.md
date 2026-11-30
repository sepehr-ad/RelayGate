# RelayGate

**Self-hosted SMS API gateway and outbound API credential broker** for applications that call external providers without storing provider credentials.

[راهنمای فارسی](docs/README_FA.md) · [Install](docs/INSTALL_FA.md) · [API examples](docs/API.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

RelayGate gives each calling application its own key and a controlled route. It maps the request to a configured HTTPS provider, adds that provider's credential at runtime, and records the outcome without storing message bodies or raw keys in request logs. It works with n8n, ADSelfService Plus, internal applications, and other services that send SMS or call authenticated external APIs.

## What it does

| Need | RelayGate behavior |
| --- | --- |
| Keep provider keys out of workflows | Encrypts provider credentials; each caller gets a separate gateway key |
| Connect several applications and API providers | Maps a route to one client, provider, method, and payload format |
| Support different provider APIs | Adds credentials to a header, query parameter, or controlled URL path; sends JSON, form, or query requests |
| Investigate requests | Records request ID, provider status, latency, masked recipient, and optional JSON response checks |
| Restrict administration | Separates runtime and management TLS listeners; management requires an IP/CIDR allowlist |

**Each route selects one provider.** Automatic failover and SMS delivery confirmation are not included. A successful provider response does not prove delivery to a phone.

## Architecture

```mermaid
flowchart TD
    C["Internal applications"] -->|"HTTPS route call"| E["Nginx edge"]
    A["Administrator"] -->|"TLS management listener"| E
    E --> G["FastAPI gateway"]
    E --> U["React console"]
    G --> D[("PostgreSQL")]
    G -->|"HTTPS + provider credential"| P["Configured provider"]
```

Only Nginx publishes host ports. The backend and database remain on Docker networks. By default, the data listener on port 443 exposes `/v1/routes/{route-slug}`; the management console uses port 9443 with a source IP/CIDR allowlist.

## Get started

Requirements: Ubuntu 22.04 or newer, 2 vCPU, 2 GB RAM, 4 GB free disk, a DNS name, and a matching PEM TLS certificate and private key. Online builds require access to container and package registries. Runtime requires access to the configured providers. The installer can set up Docker Engine and Compose v2.

Choose the deployment mode:

```bash
# Dedicated address with free ports 80 and 443
sudo ./scripts/install.sh --mode standalone

# Host Nginx already owns port 443
sudo ./scripts/install.sh --mode reverse-proxy
```

The installer asks for the bind IP, hostname, TLS files, and management allowlist. In reverse proxy mode, it installs a validated host Nginx virtual host with rollback. Use `--no-host-nginx` when another system manages that configuration. See the [installation guide](docs/INSTALL_FA.md) for options and upgrades.

1. Sign in at `https://gateway.example.com:9443` from an allowed address; change the initial password and enable TOTP.
2. Add an HTTPS provider and its credential placement.
3. Add a client for each calling application; save its one-time displayed key.
4. Create a route with the upstream method, path, field mapping, and fixed values.
5. Call the route:

```bash
curl -X POST 'https://gateway.example.com/v1/routes/notification-template' \
  -H 'X-Gateway-Key: rg_REPLACE_WITH_CLIENT_KEY' \
  -H 'Content-Type: application/json' \
  --data '{"mobile":"+989121234567","params":["value-1","value-2"]}'
```

The caller cannot choose the provider hostname, credential, or upstream path. See [API examples](docs/API.md) and the [Persian administrator guide](docs/RelayGate_Admin_Guide_FA.confluence.xml).

## Operations and security

```bash
sudo gatewayctl status
sudo gatewayctl health
sudo gatewayctl diagnose
sudo gatewayctl backup
```

Provider credentials use AES-256-GCM, client keys are stored as HMAC values, and administrator passwords use Argon2. A database dump alone is insufficient for recovery: back up the master key and TLS material in an encrypted backup system. See [the security model](SECURITY.md).

Version **1.0.10** has one bootstrap administrator and a generic HTTPS provider adapter. Multi-tenant roles, clustered high availability, and automatic provider failover are outside this release. See [Contributing](CONTRIBUTING.md) for local checks.

## License

RelayGate is available under the [Apache License 2.0](LICENSE).
