"""Integration tests for the Pterodactyl Application Users API (sync & async)."""

import pytest
import requests

from tests.integration.helpers import (
    assert_async_paginated_response,
    assert_includes_present,
    assert_object_attributes,
    assert_paginated_response,
    run_async,
    strong_test_password,
    unique_email,
    unique_name,
)


USER_REQUIRED_KEYS = (
    'id', 'external_id', 'uuid', 'username', 'email',
    'first_name', 'last_name', 'language', 'root_admin',
    '2fa', 'created_at', 'updated_at',
)


@pytest.mark.requires_app_key
def test_users_crud_sync(app_client, cleanup):
    """Create, read (by id & external_id), filter/list, edit, and delete a User (sync)."""
    username = unique_name('usr')
    email = unique_email('usr')
    external_id = unique_name('ext')

    created = app_client.user.create_user(
        username=username,
        email=email,
        first_name='Integration',
        last_name='Tester',
        external_id=external_id,
        password=strong_test_password(),
        root_admin=False,
        language='en',
    )
    attrs = assert_object_attributes(
        created,
        expected_object='user',
        expected_attrs={
            'username': username,
            'email': email,
            'first_name': 'Integration',
            'last_name': 'Tester',
            'external_id': external_id,
            'root_admin': False,
            'language': 'en',
        },
        required_keys=USER_REQUIRED_KEYS,
    )
    user_id = attrs['id']
    user_uuid = attrs['uuid']
    cleanup.add(lambda: app_client.user.delete_user(user_id=user_id))

    # Lookup by user_id with detail=True and includes.
    by_id = app_client.user.get_user_info(user_id=user_id, detail=True, includes=('servers',))
    assert_object_attributes(
        by_id,
        expected_object='user',
        expected_attrs={'id': user_id, 'username': username, 'email': email},
    )
    assert_includes_present(by_id, ('servers',))

    # Lookup by user_id with detail=False returns raw attributes dict.
    by_id_flat = app_client.user.get_user_info(user_id=user_id, detail=False)
    assert by_id_flat['id'] == user_id
    assert by_id_flat['username'] == username

    # Lookup by external_id.
    by_ext = app_client.user.get_user_info(external_id=external_id, detail=True)
    assert by_ext['attributes']['id'] == user_id

    # Filter list_users by email, username, external_id, and uuid.
    for filter_kwargs in (
        {'email': email},
        {'username': username},
        {'external_id': external_id},
        {'uuid': user_uuid},
    ):
        page = app_client.user.list_users(**filter_kwargs)
        items = assert_paginated_response(page, expected_item_object='user')
        assert len(items) == 1
        assert items[0]['attributes']['id'] == user_id

    # Edit user and verify changes.
    edited = app_client.user.edit_user(
        user_id=user_id,
        username=username,
        email=email,
        first_name='UpdatedFirst',
        last_name='UpdatedLast',
        external_id=external_id,
        root_admin=False,
        language='en',
    )
    assert_object_attributes(
        edited,
        expected_object='user',
        expected_attrs={
            'id': user_id,
            'first_name': 'UpdatedFirst',
            'last_name': 'UpdatedLast',
        },
    )

    # Delete user via external_id and verify 404.
    app_client.user.delete_user(external_id=external_id)
    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.user.get_user_info(user_id=user_id)
    assert exc_info.value.response.status_code == 404


@pytest.mark.requires_app_key
def test_users_crud_async(make_async_app_client, app_client, cleanup):
    """Create, read, list, edit, and delete a User using AsyncPterodactylClient."""
    username = unique_name('ausr')
    email = unique_email('ausr')
    external_id = unique_name('aext')
    created_id = None

    async def _run():
        nonlocal created_id
        async with make_async_app_client() as api:
            created = await api.user.create_user(
                username=username,
                email=email,
                first_name='Async',
                last_name='User',
                external_id=external_id,
                password=strong_test_password(),
            )
            attrs = assert_object_attributes(
                created,
                expected_object='user',
                expected_attrs={'username': username, 'email': email, 'external_id': external_id},
                required_keys=USER_REQUIRED_KEYS,
            )
            created_id = attrs['id']
            cleanup.add(lambda: app_client.user.delete_user(user_id=created_id))

            fetched = await api.user.get_user_info(external_id=external_id)
            assert fetched['attributes']['id'] == created_id

            listed = await api.user.list_users(username=username)
            items = await assert_async_paginated_response(listed, expected_item_object='user')
            assert len(items) == 1
            assert items[0]['attributes']['id'] == created_id

            edited = await api.user.edit_user(
                user_id=created_id,
                username=username,
                email=email,
                first_name='AsyncEdited',
                last_name='User',
                external_id=external_id,
            )
            assert edited['attributes']['first_name'] == 'AsyncEdited'

            await api.user.delete_user(user_id=created_id)

    run_async(_run())

    with pytest.raises(requests.HTTPError) as exc_info:
        app_client.user.get_user_info(user_id=created_id)
    assert exc_info.value.response.status_code == 404
