"""Fixtures and version-gating hooks for Pterodactyl Panel integration tests."""

from pathlib import Path
from typing import Any, Callable, Dict, Generator, Optional
import warnings

import pytest
import requests

import pydactyl
from pydactyl import AsyncPterodactylClient, PterodactylClient
from tests.integration.compatibility import (
    is_compatible,
    matches_specifiers,
    parse_version,
)
from tests.integration.docker_panel import DockerPanelManager, PanelCredentials
from tests.integration.helpers import CleanupStack


INTEGRATION_DIR = Path(__file__).resolve().parent


def _detect_external_panel_version(url: str, app_api_key: Optional[str]) -> str:
    """Best-effort detection of external Panel major track (1.15 vs 2.0).

    Probes `/api/application/eggs` (introduced in Panel 2.0) and
    `/api/application/nests` (removed in Panel 2.0). Falls back to '1.15'
    if detection is inconclusive.
    """
    if not app_api_key:
        return '1.15'

    headers = {
        'Authorization': f'Bearer {app_api_key}',
        'Accept': 'application/json',
    }
    base_url = url.rstrip('/')
    try:
        eggs_resp = requests.get(f'{base_url}/api/application/eggs', headers=headers, timeout=10)
        if eggs_resp.status_code == 200:
            return '2.0'
        nests_resp = requests.get(f'{base_url}/api/application/nests', headers=headers, timeout=10)
        if nests_resp.status_code == 200:
            return '1.15'
    except requests.RequestException:
        pass
    return '1.15'


def _effective_pydactyl_version(config: pytest.Config) -> str:
    override = config.getoption('--pydactyl-version')
    if override:
        return str(override)
    return getattr(pydactyl, '__version__', '0.0.0.dev0')


def pytest_collection_modifyitems(config: pytest.Config, items: list) -> None:
    """Automatically tag tests inside tests/integration/ with the `integration` marker."""
    for item in items:
        item_path = Path(str(item.fspath)).resolve()
        if INTEGRATION_DIR == item_path.parent or INTEGRATION_DIR in item_path.parents:
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope='session')
def pydactyl_version(request: pytest.FixtureRequest) -> str:
    """Return the active pydactyl version (or CLI override)."""
    return _effective_pydactyl_version(request.config)


@pytest.fixture(scope='session')
def panel_env(
    request: pytest.FixtureRequest,
    pydactyl_version: str,
) -> Generator[PanelCredentials, None, None]:
    """Session-scoped fixture providing live Pterodactyl Panel credentials.

    Supports two modes:
    1. Automated Docker mode (`--docker-panel`): spins up the official
       `ghcr.io/pterodactyl/panel:<tag>` image with MariaDB and Redis, runs
       migrations, bootstraps an admin account + API keys + seed server, and
       tears down cleanly after the session.
    2. External / BYO Panel mode (`--panel-url` + `--app-api-key` / `--client-api-key`):
       connects directly to a user-supplied Panel instance.
    """
    config = request.config
    use_docker = bool(config.getoption('--docker-panel'))
    panel_url = config.getoption('--panel-url')
    requested_version = config.getoption('--panel-version')
    panel_image = config.getoption('--panel-image')
    with_wings = bool(config.getoption('--with-wings'))
    strict_compat = bool(config.getoption('--strict-compat'))

    manager: Optional[DockerPanelManager] = None

    if use_docker:
        target_version = requested_version or '1.15'
        manager = DockerPanelManager(
            panel_version=target_version,
            panel_image=panel_image,
            seed_server=True,
            keep_running=bool(config.getoption('--keep-docker')),
        )
        creds = manager.start()
    elif panel_url:
        app_key = config.getoption('--app-api-key')
        client_key = config.getoption('--client-api-key')
        if not app_key and not client_key:
            pytest.fail(
                'External panel mode requires --app-api-key and/or --client-api-key '
                '(or env vars PTERO_APP_API_KEY / PTERO_CLIENT_API_KEY).'
            )
        detected_version = requested_version or _detect_external_panel_version(panel_url, app_key)
        creds = PanelCredentials(
            url=panel_url.rstrip('/'),
            app_api_key=app_key,
            client_api_key=client_key,
            panel_version=detected_version,
            managed_by_docker=False,
            has_wings=with_wings,
            admin_password=config.getoption('--account-password'),
            seed=None,
        )
    else:
        pytest.skip('Integration tests require --docker-panel or --panel-url.')

    compatible, compat_msg = is_compatible(pydactyl_version, creds.panel_version)
    if not compatible:
        if strict_compat:
            if manager is not None:
                manager.stop()
            pytest.fail(
                f'Incompatible target pair (--strict-compat): {compat_msg}'
            )
        warnings.warn(
            f'Running outside official COMPATIBILITY_MATRIX: {compat_msg}. '
            'Version-gated tests will be skipped according to their markers.',
            UserWarning,
            stacklevel=1,
        )

    try:
        yield creds
    finally:
        if manager is not None:
            manager.stop()


