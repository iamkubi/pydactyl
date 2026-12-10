"""Matrix runner for executing pydactyl integration tests across Panel versions.

Examples:
    # Show the compatibility matrix and available Panel profiles:
    python3 -m tests.integration.run_matrix --list

    # Automatically run against all Panel versions officially supported by the
    # installed pydactyl version:
    python3 -m tests.integration.run_matrix --auto

    # Explicitly run against both Pterodactyl 1.15.x and 2.0.x in Docker:
    python3 -m tests.integration.run_matrix --panel-versions 1.15,2.0

    # Test against a specific prerelease or future tag:
    python3 -m tests.integration.run_matrix --panel-versions 2.0.0-beta.4 --pydactyl-version 2.2.0
"""

import argparse
import subprocess
import sys
from typing import List, Optional

import pydactyl
from tests.integration.compatibility import (
    COMPATIBILITY_MATRIX,
    PANEL_PROFILES,
    is_compatible,
    resolve_panel_profile,
    supported_panel_tracks_for_pydactyl,
)


def _print_matrix(pydactyl_ver: str) -> None:
    print(f'Detected pydactyl version: {pydactyl_ver}')
    print('\nOfficial Panel Docker Profiles:')
    for track, prof in sorted(PANEL_PROFILES.items()):
        print(f'  {track:<6} -> {prof.default_image} ({prof.description})')
    print('\nPydactyl <-> Pterodactyl Panel Compatibility Matrix:')
    for rule in COMPATIBILITY_MATRIX:
        spec = ', '.join(rule.pydactyl_spec)
        tracks = ', '.join(rule.supported_panel_tracks)
        print(f'  pydactyl {spec:<14} -> Panel [{tracks}]  | {rule.notes}')
    supported = supported_panel_tracks_for_pydactyl(pydactyl_ver)
    print(f'\nDefault targets for pydactyl {pydactyl_ver}: {supported}')


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Run pydactyl integration tests across Pterodactyl Panel versions.',
    )
    parser.add_argument(
        '--list',
        action='store_true',
        help='List Panel Docker profiles and the pydactyl compatibility matrix, then exit.',
    )
    parser.add_argument(
        '--auto',
        action='store_true',
        help='Automatically select Panel versions supported by the active pydactyl version.',
    )
    parser.add_argument(
        '--panel-versions',
        default=None,
        help='Comma-separated Panel versions to test (e.g. "1.15,2.0" or "1.15.3,2.0.0-beta.4").',
    )
    parser.add_argument(
        '--pydactyl-version',
        default=None,
        help='Override pydactyl version used for compatibility matrix evaluation (e.g. "2.2.0").',
    )
    parser.add_argument(
        '--strict-compat',
        action='store_true',
        help='Fail if any requested (pydactyl_version, panel_version) pair is unsupported.',
    )
    parser.add_argument(
        '--keep-docker',
        action='store_true',
        help='Keep Docker containers running after each test run.',
    )
    parser.add_argument(
        'pytest_args',
        nargs=argparse.REMAINDER,
        help='Extra arguments passed directly to pytest (prefix with --).',
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    pydactyl_ver = args.pydactyl_version or getattr(pydactyl, '__version__', '0.0.0.dev0')

    if args.list:
        _print_matrix(pydactyl_ver)
        return 0

    if args.panel_versions:
        targets = [v.strip() for v in args.panel_versions.split(',') if v.strip()]
    elif args.auto:
        targets = supported_panel_tracks_for_pydactyl(pydactyl_ver)
    else:
        targets = list(PANEL_PROFILES.keys())

    if not targets:
        print(f'No target Panel versions resolved for pydactyl {pydactyl_ver}.', file=sys.stderr)
        return 2

    extra_pytest = list(args.pytest_args)
    if extra_pytest and extra_pytest[0] == '--':
        extra_pytest = extra_pytest[1:]

    results = []
    for panel_ver in targets:
        profile, image = resolve_panel_profile(panel_ver)
        compatible, compat_msg = is_compatible(pydactyl_ver, panel_ver)
        print('=' * 72)
        print(f'Target: pydactyl {pydactyl_ver}  x  Panel {panel_ver} ({image})')
        print(f'Matrix: {compat_msg}')
        print('=' * 72)

        cmd = [
            sys.executable, '-m', 'pytest',
            'tests/integration',
            '--docker-panel',
            '--panel-version', panel_ver,
            '--panel-image', image,
            '--pydactyl-version', pydactyl_ver,
        ]
        if args.strict_compat:
            cmd.append('--strict-compat')
        if args.keep_docker:
            cmd.append('--keep-docker')
        cmd.extend(extra_pytest)

        proc = subprocess.run(cmd, check=False)
        results.append((panel_ver, image, compatible, proc.returncode))

    print('\n' + '=' * 72)
    print('Integration Matrix Summary:')
    overall_rc = 0
    for panel_ver, image, compatible, rc in results:
        status = 'PASS' if rc == 0 else f'FAIL (exit {rc})'
        compat_label = 'supported' if compatible else 'preview/unsupported'
        print(f'  Panel {panel_ver:<14} ({compat_label:<19}) [{image}] -> {status}')
        if rc != 0:
            overall_rc = rc
    print('=' * 72)
    return overall_rc


if __name__ == '__main__':
    raise SystemExit(main())
