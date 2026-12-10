"""Integration tests for the Pterodactyl Client Servers API (sync & async)."""

import pytest

from tests.integration.helpers import (
    assert_async_paginated_response,
    assert_object_attributes,
    assert_paginated_response,
    run_async,
    strong_test_password,
    unique_email,
    unique_name,
)


CLIENT_SERVER_REQUIRED_KEYS = (
    'identifier', 'uuid', 'name', 'description',
    'limits', 'feature_limits', 'sftp_details',
)


@pytest.mark.requires_client_key
def test_client_permissions_and_server_read_sync(client_api, seed_server):
    """Verify list_permissions, list_servers, get_server, and get_websocket (sync)."""
    perms = client_api.client.servers.list_permissions()
    perm_attrs = assert_object_attributes(perms, expected_object='system_permissions')
    perm_groups = perm_attrs.get('permissions', {})
    for group in ('control', 'user', 'file', 'schedule', 'allocation', 'startup', 'settings'):
        assert group in perm_groups, f'Expected permission group {group!r}'

    server_ident = seed_server['server_identifier']

    listed = client_api.client.servers.list_servers(params={'per_page': 50})
    servers = assert_paginated_response(listed, expected_item_object='server')
    assert any(s['attributes']['identifier'] == server_ident for s in servers)

    srv_detail = client_api.client.servers.get_server(server_ident, detail=True)
    attrs = assert_object_attributes(
        srv_detail,
        expected_object='server',
        expected_attrs={'identifier': server_ident},
        required_keys=CLIENT_SERVER_REQUIRED_KEYS,
    )

    srv_flat = client_api.client.servers.get_server(server_ident, detail=False)
    assert srv_flat['identifier'] == server_ident
    assert srv_flat['uuid'] == attrs['uuid']

    # get_websocket signs a Wings JWT on the Panel (no live Wings daemon needed).
    ws = client_api.client.servers.get_websocket(server_ident)
    assert isinstance(ws, dict)
    ws_data = ws.get('data', {})
    assert isinstance(ws_data.get('token'), str) and ws_data['token'].count('.') == 2
    assert isinstance(ws_data.get('socket'), str) and ws_data['socket'].startswith(('ws://', 'wss://'))


@pytest.mark.requires_client_key
def test_client_settings_rename_sync(client_api, seed_server, cleanup):
    """Verify settings.rename_server updates name/description and restores original."""
    server_ident = seed_server['server_identifier']
    orig = client_api.client.servers.get_server(server_ident, detail=False)
    orig_name = orig['name']
    orig_desc = orig.get('description') or ''

    cleanup.add(
        lambda: client_api.client.servers.settings.rename_server(
            server_ident, orig_name, orig_desc,
        )
    )

    new_name = unique_name('renamed')
    new_desc = f'Renamed description {new_name}'
    client_api.client.servers.settings.rename_server(server_ident, new_name, new_desc)

    after = client_api.client.servers.get_server(server_ident, detail=False)
    assert after['name'] == new_name
    assert after['description'] == new_desc


@pytest.mark.requires_client_key
def test_client_startup_variables_sync(client_api, seed_server, cleanup):
    """Verify startup.list_variables and startup.update_variable round-trip."""
    server_ident = seed_server['server_identifier']
    resp = client_api.client.servers.startup.list_variables(server_ident)
    assert resp.get('object') == 'list'
    variables = resp.get('data', [])
    assert isinstance(variables, list)

    # Pick an editable string variable if available to verify update_variable.
    editable = None
    for item in variables:
        v = item.get('attributes', {})
        rules = str(v.get('rules', ''))
        if v.get('is_editable') and 'string' in rules and 'in:' not in rules and 'regex' not in rules:
            editable = v
            break

    if editable is None:
        return

    env_key = editable['env_variable']
    orig_val = editable.get('server_value') or editable.get('default_value') or ''
    new_val = unique_name('val')

    cleanup.add(
        lambda: client_api.client.servers.startup.update_variable(
            server_ident, env_key, orig_val,
        )
    )
    updated = client_api.client.servers.startup.update_variable(server_ident, env_key, new_val)
    assert_object_attributes(
        updated,
        expected_object='egg_variable',
        expected_attrs={'env_variable': env_key, 'server_value': new_val},
    )


