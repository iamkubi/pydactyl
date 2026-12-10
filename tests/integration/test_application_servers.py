"""Integration tests for the Pterodactyl Application Servers API (sync & async)."""

import pytest

from tests.integration.helpers import (
    assert_async_paginated_response,
    assert_includes_present,
    assert_object_attributes,
    assert_paginated_response,
    run_async,
    unique_name,
)


SERVER_REQUIRED_KEYS = (
    'id', 'uuid', 'identifier', 'name', 'description',
    'limits', 'feature_limits', 'user', 'node', 'allocation',
    'egg', 'container', 'created_at', 'updated_at',
)


@pytest.mark.requires_app_key
def test_application_servers_read_and_update_sync(app_client, seed_server, cleanup):
    """Verify list, get (by id & external_id), update details/build/startup, and databases (sync)."""
    server_id = seed_server.get('server_id')
    if not server_id:
        pytest.skip('Application server tests require numeric server_id.')

    # List servers with includes and verify known-good seeded server is present.
    listed = app_client.servers.list_servers(
        includes=('node', 'user', 'allocations', 'egg'),
        params={'per_page': 50},
    )
    servers = assert_paginated_response(listed, expected_item_object='server')
    matching = [s for s in servers if s['attributes']['id'] == server_id]
    assert len(matching) == 1
    assert_includes_present(matching[0], ('node', 'user', 'allocations', 'egg'))

    # Fetch server info (detail=True and detail=False).
    original_detail = app_client.servers.get_server_info(
        server_id=server_id,
        detail=True,
        includes=('node', 'allocations'),
    )
    orig = assert_object_attributes(
        original_detail,
        expected_object='server',
        expected_attrs={'id': server_id},
        required_keys=SERVER_REQUIRED_KEYS,
    )
    assert_includes_present(original_detail, ('node', 'allocations'))

    flat = app_client.servers.get_server_info(server_id=server_id, detail=False)
    assert flat['id'] == server_id
    assert flat['uuid'] == orig['uuid']

    # Lookup by external_id if set.
    if orig.get('external_id'):
        by_ext = app_client.servers.get_server_info(
            external_id=orig['external_id'],
            detail=True,
        )
        assert by_ext['attributes']['id'] == server_id

    # Register cleanup to restore original details, build, and startup even on failure.
    cleanup.add(
        lambda: app_client.servers.update_server_details(
            server_id=server_id,
            name=orig['name'],
            user_id=orig['user'],
            external_id=orig.get('external_id'),
            description=orig.get('description') or '',
        )
    )
    cleanup.add(
        lambda: app_client.servers.update_server_build(
            server_id=server_id,
            allocation_id=orig['allocation'],
            memory_limit=orig['limits']['memory'],
            swap_limit=orig['limits']['swap'],
            disk_limit=orig['limits']['disk'],
            cpu_limit=orig['limits']['cpu'],
            io_limit=orig['limits']['io'],
            database_limit=orig['feature_limits']['databases'],
            allocation_limit=orig['feature_limits']['allocations'],
            backup_limit=orig['feature_limits']['backups'],
            oom_disabled=orig['limits'].get('oom_disabled', True),
        )
    )
    cleanup.add(
        lambda: app_client.servers.update_server_startup(
            server_id=server_id,
            egg_id=orig['egg'],
            environment=orig['container']['environment'],
            docker_image=orig['container']['image'],
            startup_cmd=orig['container']['startup_command'],
            skip_scripts=False,
        )
    )

    # Update server details and verify known-good values.
    # Note: sync update_server_* methods return requests.Response (json=False).
    new_name = unique_name('srv_det')
    new_desc = f'Updated description {new_name}'
    updated_details_resp = app_client.servers.update_server_details(
        server_id=server_id,
        name=new_name,
        user_id=orig['user'],
        external_id=orig.get('external_id'),
        description=new_desc,
    )
    assert updated_details_resp.status_code == 200
    assert_object_attributes(
        updated_details_resp.json(),
        expected_object='server',
        expected_attrs={'id': server_id, 'name': new_name, 'description': new_desc},
    )

    # Update server build limits and verify.
    new_memory = orig['limits']['memory'] + 128
    updated_build_resp = app_client.servers.update_server_build(
        server_id=server_id,
        allocation_id=orig['allocation'],
        memory_limit=new_memory,
        swap_limit=orig['limits']['swap'],
        disk_limit=orig['limits']['disk'],
        cpu_limit=orig['limits']['cpu'],
        io_limit=orig['limits']['io'],
        database_limit=orig['feature_limits']['databases'],
        allocation_limit=orig['feature_limits']['allocations'],
        backup_limit=orig['feature_limits']['backups'],
        oom_disabled=True,
    )
    assert updated_build_resp.status_code == 200
    assert updated_build_resp.json()['attributes']['limits']['memory'] == new_memory

    # Update server startup and verify.
    updated_startup_resp = app_client.servers.update_server_startup(
        server_id=server_id,
        egg_id=orig['egg'],
        environment=orig['container']['environment'],
        docker_image=orig['container']['image'],
        startup_cmd=orig['container']['startup_command'],
        skip_scripts=True,
    )
    assert updated_startup_resp.status_code == 200
    assert updated_startup_resp.json()['attributes']['id'] == server_id


