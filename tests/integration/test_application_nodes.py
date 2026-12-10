"""Integration tests for the Pterodactyl Application Nodes & Allocations API (sync & async)."""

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


NODE_REQUIRED_KEYS = (
    'id', 'uuid', 'public', 'name', 'description', 'location_id',
    'fqdn', 'scheme', 'behind_proxy', 'maintenance_mode', 'memory',
    'memory_overallocate', 'disk', 'disk_overallocate', 'upload_size',
    'daemon_listen', 'daemon_sftp', 'daemon_base', 'created_at', 'updated_at',
)


def _resolve_location_id(app_client, panel_env) -> int:
    """Return an existing Location ID to attach test nodes to."""
    if panel_env.seed and panel_env.seed.get('location_id'):
        return int(panel_env.seed['location_id'])
    locs = app_client.locations.list_locations(params={'per_page': 10}).collect()
    if not locs:
        pytest.skip('At least one Location must exist on the Panel to test node creation.')
    return int(locs[0]['attributes']['id'])


@pytest.mark.requires_app_key
def test_nodes_and_allocations_crud_sync(app_client, panel_env, cleanup):
    """Create a Node + Allocations, verify known-good data, edit, and clean up (sync)."""
    location_id = _resolve_location_id(app_client, panel_env)

    node_name = unique_name('itest_node')
    node_fqdn = f'{node_name}.example.invalid'
    created = app_client.nodes.create_node(
        name=node_name,
        description='Integration test node',
        location_id=location_id,
        fqdn=node_fqdn,
        memory=2048,
        disk=10240,
        memory_overallocate=10,
        disk_overallocate=20,
        use_ssl=False,
        behind_proxy=False,
        daemon_base='/var/lib/pterodactyl/volumes',
        daemon_sftp=2022,
        daemon_listen=8080,
        upload_size=100,
        public=True,
        maintenance_mode=False,
    )
    node_attrs = assert_object_attributes(
        created,
        expected_object='node',
        expected_attrs={
            'name': node_name,
            'description': 'Integration test node',
            'location_id': location_id,
            'fqdn': node_fqdn,
            'scheme': 'http',
            'memory': 2048,
            'disk': 10240,
            'memory_overallocate': 10,
            'disk_overallocate': 20,
            'daemon_sftp': 2022,
            'daemon_listen': 8080,
            'upload_size': 100,
            'public': True,
            'maintenance_mode': False,
        },
        required_keys=NODE_REQUIRED_KEYS,
    )
    node_id = node_attrs['id']
    cleanup.add(lambda: app_client.nodes.delete_node(node_id))

    # Fetch node details with includes and verify against known-good values.
    details = app_client.nodes.get_node_details(node_id, includes=('location', 'allocations'))
    assert_object_attributes(
        details,
        expected_object='node',
        expected_attrs={'id': node_id, 'name': node_name, 'fqdn': node_fqdn},
    )
    rels = assert_includes_present(details, ('location', 'allocations'))
    assert rels['location']['attributes']['id'] == location_id

    # Verify list_nodes pagination & presence.
    listed = app_client.nodes.list_nodes(params={'per_page': 50})
    nodes = assert_paginated_response(listed, expected_item_object='node')
    assert any(n['attributes']['id'] == node_id for n in nodes)

    # Verify Wings configuration payload shape.
    cfg = app_client.nodes.get_node_config(node_id)
    assert isinstance(cfg, dict)
    for key in ('uuid', 'token_id', 'token', 'api', 'system', 'remote'):
        assert key in cfg, f'Expected {key!r} in node configuration'
    assert cfg['uuid'] == node_attrs['uuid']

    # Create allocations, verify via list_node_allocations, then delete them.
    alloc_resp = app_client.nodes.create_allocations(
        node_id=node_id,
        ip='127.0.0.1',
        ports=['30100', '30101-30102'],
        alias='alloc.example.invalid',
    )
    assert alloc_resp.status_code == 204

    allocs_page = app_client.nodes.list_node_allocations(node_id, params={'per_page': 50})
    allocs = assert_paginated_response(allocs_page, expected_item_object='allocation')
    ports = sorted(a['attributes']['port'] for a in allocs)
    assert ports == [30100, 30101, 30102]
    for alloc in allocs:
        assert alloc['attributes']['ip'] == '127.0.0.1'
        assert alloc['attributes']['alias'] == 'alloc.example.invalid'
        assert alloc['attributes']['assigned'] is False

    # Delete one allocation and verify remaining count.
    first_alloc_id = allocs[0]['attributes']['id']
    del_resp = app_client.nodes.delete_allocation(node_id, first_alloc_id)
    assert del_resp.status_code == 204
    remaining = app_client.nodes.list_node_allocations(node_id).collect()
    assert len(remaining) == 2

    # Delete remaining allocations and node, then verify 404.
    for alloc in remaining:
        app_client.nodes.delete_allocation(node_id, alloc['attributes']['id'])
    app_client.nodes.delete_node(node_id)
    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.nodes.get_node_details(node_id)
    assert exc_info.value.response.status_code == 404


