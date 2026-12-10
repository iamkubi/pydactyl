"""Version parsing and pydactyl <-> Pterodactyl Panel compatibility matrix.

This module defines:
- Supported Pterodactyl Panel profiles (1.15.x and 2.0.x) and their default
  official Docker images / Compose templates.
- The compatibility matrix mapping pydactyl release tracks (e.g. 2.1.x vs
  upcoming 2.2.x) to the Pterodactyl Panel version(s) they target.
- Lightweight version specifier matching (e.g. '>=1.15', '<2.0', '>=2.2')
  with no third-party dependencies.
"""

from dataclasses import dataclass
import operator
import re
from typing import Dict, Iterable, List, Optional, Tuple


_SEMVER_RE = re.compile(
    r'^v?(?P<major>\d+)(?:\.(?P<minor>\d+))?(?:\.(?P<patch>\d+))?'
    r'(?:(?:\.?dev|[-.]?(?P<pre_label>a|alpha|b|beta|rc))\.?(?P<pre_num>\d+)?)?'
)

_SPEC_RE = re.compile(r'^(<=|>=|==|!=|<|>)\s*(.+)$')

_OPS = {
    '<': operator.lt,
    '<=': operator.le,
    '==': operator.eq,
    '!=': operator.ne,
    '>=': operator.ge,
    '>': operator.gt,
}

_PRE_ORDER = {
    'dev': -2,
    'a': -1,
    'alpha': -1,
    'b': 0,
    'beta': 0,
    'rc': 1,
}


@dataclass(frozen=True)
class ParsedVersion:
    """Comparable parsed version (major, minor, patch, prerelease)."""

    major: int
    minor: int
    patch: int
    is_prerelease: bool = False
    pre_rank: int = 2
    pre_num: int = 0
    raw: str = ''

    def sort_key(self) -> Tuple[int, int, int, int, int, int]:
        return (
            self.major,
            self.minor,
            self.patch,
            0 if self.is_prerelease else 1,
            self.pre_rank,
            self.pre_num,
        )

    @property
    def major_minor(self) -> str:
        return f'{self.major}.{self.minor}'

    def __lt__(self, other: 'ParsedVersion') -> bool:
        return self.sort_key() < other.sort_key()

    def __le__(self, other: 'ParsedVersion') -> bool:
        return self.sort_key() <= other.sort_key()

    def __gt__(self, other: 'ParsedVersion') -> bool:
        return self.sort_key() > other.sort_key()

    def __ge__(self, other: 'ParsedVersion') -> bool:
        return self.sort_key() >= other.sort_key()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self.sort_key() == other.sort_key()


def parse_version(version_str: str) -> ParsedVersion:
    """Parse a Pterodactyl or pydactyl version string into a ParsedVersion."""
    cleaned = version_str.strip()
    match = _SEMVER_RE.match(cleaned)
    if not match:
        raise ValueError(f'Unable to parse version string: {version_str!r}')

    major = int(match.group('major'))
    minor = int(match.group('minor') or 0)
    patch = int(match.group('patch') or 0)
    pre_label = match.group('pre_label')
    pre_num_raw = match.group('pre_num')
    is_dev = '.dev' in cleaned or 'dev' in cleaned[match.start():match.end()]

    if pre_label:
        is_pre = True
        pre_rank = _PRE_ORDER.get(pre_label.lower(), 0)
        pre_num = int(pre_num_raw or 0)
    elif is_dev:
        is_pre = True
        pre_rank = _PRE_ORDER['dev']
        pre_num = int(pre_num_raw or 0)
    else:
        is_pre = False
        pre_rank = 2
        pre_num = 0

    return ParsedVersion(
        major=major,
        minor=minor,
        patch=patch,
        is_prerelease=is_pre,
        pre_rank=pre_rank,
        pre_num=pre_num,
        raw=cleaned,
    )


def matches_specifiers(version_str: str, specifiers: Iterable[str]) -> bool:
    """Check whether version_str satisfies all comparator specifiers.

    Prerelease handling follows standard PEP 440 intuition for release tracks:
    - '2.0.0-beta.4' is considered >= '2.0' only if comparing base tuple,
      Wait: for '<2.0', '2.0.0-beta.4' is part of the 2.0 track (NOT <2.0)!
    We therefore compare release tuples (major, minor, patch) when the
    specifier itself has no prerelease component, and full sort_key when it does.
    """
    actual = parse_version(version_str)
    for spec in specifiers:
        for clause in spec.split(','):
            clause = clause.strip()
            if not clause:
                continue
            match = _SPEC_RE.match(clause)
            if not match:
                raise ValueError(f'Invalid version specifier: {clause!r}')
            op_str, target_str = match.group(1), match.group(2)
            target = parse_version(target_str)
            if target.is_prerelease:
                lhs, rhs = actual.sort_key(), target.sort_key()
            else:
                lhs = (actual.major, actual.minor, actual.patch)
                rhs = (target.major, target.minor, target.patch)
            if not _OPS[op_str](lhs, rhs):
                return False
    return True


