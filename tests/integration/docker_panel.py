"""Automated Docker lifecycle manager for official Pterodactyl Panel containers.

Spins up an isolated MariaDB + Redis + official `ghcr.io/pterodactyl/panel:<tag>`
stack bound strictly to 127.0.0.1, runs migrations/seeders as needed, executes
`bootstrap.php` to provision an admin account, API keys, and optional seed server,
and tears everything down on exit.
"""

import base64
from dataclasses import dataclass, field
import json
from pathlib import Path
import secrets
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

from tests.integration.compatibility import PanelProfile, resolve_panel_profile


DOCKER_DIR = Path(__file__).resolve().parent / 'docker'
BOOTSTRAP_SCRIPT = DOCKER_DIR / 'bootstrap.php'
BOOTSTRAP_SENTINEL = '__PYDACTYL_BOOTSTRAP_JSON__'


@dataclass
class PanelCredentials:
    """Connection credentials and metadata for a live Pterodactyl Panel."""

    url: str
    app_api_key: Optional[str] = field(repr=False)
    client_api_key: Optional[str] = field(repr=False)
    panel_version: str = '1.15'
    managed_by_docker: bool = False
    has_wings: bool = False
    admin_user_id: Optional[int] = None
    admin_email: Optional[str] = None
    admin_username: Optional[str] = None
    admin_password: Optional[str] = field(default=None, repr=False)
    seed: Optional[Dict[str, Any]] = None