@pytest.mark.requires_client_key
def test_client_schedules_and_tasks_crud_sync(client_api, seed_server, cleanup):
    """Create, read, update, add/edit/delete tasks, and delete a Schedule (sync)."""
    server_ident = seed_server['server_identifier']
    sched_name = unique_name('sched')

    created = client_api.client.servers.schedules.create_schedule(
        server_id=server_ident,
        name=sched_name,
        minute='*/15',
        hour='*',
        day_of_week='*',
        day_of_month='*',
        month='*',
        is_active=True,
        only_when_online=False,
    )
    sched_attrs = assert_object_attributes(
        created,
        expected_object='server_schedule',
        expected_attrs={'name': sched_name, 'is_active': True, 'only_when_online': False},
        required_keys=('id', 'name', 'cron', 'is_active', 'created_at', 'updated_at'),
    )
    schedule_id = sched_attrs['id']
    assert sched_attrs['cron']['minute'] == '*/15'
    cleanup.add(
        lambda: client_api.client.servers.schedules.delete_schedule(server_ident, schedule_id)
    )

    # Verify schedule appears in list_schedules and get_schedule_details.
    listed = client_api.client.servers.schedules.list_schedules(server_ident)
    assert listed.get('object') == 'list'
    assert any(s['attributes']['id'] == schedule_id for s in listed.get('data', []))

    details = client_api.client.servers.schedules.get_schedule_details(server_ident, schedule_id)
    assert details['attributes']['name'] == sched_name

    # Update schedule and verify known-good changes.
    updated_name = unique_name('sched_ed')
    updated = client_api.client.servers.schedules.update_schedule(
        server_id=server_ident,
        schedule_id=schedule_id,
        name=updated_name,
        minute='30',
        hour='4',
        day_of_week='1',
        day_of_month='*',
        month='*',
        is_active=False,
        only_when_online=True,
    )
    assert_object_attributes(
        updated,
        expected_object='server_schedule',
        expected_attrs={'id': schedule_id, 'name': updated_name, 'is_active': False},
    )
    assert updated['attributes']['cron']['minute'] == '30'
    assert updated['attributes']['cron']['hour'] == '4'

    # Create, update, and delete a schedule task.
    task = client_api.client.servers.schedules.create_task(
        server_id=server_ident,
        schedule_id=schedule_id,
        action='command',
        payload='say hello integration',
        time_offset='5',
        continue_on_failure=True,
    )
    task_attrs = assert_object_attributes(
        task,
        expected_object='schedule_task',
        expected_attrs={
            'action': 'command',
            'payload': 'say hello integration',
            'time_offset': 5,
            'continue_on_failure': True,
        },
        required_keys=('id', 'sequence_id', 'action', 'payload', 'time_offset'),
    )
    task_id = task_attrs['id']

    updated_task = client_api.client.servers.schedules.update_task(
        server_id=server_ident,
        schedule_id=schedule_id,
        task_id=task_id,
        action='power',
        payload='restart',
        time_offset='10',
        continue_on_failure=False,
    )
    assert_object_attributes(
        updated_task,
        expected_object='schedule_task',
        expected_attrs={
            'id': task_id,
            'action': 'power',
            'payload': 'restart',
            'time_offset': 10,
            'continue_on_failure': False,
        },
    )

    client_api.client.servers.schedules.delete_task(server_ident, schedule_id, task_id)
    details_after_task_del = client_api.client.servers.schedules.get_schedule_details(
        server_ident, schedule_id,
    )
    tasks_rel = details_after_task_del['attributes']['relationships']['tasks']['data']
    assert not any(t['attributes']['id'] == task_id for t in tasks_rel)

    # Delete schedule and verify removal.
    client_api.client.servers.schedules.delete_schedule(server_ident, schedule_id)
    listed_after = client_api.client.servers.schedules.list_schedules(server_ident)
    assert not any(s['attributes']['id'] == schedule_id for s in listed_after.get('data', []))


