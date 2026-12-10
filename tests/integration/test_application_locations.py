"""Integration tests for the Pterodactyl Application Locations API (sync & async)."""

import pytest
import requests

from tests.integration.helpers import (
    assert_async_paginated_response,
    assert_includes_present,
    assert_object_attributes,
    assert_paginated_response,
    run_async,
    unique_name,
)


LOCATION_REQUIRED_KEYS = ('id', 'short', 'long', 'created_at', 'updated_at')


@pytest.mark.requires_app_key
def test_locations_read_sync(app_client, panel_env):
    """List locations and fetch details with includes (sync)."""
    listed = app_client.locations.list_locations(
        includes=('nodes', 'servers'),
        params={'per_page': 50},
    )
    items = assert_paginated_response(listed, expected_item_object='location')
    if not items:
        pytest.skip('No locations exist on the Panel.')

    first = items[0]
    attrs = assert_object_attributes(
        first,
        expected_object='location',
        required_keys=LOCATION_REQUIRED_KEYS,
    )
    assert_includes_present(first, ('nodes', 'servers'))

    fetched = app_client.locations.get_location_info(
        attrs['id'],
        includes=('nodes', 'servers'),
    )
    assert_object_attributes(
        fetched,
        expected_object='location',
        expected_attrs={
            'id': attrs['id'],
            'short': attrs['short'],
            'long': attrs['long'],
        },
        required_keys=LOCATION_REQUIRED_KEYS,
    )
    assert_includes_present(fetched, ('nodes', 'servers'))

    if panel_env.seed and panel_env.seed.get('location_id'):
        seed_loc = app_client.locations.get_location_info(panel_env.seed['location_id'])
        assert seed_loc['attributes']['short'] == panel_env.seed['location_short']


@pytest.mark.requires_app_key
def test_locations_read_async(make_async_app_client):
    """List locations and fetch details using AsyncPterodactylClient."""

    async def _run():
        async with make_async_app_client() as api:
            listed = await api.locations.list_locations(params={'per_page': 50})
            items = await assert_async_paginated_response(listed, expected_item_object='location')
            if not items:
                pytest.skip('No locations exist on the Panel.')
            loc_id = items[0]['attributes']['id']
            fetched = await api.locations.get_location_info(loc_id, includes=('nodes',))
            assert_object_attributes(
                fetched,
                expected_object='location',
                expected_attrs={'id': loc_id},
                required_keys=LOCATION_REQUIRED_KEYS,
            )
            assert_includes_present(fetched, ('nodes',))

    run_async(_run())


@pytest.mark.requires_app_key
@pytest.mark.xfail(
    strict=True,
    reason='Known pydactyl bug: Locations.create_location/edit_location send '
           'shortcode/description instead of short/long required by Pterodactyl API.',
)
def test_locations_crud_sync(app_client, cleanup):
    """Create, read, update, and delete a Location using the sync client.

    Note: Pterodactyl's API expects JSON keys ``short`` and ``long``; if
    pydactyl sends ``shortcode``/``description``, this test intentionally
    catches the 422 ValidationException against a real Panel.
    """
    shortcode = unique_name('loc')
    description = f'Integration test location {shortcode}'

    created = app_client.locations.create_location(
        shortcode=shortcode,
        description=description,
    )
    created_attrs = assert_object_attributes(
        created,
        expected_object='location',
        expected_attrs={'short': shortcode, 'long': description},
        required_keys=LOCATION_REQUIRED_KEYS,
    )
    location_id = created_attrs['id']
    cleanup.add(lambda: app_client.locations.delete_location(location_id))

    fetched = app_client.locations.get_location_info(location_id)
    assert_object_attributes(
        fetched,
        expected_object='location',
        expected_attrs={'id': location_id, 'short': shortcode, 'long': description},
    )

    new_short = unique_name('loced')
    new_desc = f'Updated location description {new_short}'
    edited = app_client.locations.edit_location(
        location_id=location_id,
        shortcode=new_short,
        description=new_desc,
    )
    assert_object_attributes(
        edited,
        expected_object='location',
        expected_attrs={'id': location_id, 'short': new_short, 'long': new_desc},
    )

    app_client.locations.delete_location(location_id)
    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.locations.get_location_info(location_id)
    assert exc_info.value.response.status_code == 404


@pytest.mark.requires_app_key
@pytest.mark.xfail(
    strict=True,
    reason='Known pydactyl bug: AsyncLocations.create_location/edit_location send '
           'shortcode/description instead of short/long required by Pterodactyl API.',
)
def test_locations_crud_async(make_async_app_client, app_client, cleanup):
    """Create, read, update, and delete a Location using AsyncPterodactylClient."""
    shortcode = unique_name('aloc')
    description = f'Async integration test location {shortcode}'
    created_id = None

    async def _run():
        nonlocal created_id
        async with make_async_app_client() as api:
            created = await api.locations.create_location(
                shortcode=shortcode,
                description=description,
            )
            attrs = assert_object_attributes(
                created,
                expected_object='location',
                expected_attrs={'short': shortcode, 'long': description},
                required_keys=LOCATION_REQUIRED_KEYS,
            )
            created_id = attrs['id']
            cleanup.add(lambda: app_client.locations.delete_location(created_id))

            updated_desc = f'Updated async description {shortcode}'
            edited = await api.locations.edit_location(
                created_id,
                shortcode=shortcode,
                description=updated_desc,
            )
            assert edited['attributes']['long'] == updated_desc

            await api.locations.delete_location(created_id)

    run_async(_run())

    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.locations.get_location_info(created_id)
    assert exc_info.value.response.status_code == 404