def _find_free_localhost_port() -> int:
    """Bind an ephemeral TCP port on 127.0.0.1 and return its port number."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _generate_app_key() -> str:
    """Generate a cryptographically random Laravel AES-256 APP_KEY."""
    return 'base64:' + base64.b64encode(secrets.token_bytes(32)).decode('ascii')


def _validate_docker_image_ref(image: str) -> str:
    """Allow-list validation for Docker image references."""
    allowed = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:/@-')
    if not image or any(ch not in allowed for ch in image) or image.startswith('-'):
        raise ValueError(f'Invalid Docker image reference: {image!r}')
    return image


class DockerPanelManager:
    """Manages an isolated Pterodactyl Panel Docker Compose stack for tests."""

    def __init__(
        self,
        panel_version: str = '1.15',
        panel_image: Optional[str] = None,
        seed_server: bool = True,
        keep_running: bool = False,
        startup_timeout: int = 180,
    ) -> None:
        self.profile: PanelProfile
        self.profile, resolved_image = resolve_panel_profile(
            panel_version=panel_version,
            panel_image=panel_image,
        )
        self.panel_image = _validate_docker_image_ref(resolved_image)
        self.requested_version = panel_version
        self.seed_server = seed_server
        self.keep_running = keep_running
        self.startup_timeout = startup_timeout

        self.compose_file = DOCKER_DIR / self.profile.compose_filename
        if not self.compose_file.is_file():
            raise FileNotFoundError(f'Missing compose file: {self.compose_file}')

        self.project_name = f'pydactyl-itest-{self.profile.track.replace(".", "-")}-{secrets.token_hex(4)}'
        self.port = _find_free_localhost_port()
        self.url = f'http://127.0.0.1:{self.port}'

        # Ephemeral secrets generated per test session; never hardcoded or logged.
        self._db_password = secrets.token_urlsafe(24)
        self._app_key = _generate_app_key()
        self._hashids_salt = secrets.token_hex(24)
        self._admin_password = secrets.token_urlsafe(20) + 'A1!'
        self._started = False

    def _compose_env(self) -> Dict[str, str]:
        import os

        env = dict(os.environ)
        env.update({
            'PANEL_IMAGE': self.panel_image,
            'PANEL_PORT': str(self.port),
            'DB_PASSWORD': self._db_password,
            'APP_KEY': self._app_key,
            'HASHIDS_SALT': self._hashids_salt,
        })
        return env

    def _run_compose(
        self,
        args: List[str],
        stdin_bytes: Optional[bytes] = None,
        timeout: int = 180,
        check: bool = True,
    ) -> subprocess.CompletedProcess:
        cmd = [
            'docker', 'compose',
            '-p', self.project_name,
            '-f', str(self.compose_file),
            *args,
        ]
        result = subprocess.run(
            cmd,
            input=stdin_bytes,
            capture_output=True,
            env=self._compose_env(),
            timeout=timeout,
            check=False,
        )
        if check and result.returncode != 0:
            stderr_text = result.stderr.decode('utf-8', errors='replace')[-2000:]
            raise RuntimeError(
                f'docker compose {args[0]} failed (exit {result.returncode}): {stderr_text}'
            )
        return result

    def _wait_for_http_ready(self) -> None:
        """Poll the local Panel HTTP server until it accepts requests."""
        deadline = time.monotonic() + self.startup_timeout
        last_error = 'not yet attempted'
        while time.monotonic() < deadline:
            try:
                req = urllib.request.Request(f'{self.url}/auth/login', method='GET')
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if resp.status < 500:
                        return
            except urllib.error.HTTPError as exc:
                # 4xx (e.g. 404/401/302) means nginx + php-fpm are serving requests.
                if exc.code < 500:
                    return
                last_error = f'HTTP {exc.code}'
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
            time.sleep(2)

        logs = self._run_compose(['logs', '--tail=60', 'panel'], check=False)
        log_tail = logs.stdout.decode('utf-8', errors='replace')[-1500:]
        raise TimeoutError(
            f'Panel at {self.url} did not become ready within {self.startup_timeout}s '
            f'(last error: {last_error}). Panel log tail:\n{log_tail}'
        )

    def _run_migrations(self) -> None:
        """Ensure migrations and seeders have completed inside the panel container."""
        self._run_compose(
            [
                'exec', '-T', 'panel',
                'php', 'artisan', 'migrate', '--seed', '--force', '--no-interaction',
            ],
            timeout=180,
        )

    def _wait_for_v1_migrations(self) -> None:
        """Wait until v1.x entrypoint finishes initial migrate --seed."""
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            res = self._run_compose(
                [
                    'exec', '-T', 'panel',
                    'php', '-r',
                    "require '/app/vendor/autoload.php'; "
                    "$app = require '/app/bootstrap/app.php'; "
                    "$app->make(Illuminate\\Contracts\\Console\\Kernel::class)->bootstrap(); "
                    "exit(\\Pterodactyl\\Models\\Egg::query()->count() > 0 ? 0 : 1);",
                ],
                check=False,
                timeout=30,
            )
            if res.returncode == 0:
                # v1.x entrypoint runs `php artisan migrate` as root after chowning
                # /app/storage/logs, which can leave a root-owned laravel-*.log file
                # that causes HTTP 500 when php-fpm (nginx) logs a warning.
                self._run_compose(
                    ['exec', '-T', 'panel', 'chown', '-R', 'nginx:nginx', '/app/storage/logs'],
                    check=False,
                    timeout=30,
                )
                return
            time.sleep(2)
        raise TimeoutError(
            f'Pterodactyl v1.x database seeding did not complete within {self.startup_timeout}s.'
        )

    def _bootstrap_panel(self) -> Dict[str, Any]:
        """Run bootstrap.php inside the panel container and parse JSON output."""
        script_bytes = BOOTSTRAP_SCRIPT.read_bytes()
        result = self._run_compose(
            [
                'exec', '-T', '-u', 'nginx',
                '-e', 'ITEST_ADMIN_EMAIL=itest-admin@example.invalid',
                '-e', 'ITEST_ADMIN_USERNAME=itestadmin',
                '-e', f'ITEST_ADMIN_PASSWORD={self._admin_password}',
                '-e', f'ITEST_SEED_SERVER={"1" if self.seed_server else "0"}',
                'panel', 'php',
            ],
            stdin_bytes=script_bytes,
            timeout=60,
        )
        stdout = result.stdout.decode('utf-8', errors='replace')
        for line in stdout.splitlines():
            if line.startswith(BOOTSTRAP_SENTINEL):
                return json.loads(line[len(BOOTSTRAP_SENTINEL):])
        raise RuntimeError(
            'Bootstrap script did not emit expected JSON payload. '
            f'stderr={result.stderr.decode("utf-8", errors="replace")[-1000:]}'
        )

    def start(self) -> PanelCredentials:
        """Start containers, migrate/seed database, bootstrap keys, and return credentials."""
        self._started = True
        try:
            self._run_compose(['up', '-d', '--wait'], timeout=self.startup_timeout)
            self._wait_for_http_ready()
            if self.profile.explicit_migrate:
                self._run_migrations()
            else:
                self._wait_for_v1_migrations()
            data = self._bootstrap_panel()
        except Exception:
            if not self.keep_running:
                self.stop()
            raise

        detected_version = data.get('panel_version') or self.profile.default_version
        if detected_version in ('unknown', 'canary', ''):
            detected_version = self.requested_version

        return PanelCredentials(
            url=self.url,
            app_api_key=data['app_api_key'],
            client_api_key=data['client_api_key'],
            panel_version=detected_version,
            managed_by_docker=True,
            has_wings=False,
            admin_user_id=data['admin_user_id'],
            admin_email=data['admin_email'],
            admin_username=data['admin_username'],
            admin_password=self._admin_password,
            seed=data.get('seed'),
        )

    def stop(self) -> None:
        """Stop and remove all containers, networks, and ephemeral volumes."""
        if not self._started or self.keep_running:
            return
        self._started = False
        self._run_compose(['down', '-v', '--remove-orphans'], timeout=60, check=False)
