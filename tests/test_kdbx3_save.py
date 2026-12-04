import shutil
from pathlib import Path

from lxml import etree
from pykeepass import PyKeePass, create_database

from pywebpass import create_app
from pywebpass.keepass import save_database

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'kdbx3.kdbx'
KDBX3_PASSWORD = 'test-master'


def _header_hashes(db):
    return db.tree.getroot().xpath('//Meta/HeaderHash')


def test_kdbx3_api_save_drops_header_hash(tmp_path):
    db_path = tmp_path / 'passwords.kdbx'
    shutil.copy(FIXTURE, db_path)
    before = PyKeePass(str(db_path), password=KDBX3_PASSWORD)
    assert before.version == (3, 1)
    assert _header_hashes(before)

    app = create_app(
        test_config={
            'DATABASE': str(db_path),
            'LOG_TO_SYSTEMD': False,
            'REQUIRE_HTTPS': False,
        },
        require_database=True,
    )
    response = app.test_client().post(
        '/api/secret',
        json={
            'title': 'HeaderHash probe',
            'username': 'ada',
            'password': 'entry-secret',
            'url': '',
            'notes': '',
            'group': '',
        },
        auth=('user', KDBX3_PASSWORD),
    )
    assert response.status_code == 201, response.get_data(as_text=True)

    after = PyKeePass(str(db_path), password=KDBX3_PASSWORD)
    assert after.version[0] == 3
    assert _header_hashes(after) == []
    assert after.find_entries_by_title('HeaderHash probe', first=True) is not None


def test_kdbx4_save_leaves_header_hash(tmp_path):
    db_path = tmp_path / 'v4.kdbx'
    db = create_database(str(db_path), password='pw')
    assert db.version[0] == 4
    meta = db.tree.getroot().find('Meta')
    element = etree.SubElement(meta, 'HeaderHash')
    element.text = 'leave-this-on-kdbx4'
    save_database(db)

    reopened = PyKeePass(str(db_path), password='pw')
    assert reopened.version[0] == 4
    hashes = _header_hashes(reopened)
    assert [item.text for item in hashes] == ['leave-this-on-kdbx4']
