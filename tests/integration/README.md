# Pydactyl Integration Tests

Live integration tests that execute `pydactyl` (both `PterodactylClient` and
`AsyncPterodactylClient`) against real Pterodactyl Panel instances and validate
responses against known-good data and schemas.

Plain unit test runs (`pytest tests/`) skip this directory automatically unless
you opt in with `--docker-panel` or `--panel-url`.

## Modes

### 1. Automated Official Docker Panel Mode (Recommended)

Spins up an isolated MariaDB + Redis + official `ghcr.io/pterodactyl/panel:<tag>`
stack bound strictly to `127.0.0.1`, runs migrations/seeders, bootstraps an admin
account, Application (`ptla_`) and Client (`ptlc_`) API keys, and a seeded test
server, runs the suite, and removes all containers and volumes on exit.

```bash
# Test against Pterodactyl Panel 1.15.x (default: ghcr.io/pterodactyl/panel:v1.15.3)
pytest -v tests/integration --docker-panel --panel-version 1.15

# Test against Pterodactyl Panel 2.0.x (default: ghcr.io/pterodactyl/panel:v2.0.0)
pytest -v tests/integration --docker-panel --panel-version 2.0

# Test against a specific image tag (e.g. a beta or future patch release)
pytest -v tests/integration --docker-panel --panel-version 2.0.0-beta.4
```

### 2. Plug-In Credentials Mode (Existing / BYO Panel)

Point the suite at any running Panel instance via CLI flags or environment variables:

```bash
pytest -v tests/integration \
  --panel-url https://panel.example.com \
  --app-api-key "$PTERO_APP_API_KEY" \
  --client-api-key "$PTERO_CLIENT_API_KEY" \
  --server-id abcd1234
```

Supported environment variables:

| Environment Variable | CLI Option | Purpose |
| --- | --- | --- |
| `PTERO_PANEL_URL` | `--panel-url` | Base URL of an existing Panel |
| `PTERO_APP_API_KEY` | `--app-api-key` | Application API key (`ptla_...`) |
| `PTERO_CLIENT_API_KEY` | `--client-api-key` | Client/Account API key (`ptlc_...`) |
| `PTERO_PANEL_VERSION` | `--panel-version` | Target Panel version (auto-detected if omitted) |
| `PTERO_PANEL_IMAGE` | `--panel-image` | Override official Docker image ref |
| `PTERO_SERVER_ID` | `--server-id` | Existing server identifier for server-scoped tests |
| `PTERO_ACCOUNT_PASSWORD` | `--account-password` | Optional: enables email/password update tests on BYO panels |
| `PTERO_WITH_WINGS` | `--with-wings` | Enable tests requiring a live Wings daemon |
| `PTERO_PYDACTYL_VERSION` | `--pydactyl-version` | Override pydactyl version for compatibility gating |

All resources created by the suite (nodes, allocations, users, API keys, schedules,
subusers) use randomized prefixes and are cleaned up in teardown hooks.

## Version Compatibility Matrix

`tests/integration/compatibility.py` defines `COMPATIBILITY_MATRIX`, mapping
pydactyl release ranges to the Pterodactyl Panel tracks they officially support:

- `pydactyl >=2.0, <2.2` -> Panel `1.15` (`v1.15.3`)
- `pydactyl >=2.2` -> Panel `1.15`, `2.0` (`v2.0.0`)

Tests use pytest markers to gate version-specific behavior:

- `@pytest.mark.requires_panel('<2.0')`: Panel 1.x endpoints removed in 2.0 (e.g. `/api/application/nests`)
- `@pytest.mark.requires_panel('>=2.0')`: Panel 2.0+ endpoints/contracts (`/api/application/eggs`, `/api/application/tags`)
- `@pytest.mark.requires_pydactyl('>=2.2')`: Upcoming pydactyl 2.2+ APIs
- `@pytest.mark.requires_wings`: Endpoints requiring a live Wings daemon

Use `run_matrix.py` to inspect or run across multiple Panel versions:

```bash
# View Panel profiles and the pydactyl <-> Panel compatibility matrix
python3 -m tests.integration.run_matrix --list

# Run automatically against the Panel track(s) supported by the installed pydactyl version
python3 -m tests.integration.run_matrix --auto --strict-compat

# Run against both 1.15 and 2.0 (useful when developing pydactyl 2.2)
python3 -m tests.integration.run_matrix --panel-versions 1.15,2.0 -- -v

# Simulate targeting a future pydactyl 2.2 release against Panel 2.0
python3 -m tests.integration.run_matrix --panel-versions 2.0 --pydactyl-version 2.2.0 --strict-compat
```

## Security Notes

- Docker Compose binds the Panel HTTP port strictly to `127.0.0.1` on an ephemeral
  port; MariaDB and Redis are internal-only with no host ports.
- Database passwords, `APP_KEY`, `HASHIDS_SALT`, and test admin passwords are
  generated ephemerally at runtime via Python's `secrets` module (no hardcoded
  credentials in source control).
- API keys and passwords are marked `repr=False` on `PanelCredentials` and passed
  via environment variables rather than CLI arguments.
