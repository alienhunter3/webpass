import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / 'browser-extension'


def test_manifest_is_mv3_and_does_not_request_all_urls():
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    assert manifest['manifest_version'] == 3
    permissions = set(manifest.get('permissions') or [])
    optional = set(manifest.get('optional_permissions') or [])
    host_permissions = set(manifest.get('host_permissions') or [])
    optional_hosts = set(manifest.get('optional_host_permissions') or [])
    assert '<all_urls>' not in permissions
    assert '<all_urls>' not in optional
    assert '<all_urls>' not in host_permissions
    assert 'https://*/*' in optional_hosts
    assert 'storage' in permissions
    assert 'activeTab' in permissions
    assert 'scripting' in permissions
    background = manifest['background']['service_worker']
    assert (ROOT / background).is_file()
    assert (ROOT / manifest['action']['default_popup']).is_file()
    options = manifest.get('options_ui', {}).get('page') or manifest.get('options_page')
    assert (ROOT / options).is_file()
    for size in ('16', '32', '48', '128'):
        assert (ROOT / 'icons' / f'icon{size}.png').is_file()
    css = (ROOT / 'popup.css').read_text()
    # .confirm uses display:flex, which would otherwise override the hidden attribute
    # and show the HTTP confirmation on HTTPS pages.
    assert '[hidden]' in css
    assert 'display: none !important' in css


def test_extension_keeps_master_password_in_session_storage_only():
    texts = []
    for path in ROOT.rglob('*'):
        if path.suffix in {'.js', '.html'}:
            texts.append(path.read_text())
    blob = '\n'.join(texts)
    assert 'chrome.storage.session' in blob
    assert 'chrome.storage.sync' not in blob
    assert 'fetch_all' not in blob
    assert 'host_match' in blob
    api = (ROOT / 'api.js').read_text()
    save = api.split('async function saveSettings', 1)[1].split('async function readSession', 1)[0]
    assert 'chrome.storage.local.set' in save
    assert 'masterPassword' not in save
    assert 'SESSION_PASSWORD' not in save
    unlock = api.split('async function unlock', 1)[1].split('async function touchActivity', 1)[0]
    assert 'chrome.storage.session.set' in unlock
    assert 'SESSION_PASSWORD' in unlock