@pytest.mark.requires_client_key
def test_client_network_allocations_sync(panel_env, client_api, seed_server, cleanup):
    """Verify network list_allocations, set_allocation_note, assign, primary switch, and unassign."""
    server_ident = seed_server['server_identifier']

    initial = client_api.client.servers.network.list_allocations(server_ident)
    assert initial.get('object') == 'list'
    allocs = initial.get('data', [])
    assert len(allocs) >= 1

    primary = next(a['attributes'] for a in allocs if a['attributes'].get('is_default'))
    primary_id = primary['id']
    orig_notes = primary.get('notes') or ''

    # Update allocation note and verify.
    test_note = f'Integration test note {unique_name("net")}'
    cleanup.add(
        lambda: client_api.client.servers.network.set_allocation_note(
            server_ident, primary_id, orig_notes,
        )
    )
    noted = client_api.client.servers.network.set_allocation_note(
        server_ident, primary_id, test_note,
    )
    assert_object_attributes(
        noted,
        expected_object='allocation',
        expected_attrs={'id': primary_id, 'notes': test_note},
    )

    # Full assign / primary switch / unassign cycle when running on our seeded Docker panel.
    if panel_env.managed_by_docker and seed_server.get('extra_allocation_ids'):
        assigned = client_api.client.servers.network.assign_allocation(server_ident)
        assigned_attrs = assert_object_attributes(
            assigned,
            expected_object='allocation',
            expected_attrs={'is_default': False},
            required_keys=('id', 'ip', 'port', 'is_default'),
        )
        new_alloc_id = assigned_attrs['id']
        cleanup.add(
            lambda: client_api.client.servers.network.unassign_allocation(
                server_ident, new_alloc_id,
            )
        )
        cleanup.add(
            lambda: client_api.client.servers.network.set_primary_allocation(
                server_ident, primary_id,
            )
        )

        # Switch primary allocation and verify.
        switched = client_api.client.servers.network.set_primary_allocation(
            server_ident, new_alloc_id,
        )
        assert switched['attributes']['id'] == new_alloc_id
        assert switched['attributes']['is_default'] is True

        # Switch back to original primary and unassign the extra allocation.
        restored = client_api.client.servers.network.set_primary_allocation(
            server_ident, primary_id,
        )
        assert restored['attributes']['id'] == primary_id
        assert restored['attributes']['is_default'] is True

        client_api.client.servers.network.unassign_allocation(server_ident, new_alloc_id)
        final_allocs = client_api.client.servers.network.list_allocations(server_ident)['data']
        assert not any(a['attributes']['id'] == new_alloc_id for a in final_allocs)


@pytest.mark.requires_client_key
@pytest.mark.requires_app_key
def test_client_subusers_and_databases_sync(app_client, client_api, seed_server, cleanup):
    """Verify client subuser create/list/get/update/delete and databases.list_databases."""
    server_ident = seed_server['server_identifier']

    # Databases list works even with 0 databases.
    dbs = client_api.client.servers.databases.list_databases(server_ident)
    assert isinstance(dbs, dict)
    assert dbs.get('object') == 'list'

    # Create a dedicated non-admin panel user to attach as a subuser.
    sub_email = unique_email('sub')
    sub_user = app_client.user.create_user(
        username=unique_name('sub'),
        email=sub_email,
        first_name='Sub',
        last_name='User',
        password=strong_test_password(),
    )
    sub_user_id = sub_user['attributes']['id']
    cleanup.add(lambda: app_client.user.delete_user(user_id=sub_user_id))

    initial_perms = ['control.console', 'control.start']
    created = client_api.client.servers.users.create_user(
        server_id=server_ident,
        email=sub_email,
        permissions=initial_perms,
    )
    sub_attrs = assert_object_attributes(
        created,
        expected_object='server_subuser',
        expected_attrs={'email': sub_email},
        required_keys=('uuid', 'username', 'email', 'permissions'),
    )
    sub_uuid = sub_attrs['uuid']
    for perm in initial_perms:
        assert perm in sub_attrs['permissions']
    cleanup.add(lambda: client_api.client.servers.users.delete_user(server_ident, sub_uuid))

    listed = client_api.client.servers.users.list_users(server_ident)
    assert listed.get('object') == 'list'
    assert any(u['attributes']['uuid'] == sub_uuid for u in listed.get('data', []))

    fetched = client_api.client.servers.users.get_user(server_ident, sub_uuid)
    assert fetched['attributes']['email'] == sub_email

    updated_perms = ['control.console', 'control.start', 'control.stop']
    updated = client_api.client.servers.users.update_user(
        server_id=server_ident,
        user_id=sub_uuid,
        permissions=updated_perms,
    )
    for perm in updated_perms:
        assert perm in updated['attributes']['permissions']

    # Note: deleting a subuser may attempt to revoke Wings JWTs; Panel handles or
    # reports daemon connection errors depending on version/Wings availability.
    try:
        client_api.client.servers.users.delete_user(server_ident, sub_uuid)
    except Exception:  # noqa: BLE001
        pass


