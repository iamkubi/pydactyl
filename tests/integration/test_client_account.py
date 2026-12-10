"""Integration tests for the Pterodactyl Client Account API (sync & async)."""

import pytest
import requests

from pydactyl import PterodactylClient
from tests.integration.helpers import (
    assert_object_attributes,
    run_async,
    strong_test_password,
    unique_email,
    unique_name,
)


ACCOUNT_REQUIRED_KEYS = (
    'id', 'admin', 'username', 'email', 'first_name', 'last_name', 'language',
)


@pytest.mark.requires_client_key
def test_client_account_and_api_keys_sync(panel_env, client_api, cleanup):
    """Verify get_account, API key create/list/authenticate/delete, and 2FA setup code (sync)."""
    account = client_api.client.account.get_account()
    attrs = assert_object_attributes(
        account,
        expected_object='user',
        required_keys=ACCOUNT_REQUIRED_KEYS,
    )
    if panel_env.admin_email:
        assert attrs['email'] == panel_env.admin_email
    if panel_env.admin_username:
        assert attrs['username'] == panel_env.admin_username

    # Create a new Client API key and verify its attributes & usability.
    key_desc = unique_name('itest_key')
    created = client_api.client.account.api_key_create(
        description=key_desc,
        allowed_ips=[],
    )
    key_attrs = assert_object_attributes(
        created,
        expected_object='api_key',
        expected_attrs={'description': key_desc},
        required_keys=('identifier', 'description', 'allowed_ips', 'created_at'),
    )
    identifier = key_attrs['identifier']
    cleanup.add(lambda: client_api.client.account.api_key_delete(identifier))

    secret_token = created.get('meta', {}).get('secret_token')
    assert isinstance(secret_token, str) and len(secret_token) >= 16

    # Verify the newly created key actually authenticates against the Panel.
    full_new_key = identifier + secret_token
    temp_client = PterodactylClient(url=panel_env.url, api_key=full_new_key, retries=1)
    temp_account = temp_client.client.account.get_account()
    assert temp_account['attributes']['id'] == attrs['id']

    # Verify the created key appears in api_key_list().
    listed = client_api.client.account.api_key_list()
    assert isinstance(listed, list)
    assert any(k['identifier'] == identifier and k['description'] == key_desc for k in listed)

    # Delete the key and confirm it is removed and rejected on auth.
    client_api.client.account.api_key_delete(identifier)
    listed_after = client_api.client.account.api_key_list()
    assert not any(k['identifier'] == identifier for k in listed_after)

    with pytest.raises(requests.HTTPError) as exc_info:
        temp_client.client.account.get_account()
    assert exc_info.value.response.status_code == 401

    # Verify 2FA setup code generation returns an otpauth URI / secret payload.
    twofa = client_api.client.account.get_2fa_setup_code()
    assert isinstance(twofa, dict)
    data = twofa.get('data', {})
    assert 'image_url_data' in data
    assert str(data['image_url_data']).startswith('otpauth://totp/')


@pytest.mark.requires_client_key
def test_client_account_email_and_password_sync(panel_env, client_api, cleanup):
    """Verify update_email and update_password when account password is known (Docker or opted-in)."""
    current_password = panel_env.admin_password
    if not current_password:
        pytest.skip('Provide --account-password (or run with --docker-panel) to test email/password updates.')

    orig_email = client_api.client.account.get_account()['attributes']['email']
    new_email = unique_email('acct')

    cleanup.add(lambda: client_api.client.account.update_email(orig_email, current_password))
    client_api.client.account.update_email(new_email, current_password)
    assert client_api.client.account.get_account()['attributes']['email'] == new_email

    # Restore original email explicitly.
    client_api.client.account.update_email(orig_email, current_password)
    assert client_api.client.account.get_account()['attributes']['email'] == orig_email

    # Rotate password and immediately restore so subsequent tests keep working.
    new_password = strong_test_password()
    password_changed = False

    def _restore_password():
        if password_changed:
            client_api.client.account.update_password(
                current=new_password,
                new=current_password,
                new_confirm=current_password,
            )

    cleanup.add(_restore_password)
    client_api.client.account.update_password(
        current=current_password,
        new=new_password,
        new_confirm=new_password,
    )
    password_changed = True

    client_api.client.account.update_password(
        current=new_password,
        new=current_password,
        new_confirm=current_password,
    )
    password_changed = False


@pytest.mark.requires_client_key
def test_client_account_async(make_async_client_api, client_api, cleanup):
    """Verify get_account, API key CRUD, and 2FA setup via AsyncPterodactylClient."""
    key_desc = unique_name('akey')

    async def _run():
        async with make_async_client_api() as api:
            account = await api.client.account.get_account()
            assert_object_attributes(
                account,
                expected_object='user',
                required_keys=ACCOUNT_REQUIRED_KEYS,
            )

            created = await api.client.account.api_key_create(key_desc, [])
            identifier = created['attributes']['identifier']
            cleanup.add(lambda: client_api.client.account.api_key_delete(identifier))

            keys = await api.client.account.api_key_list()
            assert any(k['identifier'] == identifier for k in keys)

            twofa = await api.client.account.get_2fa_setup_code()
            assert 'image_url_data' in twofa.get('data', {})

            await api.client.account.api_key_delete(identifier)
            keys_after = await api.client.account.api_key_list()
            assert not any(k['identifier'] == identifier for k in keys_after)

    run_async(_run())