@pytest.mark.requires_app_key
def test_nodes_crud_async(make_async_app_client, app_client, panel_env, cleanup):
    """Create, inspect, edit, allocate, and delete a Node using AsyncPterodactylClient."""
    location_id = _resolve_location_id(app_client, panel_env)

    node_name = unique_name('anode')
    node_fqdn = f'{node_name}.example.invalid'
    created_node_id = None

    async def _run():
        nonlocal created_node_id
        async with make_async_app_client() as api:
            created = await api.nodes.create_node(
                name=node_name,
                description='Async integration node',
                location_id=location_id,
                fqdn=node_fqdn,
                memory=1024,
                disk=4096,
                use_ssl=False,
            )
            attrs = assert_object_attributes(
                created,
                expected_object='node',
                expected_attrs={'name': node_name, 'fqdn': node_fqdn, 'memory': 1024},
                required_keys=NODE_REQUIRED_KEYS,
            )
            created_node_id = attrs['id']
            cleanup.add(lambda: app_client.nodes.delete_node(created_node_id))

            details = await api.nodes.get_node_details(created_node_id)
            assert details['attributes']['name'] == node_name

            cfg = await api.nodes.get_node_config(created_node_id)
            assert cfg['uuid'] == attrs['uuid']

            nodes_page = await api.nodes.list_nodes(params={'per_page': 50})
            nodes = await assert_async_paginated_response(nodes_page, expected_item_object='node')
            assert any(n['attributes']['id'] == created_node_id for n in nodes)

            await api.nodes.create_allocations(created_node_id, '127.0.0.1', ['30200'])
            allocs_page = await api.nodes.list_node_allocations(created_node_id)
            allocs = await assert_async_paginated_response(
                allocs_page,
                expected_item_object='allocation',
            )
            assert len(allocs) == 1
            assert allocs[0]['attributes']['port'] == 30200

            await api.nodes.delete_allocation(created_node_id, allocs[0]['attributes']['id'])
            await api.nodes.delete_node(created_node_id)

    run_async(_run())

    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.nodes.get_node_details(created_node_id)
    assert exc_info.value.response.status_code == 404


@pytest.mark.requires_app_key
@pytest.mark.requires_wings
def test_node_edit_wings_sync(app_client, panel_env, cleanup):
    """Verify edit_node (Panel pushes updated config.yml to Wings on PATCH)."""
    location_id = _resolve_location_id(app_client, panel_env)
    node_name = unique_name('itest_edit_node')
    node_fqdn = f'{node_name}.example.invalid'
    created = app_client.nodes.create_node(
        name=node_name,
        description='Node for edit_node test',
        location_id=location_id,
        fqdn=node_fqdn,
        memory=2048,
        disk=10240,
        use_ssl=False,
    )
    node_id = created['attributes']['id']
    cleanup.add(lambda: app_client.nodes.delete_node(node_id))

    updated_name = unique_name('itest_node_ed')
    edited = app_client.nodes.edit_node(
        node_id=node_id,
        name=updated_name,
        description='Updated node description',
        location_id=location_id,
        fqdn=node_fqdn,
        use_ssl=False,
        behind_proxy=True,
        maintenance_mode=True,
        memory=4096,
        memory_overallocate=0,
        disk=20480,
        disk_overallocate=0,
        upload_size=200,
        daemon_sftp=2023,
        daemon_listen=8081,
    )
    assert_object_attributes(
        edited,
        expected_object='node',
        expected_attrs={
            'id': node_id,
            'name': updated_name,
            'description': 'Updated node description',
            'behind_proxy': True,
            'maintenance_mode': True,
            'memory': 4096,
            'disk': 20480,
            'upload_size': 200,
            'daemon_sftp': 2023,
            'daemon_listen': 8081,
        },
    )