@pytest.mark.requires_client_key
def test_client_servers_async(make_async_client_api, client_api, seed_server, cleanup):
    """Verify Client Server endpoints via AsyncPterodactylClient."""
    server_ident = seed_server['server_identifier']
    sched_name = unique_name('asched')

    async def _run():
        async with make_async_client_api() as api:
            perms = await api.client.servers.list_permissions()
            assert perms.get('object') == 'system_permissions'

            listed = await api.client.servers.list_servers(params={'per_page': 50})
            items = await assert_async_paginated_response(listed, expected_item_object='server')
            assert any(s['attributes']['identifier'] == server_ident for s in items)

            srv = await api.client.servers.get_server(server_ident, detail=True)
            assert srv['attributes']['identifier'] == server_ident

            ws = await api.client.servers.get_websocket(server_ident)
            assert 'token' in ws.get('data', {})

            startup = await api.client.servers.startup.list_variables(server_ident)
            assert startup.get('object') == 'list'

            allocs = await api.client.servers.network.list_allocations(server_ident)
            assert allocs.get('object') == 'list'

            dbs = await api.client.servers.databases.list_databases(server_ident)
            assert dbs.get('object') == 'list'

            users = await api.client.servers.users.list_users(server_ident)
            assert users.get('object') == 'list'

            sched = await api.client.servers.schedules.create_schedule(
                server_id=server_ident,
                name=sched_name,
                minute='0',
                hour='12',
                day_of_week='*',
                day_of_month='*',
                month='*',
            )
            sched_id = sched['attributes']['id']
            cleanup.add(
                lambda: client_api.client.servers.schedules.delete_schedule(server_ident, sched_id)
            )
            details = await api.client.servers.schedules.get_schedule_details(
                server_ident, sched_id,
            )
            assert details['attributes']['name'] == sched_name
            await api.client.servers.schedules.delete_schedule(server_ident, sched_id)

    run_async(_run())


@pytest.mark.requires_client_key
@pytest.mark.requires_wings
def test_client_wings_endpoints_sync(client_api, seed_server, cleanup):
    """Verify Wings-backed Client endpoints (utilization, files, backups) when --with-wings is set."""
    server_ident = seed_server['server_identifier']

    util = client_api.client.servers.get_server_utilization(server_ident, detail=True)
    assert_object_attributes(
        util,
        expected_object='stats',
        required_keys=('current_state', 'resources'),
    )

    files = client_api.client.servers.files.list_files(server_ident)
    assert files.get('object') == 'list'

    test_filename = f'{unique_name("itest")}.txt'
    test_content = f'pydactyl integration test content {test_filename}'
    cleanup.add(
        lambda: client_api.client.servers.files.delete_files(server_ident, [test_filename])
    )
    client_api.client.servers.files.write_file(server_ident, f'/{test_filename}', test_content)
    read_back = client_api.client.servers.files.get_file_contents(
        server_ident, f'/{test_filename}', json=False,
    )
    assert test_content in read_back.text

    backups = client_api.client.servers.backups.list_backups(server_ident)
    assert backups.get('object') == 'list'
