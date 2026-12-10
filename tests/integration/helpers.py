"""Shared helpers and known-good schema validators for integration tests."""

import asyncio
import secrets
from typing import Any, Callable, Coroutine, Dict, Iterable, List, Optional, TypeVar

from pydactyl.responses import PaginatedResponse


T = TypeVar('T')


def run_async(coro: Coroutine[Any, Any, T]) -> T:
    """Run an async coroutine in a fresh event loop."""
    return asyncio.run(coro)


def unique_suffix(length: int = 8) -> str:
    """Return a short random lowercase hex suffix for test resource isolation."""
    return secrets.token_hex(length // 2)


def unique_name(prefix: str = 'itest') -> str:
    """Return a unique, Pterodactyl-safe resource name."""
    return f'{prefix}_{unique_suffix()}'


def unique_email(prefix: str = 'itest') -> str:
    """Return a unique test email under the RFC 2606 .invalid TLD."""
    return f'{prefix}_{unique_suffix()}@example.invalid'


def strong_test_password() -> str:
    """Generate a random strong password for ephemeral test accounts."""
    return f'Itest!{secrets.token_urlsafe(16)}9a'


def assert_object_attributes(
    payload: Dict[str, Any],
    expected_object: str,
    expected_attrs: Optional[Dict[str, Any]] = None,
    required_keys: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Validate a standard Pterodactyl Fractal single-object response.

    Compares the returned object envelope and attributes against known-good
    expected values and required schema keys.
    """
    assert isinstance(payload, dict), f'Expected dict response, got {type(payload).__name__}'
    assert payload.get('object') == expected_object, (
        f'Expected object={expected_object!r}, got {payload.get("object")!r}'
    )
    attrs = payload.get('attributes')
    assert isinstance(attrs, dict), f'Expected dict attributes, got {type(attrs).__name__}'

    if required_keys:
        missing = [k for k in required_keys if k not in attrs]
        assert not missing, f'Missing required keys {missing} in {expected_object} attributes'

    if expected_attrs:
        for key, expected_val in expected_attrs.items():
            assert key in attrs, f'Expected attribute {key!r} missing from {expected_object}'
            assert attrs[key] == expected_val, (
                f'Mismatch for {expected_object}.attributes[{key!r}]: '
                f'expected {expected_val!r}, got {attrs[key]!r}'
            )
    return attrs


def assert_pagination_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Validate standard Pterodactyl pagination metadata."""
    assert isinstance(meta, dict), f'Expected meta dict, got {type(meta).__name__}'
    pagination = meta.get('pagination')
    assert isinstance(pagination, dict), 'Expected meta.pagination dict'
    for key in ('total', 'count', 'per_page', 'current_page', 'total_pages'):
        assert key in pagination, f'Missing pagination key {key!r}'
        assert isinstance(pagination[key], int), f'pagination.{key} must be int'
    assert pagination['current_page'] >= 1
    assert pagination['total'] >= pagination['count']
    return pagination


def assert_paginated_response(
    response: PaginatedResponse,
    expected_item_object: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Validate a PaginatedResponse object and return its collected items."""
    assert isinstance(response, PaginatedResponse), (
        f'Expected PaginatedResponse, got {type(response).__name__}'
    )
    assert_pagination_meta(response.meta)
    items = response.collect()
    assert isinstance(items, list)
    if expected_item_object:
        for item in items:
            assert item.get('object') == expected_item_object, (
                f'Expected item object={expected_item_object!r}, got {item.get("object")!r}'
            )
            assert isinstance(item.get('attributes'), dict)
    return items


async def assert_async_paginated_response(
    response: PaginatedResponse,
    expected_item_object: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Validate an async PaginatedResponse via collect_async() and return items."""
    assert isinstance(response, PaginatedResponse)
    assert_pagination_meta(response.meta)
    items = await response.collect_async()
    assert isinstance(items, list)
    if expected_item_object:
        for item in items:
            assert item.get('object') == expected_item_object
            assert isinstance(item.get('attributes'), dict)
    return items


def assert_includes_present(
    payload: Dict[str, Any],
    expected_relationships: Iterable[str],
) -> Dict[str, Any]:
    """Verify that requested `includes` appear in attributes.relationships."""
    attrs = payload.get('attributes', payload)
    relationships = attrs.get('relationships')
    assert isinstance(relationships, dict), (
        f'Expected relationships dict when includes requested, got {relationships!r}'
    )
    for rel in expected_relationships:
        assert rel in relationships, (
            f'Expected included relationship {rel!r} in {list(relationships.keys())}'
        )
    return relationships


class CleanupStack:
    """LIFO cleanup registry that runs registered teardown callbacks safely."""

    def __init__(self) -> None:
        self._callbacks: List[Callable[[], Any]] = []

    def add(self, fn: Callable[[], Any]) -> None:
        self._callbacks.append(fn)

    def run_all(self) -> None:
        while self._callbacks:
            cb = self._callbacks.pop()
            try:
                cb()
            except Exception:  # noqa: BLE001
                # Best-effort cleanup so earlier resources still get removed.
                pass
