# Security model

RelayGate separates four identities:

1. The administrator account controls configuration and can require TOTP.
2. Each calling application has an isolated client key and optional source IP/CIDR allowlist.
3. RelayGate has access to the local encryption master key.
4. Each provider has an independently encrypted external credential.

It also separates network planes. The data listener exposes only the controlled `/v1/routes/` contract. The console, authentication endpoints and administrative API are published on a different TLS port and protected by an Nginx source IP/CIDR allowlist. The management listener does not accept gateway route calls.

Provider credentials use AES-256-GCM with a random nonce and an application-specific authenticated-data value. Client API keys are generated with a cryptographic random generator and stored only as keyed HMAC values. Administrator passwords use Argon2.

The security boundary assumes host root and unrestricted Docker administrators are trusted. A local attacker with either privilege can access container memory or mounted secret files. For stronger isolation, run RelayGate on a dedicated VM, restrict administrative access, use an encrypted backup system and apply provider-side source-IP restrictions when available.

Operational logs intentionally exclude raw provider credentials, client keys, OTP values and message bodies. Recipients are masked. Failed and successful login activity, secret replacement and client-key rotation appear in the audit log.

The bootstrap password is stored in a root-readable file under "/srv/relaygate/secrets"; it is not printed in the installation log. Protect host Nginx logs as well, especially if a custom proxy is used with query or path credentials. Provider hostnames are resolved and checked against private address ranges before each request, and the connection uses the checked address. Enabling a private-network upstream is an explicit administrator decision.

Before production:

- Rotate any provider key previously visible in screenshots, tickets or chat.
- Use a dedicated provider credential when the provider supports it.
- Restrict inbound 443 to expected networks when practical.
- Restrict management port 9443 to administrator or jump-server addresses at both Nginx and firewall layers.
- Keep the default private bind address in reverse-proxy mode.
- Back up the database and master key through an approved encrypted process.
- Test restore procedures.
- Review `gatewayctl diagnose` output before sharing it; it contains host and network metadata, but not application secrets.
