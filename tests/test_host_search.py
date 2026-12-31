from pykeepass import create_database

from pywebpass import create_app


MASTER = 'master-secret-value'


def _app(tmp_path):
    path = tmp_path / 'passwords.kdbx'
    db = create_database(str(path), password=MASTER)
    group = db.root_group
    entries = {
        'exact': db.add_entry(
            group, 'Exact', 'ada', 'pw-exact',
            url='https://accounts.example.com/login', notes='n-exact',
        ),
        'parent': db.add_entry(
            group, 'Parent', 'bob', 'pw-parent',
            url='https://example.com/', notes='n-parent',
        ),
        'noscheme': db.add_entry(
            group, 'NoScheme', 'cara', 'pw-noscheme',
            url='example.com/signin', notes='n-noscheme',
        ),
        'portpath': db.add_entry(
            group, 'PortPath', 'dan', 'pw-port',
            url='example.com:8443/app', notes='n-port',
        ),
        'other': db.add_entry(
            group, 'Other', 'erin', 'pw-other',
            url='https://other.test/', notes='n-other',
        ),
        'evil': db.add_entry(
            group, 'Evil', 'finn', 'pw-evil',
            url='https://example.com.evil.com/', notes='n-evil',
        ),
        'blank': db.add_entry(
            group, 'Blank', 'gina', 'pw-blank',
            url='', notes='n-blank',
        ),
        'uk': db.add_entry(
            group, 'UK', 'hank', 'pw-uk',
            url='https://shop.example.co.uk/', notes='n-uk',
        ),
    }
    db.save()
    app = create_app(
        test_config={
            'DATABASE': str(path),
            'LOG_TO_SYSTEMD': False,
            'TESTING': True,
            'REQUIRE_HTTPS': False,
        },
        require_database=True,
    )
    uuids = {name: str(entry.uuid) for name, entry in entries.items()}
    return app, uuids


def _search(client, payload):
    return client.post('/api/secret/search', json=payload, auth=('user', MASTER))


def test_host_search_matches_site_and_omits_passwords(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    res = _search(client, {'host': 'accounts.example.com'})
    assert res.status_code == 200
    body = res.get_json()
    assert body['host_match'] is True
    assert body['host'] == 'accounts.example.com'
    found = {item['uuid'] for item in body['data']}
    assert found == {uuids['exact'], uuids['parent'], uuids['noscheme'], uuids['portpath']}
    raw = res.get_data(as_text=True)
    for secret in (
        'pw-exact', 'pw-parent', 'pw-noscheme', 'pw-port', 'pw-other',
        'n-exact', MASTER,
    ):
        assert secret not in raw
    for item in body['data']:
        assert 'password' not in item
        assert 'notes' not in item
        assert 'url' in item
        assert set(item) <= {'uuid', 'title', 'username', 'url'}


def test_host_search_accepts_full_url_and_url_alias(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    by_url = _search(client, {'host': 'https://accounts.example.com/home?x=1'})
    assert by_url.status_code == 200
    assert by_url.get_json()['host'] == 'accounts.example.com'
    alias = _search(client, {'url': 'https://example.com/login'})
    assert alias.status_code == 200
    assert alias.get_json()['host_match'] is True
    found = {item['uuid'] for item in alias.get_json()['data']}
    assert uuids['parent'] in found
    assert uuids['other'] not in found


def test_host_search_does_not_match_unrelated_or_suffix_tricks(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    res = _search(client, {'host': 'example.com'})
    found = {item['uuid'] for item in res.get_json()['data']}
    assert uuids['evil'] not in found
    assert uuids['other'] not in found
    assert uuids['blank'] not in found
    assert uuids['uk'] not in found

    uk = _search(client, {'host': 'shop.example.co.uk'})
    uk_found = {item['uuid'] for item in uk.get_json()['data']}
    assert uk_found == {uuids['uk']}


def test_host_and_search_term_are_combined(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    res = _search(client, {'host': 'example.com', 'search': 'parent'})
    assert [item['uuid'] for item in res.get_json()['data']] == [uuids['parent']]
    none = _search(client, {'host': 'example.com', 'search': 'other'})
    assert none.get_json()['data'] == []


def test_host_search_keeps_host_out_of_the_url_and_logs(tmp_path):
    app, _uuids = _app(tmp_path)
    client = app.test_client()
    logger = app.logger
    messages = []

    class _ListHandler(__import__('logging').Handler):
        def emit(self, record):
            messages.append(record.getMessage())

    handler = _ListHandler()
    logger.addHandler(handler)
    try:
        res = _search(client, {'host': 'secret-site.example'})
    finally:
        logger.removeHandler(handler)
    assert res.status_code == 200
    assert 'secret-site.example' not in ''.join(messages)
    assert res.get_json()['host'] == 'secret-site.example'


def test_invalid_host_is_rejected(tmp_path):
    app, _uuids = _app(tmp_path)
    client = app.test_client()
    res = _search(client, {'host': 'not a host'})
    assert res.status_code == 400
    assert res.get_json()['msg'] == 'invalid host'


def test_search_without_host_is_unchanged(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    res = _search(client, {'search': 'exact'})
    assert res.status_code == 200
    body = res.get_json()
    assert 'host_match' not in body
    assert [item['uuid'] for item in body['data']] == [uuids['exact']]
    assert 'url' not in body['data'][0]
    assert 'password' not in body['data'][0]

    empty = _search(client, {'search': ''})
    assert len(empty.get_json()['data']) == 8
    assert 'host_match' not in empty.get_json()


def test_host_search_fetch_all_still_requires_auth_and_returns_password(tmp_path):
    app, uuids = _app(tmp_path)
    client = app.test_client()
    denied = client.post('/api/secret/search', json={'host': 'example.com'})
    assert denied.status_code == 401
    res = _search(client, {'host': 'accounts.example.com', 'fetch_all': True})
    assert res.status_code == 200
    passwords = {item['password'] for item in res.get_json()['data']}
    assert 'pw-exact' in passwords
    assert 'pw-other' not in passwords
    assert uuids['exact'] in {item['uuid'] for item in res.get_json()['data']}
    assert 'no-store' in res.headers['Cache-Control'].lower()
