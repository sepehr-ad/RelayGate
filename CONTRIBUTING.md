# Contributing

RelayGate welcomes focused bug reports, documentation fixes, and code changes. Include the affected version, deployment mode, expected behavior, and steps to reproduce. Remove API keys, phone numbers, server addresses, and message bodies from reports and screenshots.

## Local checks

Install the Python packages in `backend/requirements.txt` and run:

```bash
python backend/tests/smoke_test.py
PYTHONPATH=backend python backend/tests/dashboard_window_test.py
bash scripts/tests/nginx_integration_test.sh
bash -n scripts/*.sh scripts/gatewayctl scripts/tests/*.sh
```

Build the console with `cd frontend && npm ci && npm run build`. Changes to provider requests or authentication should include a reproducible test case. Keep the public route contract and upgrade migrations compatible when possible.

For vulnerabilities, use a private disclosure channel rather than a public issue; see [SECURITY.md](SECURITY.md).