@dataclass(frozen=True)
class PanelProfile:
    """Configuration for spinning up an official Pterodactyl Panel Docker stack."""

    track: str
    default_version: str
    default_image: str
    compose_filename: str
    explicit_migrate: bool
    description: str


PANEL_PROFILES: Dict[str, PanelProfile] = {
    '1.15': PanelProfile(
        track='1.15',
        default_version='1.15.3',
        default_image='ghcr.io/pterodactyl/panel:v1.15.3',
        compose_filename='docker-compose.v1.yml',
        explicit_migrate=False,
        description='Pterodactyl Panel 1.15.x stable track (PHP 8.3, Laravel 10)',
    ),
    '2.0': PanelProfile(
        track='2.0',
        default_version='2.0.0',
        default_image='ghcr.io/pterodactyl/panel:v2.0.0',
        compose_filename='docker-compose.v2.yml',
        explicit_migrate=True,
        description='Pterodactyl Panel 2.0.x track (PHP 8.4, Laravel 13, Eggs/Tags API)',
    ),
}


@dataclass(frozen=True)
class CompatibilityRule:
    """Declares which Pterodactyl Panel tracks a pydactyl version range supports."""

    pydactyl_spec: Tuple[str, ...]
    supported_panel_tracks: Tuple[str, ...]
    notes: str


# Ordered compatibility matrix: add or update entries as pydactyl releases evolve.
# - pydactyl 2.0.x - 2.1.x: targets Pterodactyl 1.x (1.15.x). Panel 2.0 removed
#   /api/application/nests in favor of /api/application/eggs and /api/application/tags.
# - pydactyl 2.2.x+: planned release track adding Pterodactyl 2.0 support.
COMPATIBILITY_MATRIX: Tuple[CompatibilityRule, ...] = (
    CompatibilityRule(
        pydactyl_spec=('>=2.0', '<2.2'),
        supported_panel_tracks=('1.15',),
        notes='Pydactyl 2.0/2.1 targets Pterodactyl 1.x (1.15.x). '
              'Panel 2.0 removes /api/application/nests.',
    ),
    CompatibilityRule(
        pydactyl_spec=('>=2.2',),
        supported_panel_tracks=('1.15', '2.0'),
        notes='Pydactyl 2.2+ targets Pterodactyl 2.0.x (and 1.15.x where compatible).',
    ),
)


def resolve_panel_profile(
    panel_version: str,
    panel_image: Optional[str] = None,
) -> Tuple[PanelProfile, str]:
    """Resolve a panel version string (e.g. '1.15', '2.0.0-beta.4', 'v2.0.0') to a profile and image.

    Returns:
        Tuple of (PanelProfile, docker_image_ref).
    """
    parsed = parse_version(panel_version)
    if parsed.major == 1:
        profile = PANEL_PROFILES['1.15']
    elif parsed.major == 2:
        profile = PANEL_PROFILES['2.0']
    else:
        raise ValueError(
            f'Unsupported Pterodactyl Panel major version {parsed.major!r} '
            f'(supported tracks: {", ".join(sorted(PANEL_PROFILES))}).'
        )

    if panel_image:
        image = panel_image
    elif panel_version.strip().lstrip('v') == profile.track:
        image = profile.default_image
    else:
        tag = panel_version.strip()
        if not tag.startswith('v'):
            tag = f'v{tag}'
        image = f'ghcr.io/pterodactyl/panel:{tag}'

    return profile, image


def supported_panel_tracks_for_pydactyl(pydactyl_version: str) -> List[str]:
    """Return the list of Pterodactyl Panel tracks officially targeted by pydactyl_version."""
    # Handle editable/untagged local dev builds (e.g. '0.0.0.dev0') gracefully.
    parsed = parse_version(pydactyl_version)
    if parsed.major == 0 and parsed.minor == 0:
        return ['1.15']

    for rule in COMPATIBILITY_MATRIX:
        if matches_specifiers(pydactyl_version, rule.pydactyl_spec):
            return list(rule.supported_panel_tracks)
    return []


def is_compatible(pydactyl_version: str, panel_version: str) -> Tuple[bool, str]:
    """Check whether pydactyl_version officially supports panel_version.

    Returns:
        (compatible, explanation)
    """
    panel_track = parse_version(panel_version).major_minor
    supported = supported_panel_tracks_for_pydactyl(pydactyl_version)
    if panel_track in supported:
        return (
            True,
            f'pydactyl {pydactyl_version} officially supports Panel {panel_track}.x',
        )
    supported_str = ', '.join(supported) if supported else 'none'
    return (
        False,
        f'pydactyl {pydactyl_version} targets Panel track(s) [{supported_str}], '
        f'not Panel {panel_version} (track {panel_track}).',
    )