@pytest.fixture(autouse=True)
def _enforce_requirement_markers(
    request: pytest.FixtureRequest,
    panel_env: PanelCredentials,
    pydactyl_version: str,
) -> None:
    """Evaluate version and capability markers before each integration test."""
    panel_mark = request.node.get_closest_marker('requires_panel')
    if panel_mark:
        specs = [str(arg) for arg in panel_mark.args]
        if not matches_specifiers(panel_env.panel_version, specs):
            pytest.skip(
                f'Requires Pterodactyl Panel {", ".join(specs)} '
                f'(running against Panel {panel_env.panel_version}).'
            )

    pydactyl_mark = request.node.get_closest_marker('requires_pydactyl')
    if pydactyl_mark:
        specs = [str(arg) for arg in pydactyl_mark.args]
        if not matches_specifiers(pydactyl_version, specs):
            pytest.skip(
                f'Requires pydactyl {", ".join(specs)} '
                f'(testing pydactyl {pydactyl_version}).'
            )

    if request.node.get_closest_marker('requires_wings') and not panel_env.has_wings:
        pytest.skip('Requires a live Wings daemon (--with-wings).')

    if request.node.get_closest_marker('requires_app_key') and not panel_env.app_api_key:
        pytest.skip('Requires an Application API key (--app-api-key).')

    if request.node.get_closest_marker('requires_client_key') and not panel_env.client_api_key:
        pytest.skip('Requires a Client API key (--client-api-key).')

    if request.node.get_closest_marker('requires_docker') and not panel_env.managed_by_docker:
        pytest.skip('Only runs against ephemeral Docker-managed Panel instances.')


@pytest.fixture(scope='session')
def panel_major_version(panel_env: PanelCredentials) -> int:
    """Return the parsed major version integer (e.g. 1 or 2) of the target Panel."""
    return parse_version(panel_env.panel_version).major


@pytest.fixture(scope='session')
def app_client(panel_env: PanelCredentials) -> PterodactylClient:
    """Synchronous PterodactylClient authenticated with the Application API key."""
    if not panel_env.app_api_key:
        pytest.skip('No Application API key configured.')
    return PterodactylClient(url=panel_env.url, api_key=panel_env.app_api_key, retries=2)


@pytest.fixture(scope='session')
def client_api(panel_env: PanelCredentials) -> PterodactylClient:
    """Synchronous PterodactylClient authenticated with the Client/Account API key."""
    if not panel_env.client_api_key:
        pytest.skip('No Client API key configured.')
    return PterodactylClient(url=panel_env.url, api_key=panel_env.client_api_key, retries=2)


@pytest.fixture(scope='session')
def make_async_app_client(
    panel_env: PanelCredentials,
) -> Callable[[], AsyncPterodactylClient]:
    """Factory returning a fresh AsyncPterodactylClient for the Application API."""
    if not panel_env.app_api_key:
        pytest.skip('No Application API key configured.')

    def _factory() -> AsyncPterodactylClient:
        return AsyncPterodactylClient(
            url=panel_env.url,
            api_key=panel_env.app_api_key,
        )

    return _factory


@pytest.fixture(scope='session')
def make_async_client_api(
    panel_env: PanelCredentials,
) -> Callable[[], AsyncPterodactylClient]:
    """Factory returning a fresh AsyncPterodactylClient for the Client API."""
    if not panel_env.client_api_key:
        pytest.skip('No Client API key configured.')

    def _factory() -> AsyncPterodactylClient:
        return AsyncPterodactylClient(
            url=panel_env.url,
            api_key=panel_env.client_api_key,
        )

    return _factory


@pytest.fixture(scope='session')
def seed_server(
    request: pytest.FixtureRequest,
    panel_env: PanelCredentials,
) -> Dict[str, Any]:
    """Return metadata for a known-good server usable by server-scoped tests.

    In Docker mode this comes from the bootstrapped seed server. In BYO Panel
    mode this resolves `--server-id` / `PTERO_SERVER_ID` via the API.
    """
    if panel_env.seed:
        return panel_env.seed

    server_identifier = request.config.getoption('--server-id')
    if not server_identifier:
        pytest.skip(
            'Server-scoped tests on an external panel require --server-id (or PTERO_SERVER_ID).'
        )

    info: Dict[str, Any] = {'server_identifier': server_identifier}
    if panel_env.client_api_key:
        c = PterodactylClient(url=panel_env.url, api_key=panel_env.client_api_key, retries=2)
        srv = c.client.servers.get_server(server_identifier)
        info['server_uuid'] = srv.get('uuid')
        info['server_name'] = srv.get('name')
        info['server_description'] = srv.get('description')
        info['server_id'] = srv.get('internal_id')
    return info


@pytest.fixture()
def cleanup() -> Generator[CleanupStack, None, None]:
    """Function-scoped LIFO cleanup stack guaranteed to run after each test."""
    stack = CleanupStack()
    try:
        yield stack
    finally:
        stack.run_all()
