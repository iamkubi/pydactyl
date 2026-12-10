"""Integration tests for Pterodactyl Nests (v1.x) and Panel 2.0 Eggs/Tags transition."""

import pytest
import requests

from tests.integration.helpers import (
    assert_async_paginated_response,
    assert_includes_present,
    assert_object_attributes,
    assert_paginated_response,
    run_async,
)


NEST_REQUIRED_KEYS = ('id', 'uuid', 'author', 'name', 'description', 'created_at', 'updated_at')
EGG_REQUIRED_KEYS = ('id', 'uuid', 'name', 'startup', 'created_at', 'updated_at')


@pytest.mark.requires_app_key
@pytest.mark.requires_panel('<2.0')
def test_nests_and_eggs_sync_v1(app_client):
    """Verify Application Nests and Eggs endpoints against Pterodactyl Panel 1.x (sync)."""
    nests_page = app_client.nests.list_nests(includes=('eggs',))
    nests = assert_paginated_response(nests_page, expected_item_object='nest')
    assert len(nests) >= 1, 'Expected at least one seeded nest on Panel 1.x'

    first_nest = nests[0]
    nest_attrs = assert_object_attributes(
        first_nest,
        expected_object='nest',
        required_keys=NEST_REQUIRED_KEYS,
    )
    nest_id = nest_attrs['id']
    assert_includes_present(first_nest, ('eggs',))

    nest_info = app_client.nests.get_nest_info(nest_id, includes=('eggs',))
    assert_object_attributes(
        nest_info,
        expected_object='nest',
        expected_attrs={'id': nest_id, 'name': nest_attrs['name']},
        required_keys=NEST_REQUIRED_KEYS,
    )

    eggs_resp = app_client.nests.get_eggs_in_nest(nest_id, includes=('nest', 'variables'))
    assert eggs_resp.get('object') == 'list'
    eggs = eggs_resp.get('data', [])
    assert len(eggs) >= 1, f'Expected at least one egg in nest {nest_id}'

    first_egg = eggs[0]
    egg_attrs = assert_object_attributes(
        first_egg,
        expected_object='egg',
        expected_attrs={'nest': nest_id},
        required_keys=EGG_REQUIRED_KEYS,
    )
    assert_includes_present(first_egg, ('nest', 'variables'))

    egg_info = app_client.nests.get_egg_info(
        nest_id=nest_id,
        egg_id=egg_attrs['id'],
        includes=('nest', 'variables'),
    )
    assert_object_attributes(
        egg_info,
        expected_object='egg',
        expected_attrs={
            'id': egg_attrs['id'],
            'uuid': egg_attrs['uuid'],
            'name': egg_attrs['name'],
            'nest': nest_id,
        },
        required_keys=EGG_REQUIRED_KEYS,
    )


@pytest.mark.requires_app_key
@pytest.mark.requires_panel('<2.0')
def test_nests_and_eggs_async_v1(make_async_app_client):
    """Verify Application Nests and Eggs endpoints against Pterodactyl Panel 1.x (async)."""

    async def _run():
        async with make_async_app_client() as api:
            nests_page = await api.nests.list_nests()
            nests = await assert_async_paginated_response(nests_page, expected_item_object='nest')
            assert len(nests) >= 1

            nest_id = nests[0]['attributes']['id']
            nest_info = await api.nests.get_nest_info(nest_id)
            assert nest_info['attributes']['id'] == nest_id

            eggs_resp = await api.nests.get_eggs_in_nest(nest_id)
            eggs = eggs_resp.get('data', [])
            assert len(eggs) >= 1

            egg_id = eggs[0]['attributes']['id']
            egg_info = await api.nests.get_egg_info(nest_id, egg_id)
            assert egg_info['attributes']['id'] == egg_id

    run_async(_run())


@pytest.mark.requires_app_key
@pytest.mark.requires_panel('>=2.0')
def test_panel_v2_removed_nests_and_exposes_eggs_and_tags(panel_env, app_client):
    """Verify Panel 2.0 breaking change: /nests returns 404 while /eggs and /tags work."""
    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.nests.list_nests()
    assert exc_info.value.response.status_code == 404

    headers = {
        'Authorization': f'Bearer {panel_env.app_api_key}',
        'Accept': 'application/json',
    }
    eggs_resp = requests.get(
        f'{panel_env.url}/api/application/eggs',
        headers=headers,
        timeout=15,
    )
    assert eggs_resp.status_code == 200
    eggs_data = eggs_resp.json()
    assert eggs_data.get('object') == 'list'
    assert len(eggs_data.get('data', [])) >= 1
    assert eggs_data['data'][0].get('object') == 'egg'

    tags_resp = requests.get(
        f'{panel_env.url}/api/application/tags',
        headers=headers,
        timeout=15,
    )
    assert tags_resp.status_code == 200
    tags_data = tags_resp.json()
    assert tags_data.get('object') == 'list'


@pytest.mark.requires_app_key
@pytest.mark.requires_panel('>=2.0')
@pytest.mark.requires_pydactyl('>=2.2')
def test_pydactyl_v22_eggs_and_tags_endpoints(app_client):
    """Placeholder contract test for pydactyl 2.2+ Panel 2.0 Eggs & Tags APIs."""
    assert hasattr(app_client, 'eggs'), 'pydactyl 2.2+ should expose app_client.eggs'
    assert hasattr(app_client, 'tags'), 'pydactyl 2.2+ should expose app_client.tags'