@pytest.mark.requires_app_key
def test_application_servers_read_async(make_async_app_client, seed_server):
    """Verify list_servers and get_server_info via AsyncPterodactylClient."""
    server_id = seed_server.get('server_id')
    if not server_id:
        pytest.skip('Application server tests require numeric server_id.')

    async def _run():
        async with make_async_app_client() as api:
            listed = await api.servers.list_servers(params={'per_page': 50})
            items = await assert_async_paginated_response(listed, expected_item_object='server')
            assert any(s['attributes']['id'] == server_id for s in items)

            info = await api.servers.get_server_info(server_id=server_id, detail=True)
            assert_object_attributes(
                info,
                expected_object='server',
                expected_attrs={'id': server_id},
                required_keys=SERVER_REQUIRED_KEYS,
            )

    run_async(_run())


@pytest.mark.requires_app_key
@pytest.mark.xfail(
    strict=True,
    reason='Known pydactyl bug: Servers.list_server_databases wraps response in '
           'PaginatedResponse, but Pterodactyl omits the meta pagination key.',
)
def test_application_server_databases_sync(app_client, seed_server):
    """Verify Application list_server_databases (sync)."""
    server_id = seed_server.get('server_id')
    if not server_id:
        pytest.skip('Application server tests require numeric server_id.')
    dbs = app_client.servers.list_server_databases(server_id)
    assert_paginated_response(dbs)


@pytest.mark.requires_app_key
@pytest.mark.xfail(
    strict=True,
    reason='Known pydactyl bug: AsyncServers.list_server_databases wraps response in '
           'PaginatedResponse, but Pterodactyl omits the meta pagination key.',
)
def test_application_server_databases_async(make_async_app_client, seed_server):
    """Verify Application list_server_databases (async)."""
    server_id = seed_server.get('server_id')
    if not server_id:
        pytest.skip('Application server tests require numeric server_id.')

    async def _run():
        async with make_async_app_client() as api:
            dbs = await api.servers.list_server_databases(server_id)
            await assert_async_paginated_response(dbs)

    run_async(_run())


@pytest.mark.requires_app_key
@pytest.mark.requires_wings
def test_application_server_wings_lifecycle_sync(app_client, seed_server):
    """Verify suspend/unsuspend endpoints when a live Wings daemon is connected."""
    server_id = seed_server.get('server_id')
    if not server_id:
        pytest.skip('Requires numeric server_id.')

    app_client.servers.suspend_server(server_id)
    try:
        info = app_client.servers.get_server_info(server_id=server_id, detail=False)
        assert info.get('suspended') is True or info.get('status') == 'suspended'
    finally:
        app_client.servers.unsuspend_server(server_id)

    info_after = app_client.servers.get_server_info(server_id=server_id, detail=False)
    assert info_after.get('suspended') is False
