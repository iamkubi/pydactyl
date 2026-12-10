"""Root pytest configuration for unit tests and opt-in integration tests."""

import os
import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register CLI options for the Pterodactyl Panel integration test suite."""
    group = parser.getgroup('pydactyl-integration', 'Pterodactyl Panel integration tests')
    group.addoption(
        '--docker-panel',
        action='store_true',
        default=os.environ.get('PTERO_DOCKER_PANEL', '').lower() in ('1', 'true', 'yes'),
        help='Spin up an automated official Pterodactyl Panel Docker stack.',
    )
    group.addoption(
        '--panel-url',
        action='store',
        default=os.environ.get('PTERO_PANEL_URL'),
        help='URL of an existing Pterodactyl Panel instance to test against.',
    )
    group.addoption(
        '--app-api-key',
        action='store',
        default=os.environ.get('PTERO_APP_API_KEY'),
        help='Application API key (ptla_...) for an existing Panel.',
    )
    group.addoption(
        '--client-api-key',
        action='store',
        default=os.environ.get('PTERO_CLIENT_API_KEY'),
        help='Client/Account API key (ptlc_...) for an existing Panel.',
    )
    group.addoption(
        '--panel-version',
        action='store',
        default=os.environ.get('PTERO_PANEL_VERSION'),
        help='Target Pterodactyl Panel version (e.g. 1.15, 1.15.3, 2.0, 2.0.0, 2.0.0-beta.4).',
    )
    group.addoption(
        '--panel-image',
        action='store',
        default=os.environ.get('PTERO_PANEL_IMAGE'),
        help='Override official Docker image (e.g. ghcr.io/pterodactyl/panel:v2.0.0-beta.4).',
    )
    group.addoption(
        '--keep-docker',
        action='store_true',
        default=False,
        help='Keep Docker containers running after the integration test session for debugging.',
    )
    group.addoption(
        '--server-id',
        action='store',
        default=os.environ.get('PTERO_SERVER_ID'),
        help='Optional existing server identifier (short UUID) for BYO panel server tests.',
    )
    group.addoption(
        '--account-password',
        action='store',
        default=os.environ.get('PTERO_ACCOUNT_PASSWORD'),
        help='Optional account password to enable email/password update tests on a BYO panel.',
    )
    group.addoption(
        '--with-wings',
        action='store_true',
        default=os.environ.get('PTERO_WITH_WINGS', '').lower() in ('1', 'true', 'yes'),
        help='Enable tests that require a live Wings daemon connected to the Panel.',
    )
    group.addoption(
        '--pydactyl-version',
        action='store',
        default=os.environ.get('PTERO_PYDACTYL_VERSION'),
        help='Override detected pydactyl version when evaluating version compatibility rules.',
    )
    group.addoption(
        '--strict-compat',
        action='store_true',
        default=False,
        help='Fail immediately if the targeted (pydactyl_version, panel_version) pair is not in COMPATIBILITY_MATRIX.',
    )


def _integration_enabled(config: pytest.Config) -> bool:
    return bool(config.getoption('--docker-panel') or config.getoption('--panel-url'))


def pytest_collection_modifyitems(config: pytest.Config, items: list) -> None:
    """Skip integration tests during normal unit test runs unless explicitly enabled."""
    if _integration_enabled(config):
        return
    skip_marker = pytest.mark.skip(
        reason='Integration tests disabled by default. Pass --docker-panel or --panel-url to run.'
    )
    for item in items:
        if 'integration' in item.keywords or 'tests/integration' in str(item.fspath):
            item.add_marker(skip_marker)
