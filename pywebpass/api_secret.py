"""Secret REST endpoints under ``/api/secret``.

All routes require HTTP Basic authentication. The password is the KeePass
master password; the username is ignored.
"""

import logging

from flask import Blueprint, g, current_app, request, make_response, send_file
from traceback import format_exc
from pykeepass import PyKeePass
from pykeepass.exceptions import CredentialsError
from uuid import UUID
from werkzeug.exceptions import BadRequest
from .keepass import find_group, save_database
from .request_guard import install_secret_guards
from .urlmatch import entry_matches_host, normalize_host
from io import BytesIO

api_secret = Blueprint('api_secret', __name__)
api_prefix = '/secret'
install_secret_guards(api_secret)


@api_secret.before_request
def before_request_func():
    if request.authorization is None:
        return make_response({'msg': 'login with http basic auth'}, 401)
    pw = request.authorization.password
    try:
        g.db = PyKeePass(current_app.config['DATABASE'], password=pw)
    except CredentialsError as e:
        return make_response({'msg': 'login invalid'}, 401)
    except Exception as e:
        current_app.logger.error(f"Unexpected error:\n{format_exc()}")
        return make_response({'msg': 'unexpected server error'}, 500)


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ('y', 'yes', 'true', '1')


def _matching_secrets(entries, term, host=None):
    found = []
    for secret in entries:
        if host and not entry_matches_host(secret.url, host):
            continue
        if not term:
            found.append(secret)
            continue
        if type(secret.title) is str and term in secret.title.lower():
            found.append(secret)
            continue
        if type(secret.username) is str and term in secret.username.lower():
            found.append(secret)
            continue
        if type(secret.notes) is str and term in secret.notes.lower():
            found.append(secret)
            continue
        for attachment in secret.attachments:
            if term in attachment.filename.lower():
                found.append(secret)
                break
    return found


def _secret_summary(secret, fetch_all, include_url=False):
    if not fetch_all:
        summary = {'uuid': secret.uuid, 'title': secret.title, 'username': secret.username}
        if include_url:
            summary['url'] = secret.url
        return summary
    attachments = [{'id': a.id, 'file_name': a.filename} for a in secret.attachments]
    data = {
        'name': secret.title,
        'path': f"/{'/'.join(secret.path)}",
        'uuid': secret.uuid,
        'notes': secret.notes,
        'attachments': attachments,
        'username': secret.username,
        'password': secret.password,
        'url': secret.url,
    }
    for key, val in secret.custom_properties.items():
        var = key
        if var in data:
            var = 'custom_' + var
        data[var] = val
    return data


def _host_filter_from_body(body):
    """Return ``(host, error_response)``. ``host`` is ``None`` when unused."""
    raw = None
    if 'host' in body and body.get('host') not in (None, ''):
        raw = body.get('host')
    elif 'url' in body and body.get('url') not in (None, ''):
        raw = body.get('url')
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        raw = str(raw)
    host = normalize_host(raw)
    if not host:
        return None, make_response({'msg': 'invalid host'}, 400)
    return host, None


def _secret_list_response(entries, term, fetch_all, deprecated_get=False, host=None):
    matched = _matching_secrets(entries, term, host=host)
    payload = [
        _secret_summary(secret, fetch_all, include_url=bool(host) and not fetch_all)
        for secret in matched
    ]
    body = {'msg': 'ok', 'data': payload}
    if host:
        # Clients use this to tell a host-aware server from an older one that
        # ignored the field and returned every summary.
        body['host'] = host
        body['host_match'] = True
    response = make_response(body, 200)
    if deprecated_get:
        # The term itself is not logged. The URL still contains it for callers
        # that have not moved to POST.
        current_app.logger.warning(
            'GET /api/secret?search= is deprecated; use POST /api/secret/search'
        )
        response.headers['Warning'] = '299 - "GET search is deprecated; use POST /api/secret/search"'
    return response


@api_secret.route(api_prefix, methods=['GET'])
def root_secrets():
    """``GET /api/secret`` — list secrets.

    Query params:
        fetch_all: If truthy (``true``/``yes``/``1``), return full entry details
            including password, notes, url, and attachments.
        search: Deprecated. Case-insensitive substring filter on title,
            username, notes, or attachment file names. Prefer
            ``POST /api/secret/search`` so the term is not written to the URL
            or the proxy access log.

    Response:
        ``200`` with ``{"msg": "ok", "data": [...]}``. Without ``fetch_all``,
        each item is ``uuid``, ``title``, ``username``. A deprecated search
        adds a ``Warning`` header.
    """
    fetch_all = 'fetch_all' in request.args and _as_bool(request.args.get('fetch_all'))
    if 'search' in request.args:
        term = request.args.get('search').strip().lower()
        return _secret_list_response(g.db.entries, term, fetch_all, deprecated_get=True)
    return _secret_list_response(g.db.entries, '', fetch_all)


@api_secret.route(api_prefix + '/search', methods=['POST'])
def search_secrets():
    """``POST /api/secret/search`` — search secrets.

    The term is a JSON field, not a query parameter, so it stays out of
    proxy access logs.

    Request body (``application/json``):
        search: Case-insensitive substring matched against title, username,
            notes, and attachment file names. Empty returns every entry,
            unless ``host`` is set.
        host: Optional hostname or URL. When set, only entries whose stored
            URL matches that site are returned. Matching ignores scheme,
            port, and path, accepts URL fields with no scheme, and treats
            ``accounts.example.com`` and ``example.com`` as the same site.
            ``url`` is accepted as an alias for ``host``. The value stays
            in the JSON body so it is not written to the URL or the proxy
            access log.
        fetch_all: If truthy, include password, notes, url, and attachments.

    Response:
        ``200`` with ``{"msg": "ok", "data": [...]}``. Without ``fetch_all``,
        each item is ``uuid``, ``title``, ``username``. A host search also
        returns ``host`` (the normalized hostname), ``host_match: true``,
        and each summary includes ``url``. ``400`` if ``host`` is present
        but is not a hostname or URL.
    """
    if request.get_json(silent=True) is None and not request.is_json:
        return make_response({'msg': 'currently only "application/json" supported'}, 400)
    body = request.get_json(silent=True)
    if type(body) is not dict:
        return make_response({'msg': 'invalid JSON structure'}, 400)
    host, error = _host_filter_from_body(body)
    if error is not None:
        return error
    term = str(body.get('search') or '').strip().lower()
    return _secret_list_response(
        g.db.entries, term, _as_bool(body.get('fetch_all')), host=host
    )


@api_secret.route(api_prefix, methods=['POST'])
def post_secret():
    """``POST /api/secret`` — create a secret.

    Request body (``application/json``):
        title, username, password, url, notes, group (path/name hint),
        and optional ``extra`` object for custom properties.

    Response:
        ``201`` with ``{"msg": "ok", "secret": "<uuid>"}``.
        ``400`` on invalid JSON, wrong content type, or duplicate title in group.
    """
    json_data = {}
    if str(request.content_type).find('json') != -1:
        try:
            json_data = request.get_json()
            if type(json_data) is not dict:
                current_app.logger.error("Invalid JSON structure.")
                return make_response({'msg': 'invalid JSON structure'}, 400)
        except BadRequest as e:
            current_app.logger.error("Cannot parse json payload.")
            return make_response({'msg': 'cannot parse JSON payload'}, 400)

    else:
        logging.error(f"Msg not application/json, received '{request.content_type}'")
        return make_response({'msg': 'currently only "application/json" supported'}, 400)

    group = find_group(g.db, json_data.get('group', ''))
    title = json_data.get('title', '')
    username = json_data.get('username', '')
    password = json_data.get('password', '')
    url = json_data.get('url', '')
    notes = json_data.get('notes', '')
    if len(g.db.find_entries_by_title(title, group=group)) > 0:
        logging.error(f'Group already contains entry with title "{title}"')
        return make_response({'msg': f'Group already contains entry with title "{title}"'}, 400)
    try:
        entry = g.db.add_entry(group, title, username, password, url=url, notes=notes)
    except:
        return make_response({'msg': "Couldn't create new secret due to an unknown error."}, 500)

    if 'extra' in json_data:
        props = json_data['extra']
        if type(props) is dict:
            for key in props.keys():
                key = key.strip()
                if key.lower() in ['title', 'url', 'notes', 'password', 'username', 'group']:
                    continue
                val = props[key]
                entry.set_custom_property(key, str(val))

    try:
        save_database(g.db)
        return make_response({'msg': 'ok', 'secret': f'{str(entry.uuid)}'}, 201)
    except:
        return make_response({'msg': "Couldn't save changes to database due to unknown error."}, 500)


@api_secret.route(api_prefix + '/<string:uuid>', methods=['GET'])
def secret_details(uuid: str):
    """``GET /api/secret/<uuid>`` — full details for one secret.

    Response:
        ``200`` with ``{"msg": "ok", "data": {...}}`` including password and attachments.
        ``400`` for a malformed UUID; ``404`` if not found.
    """
    try:
        uuid_obj = UUID(uuid)
    except ValueError as e:
        return make_response({'msg': 'incorrectly formatted uuid value'}, 400)
    secret = g.db.find_entries_by_uuid(uuid_obj, first=True)
    if secret is None:
        return make_response({'msg': 'secret not found'}, 404)
    attachments = []
    for a in secret.attachments:
        attachments.append({'id': a.id, 'file_name': a.filename})
    data = {'name': secret.title, 'path': f"/{'/'.join(secret.path)}", 'uuid': secret.uuid, 'notes': secret.notes,
            'attachments': attachments, 'username': secret.username, 'password': secret.password, 'url': secret.url}
    for key in secret.custom_properties.keys():
        var = key
        val = secret.custom_properties[var]
        if var in data:
            var = 'custom_'+var
        data[var] = val
    return make_response({'msg': 'ok', 'data': data}, 200)


@api_secret.route(api_prefix + '/<string:uuid>', methods=['PUT'])
def secret_update(uuid: str):
    """``PUT /api/secret/<uuid>`` — update fields on an existing secret.

    Request body (``application/json``): any of ``title``, ``username``,
    ``password``, ``url``, ``notes``, and optional ``extra`` custom properties.

    Response:
        ``200`` with ``{"msg": "ok", "secret": "<uuid>"}``.
        ``400`` / ``404`` on validation or missing entry.
    """
    try:
        uuid_obj = UUID(uuid)
    except ValueError as e:
        return make_response({'msg': 'incorrectly formatted uuid value'}, 400)
    secret = g.db.find_entries_by_uuid(uuid_obj, first=True)
    if secret is None:
        return make_response({'msg': 'secret not found'}, 404)

    json_data = {}
    if str(request.content_type).find('json') != -1:
        try:
            json_data = request.get_json()
            if type(json_data) is not dict:
                return make_response({'msg': 'invalid JSON structure'}, 400)
        except BadRequest as e:
            return make_response({'msg': 'cannot parse JSON payload'}, 400)
    else:
        return make_response({'msg': 'currently only "application/json" supported'}, 400)

    if 'title' in json_data:
        title = json_data['title'].strip()
        if title != secret.title:
            group = secret.group
            if len(g.db.find_entries_by_title(title, group=group)) > 0:
                return make_response({'msg': f'Group already contains entry with title "{title}"'}, 400)
            secret.title = title
    for prop in ('username', 'password', 'url', 'notes'):
        if prop in json_data:
            new_val = json_data[prop].strip()
            if new_val != secret.__getattribute__(prop):
                secret.__setattr__(prop, new_val)

    if 'extra' in json_data:
        props = json_data['extra']
        if type(props) is not dict:
            return make_response({'msg': 'extra must be a JSON object'}, 400)
        for raw_key, val in props.items():
            key = str(raw_key).strip()
            if not key:
                continue
            if key.lower() in ['title', 'url', 'notes', 'password', 'username', 'group']:
                continue
            secret.set_custom_property(key, str(val))

    try:
        save_database(g.db)
        return make_response({'msg': 'ok', 'secret': f'{str(secret.uuid)}'}, 200)
    except Exception:
        return make_response({'msg': "Couldn't save changes to database due to unknown error."}, 500)


@api_secret.route(api_prefix + '/<string:uuid>/attachment/<int:attachment_id>', methods=['GET'])
def secret_attachments(uuid: str, attachment_id: int):
    """``GET /api/secret/<uuid>/attachment/<attachment_id>`` — download an attachment.

    Response:
        File download on success; ``404`` if secret or attachment is missing.
    """
    try:
        uuid_obj = UUID(uuid)
    except ValueError as e:
        return make_response({'msg': 'incorrectly formatted uuid value'}, 400)
    secret = g.db.find_entries_by_uuid(uuid_obj, first=True)
    if secret is None:
        return make_response({'msg': 'secret not found'}, 404)

    for a in secret.attachments:
        if a.id == attachment_id:
            return send_file(path_or_file=BytesIO(a.binary), download_name=a.filename, as_attachment=True)
    return make_response({'msg': 'attachment not found'}, 404)


@api_secret.route(api_prefix + '/<string:uuid>/attachment/<int:attachment_id>', methods=['DELETE'])
def delete_secret_attachment(uuid: str, attachment_id: int):
    """``DELETE /api/secret/<uuid>/attachment/<attachment_id>`` — delete an attachment.

    Response:
        ``200`` with ``{"msg": "ok. attachment deleted."}``.
        ``400`` for a malformed UUID; ``404`` if secret or attachment is missing.
    """
    try:
        uuid_obj = UUID(uuid)
    except ValueError as e:
        return make_response({'msg': 'incorrectly formatted uuid value'}, 400)
    secret = g.db.find_entries_by_uuid(uuid_obj, first=True)
    if secret is None:
        return make_response({'msg': 'secret not found'}, 404)

    attachment = None
    for a in secret.attachments:
        if a.id == attachment_id:
            attachment = a
            break
    if attachment is None:
        return make_response({'msg': 'attachment not found'}, 404)

    try:
        g.db.delete_binary(attachment_id)
        save_database(g.db)
        return make_response({'msg': 'ok. attachment deleted.'}, 200)
    except Exception:
        return make_response({'msg': "Couldn't save changes to database due to unknown error."}, 500)


@api_secret.route(api_prefix + '/<string:uuid>/attachment', methods=['POST'])
def post_secret_attachment(uuid: str):
    """``POST /api/secret/<uuid>/attachment`` — upload an attachment.

    Multipart form field:
        attachment: The file to attach.

    Response:
        ``201`` on success; ``400`` if no file; ``404`` if secret missing.
    """
    try:
        uuid_obj = UUID(uuid)
    except ValueError as e:
        return make_response({'msg': 'incorrectly formatted uuid value'}, 400)
    secret = g.db.find_entries_by_uuid(uuid_obj, first=True)
    if secret is None:
        return make_response({'msg': 'secret not found'}, 404)

    if len(request.files) == 0:
        return make_response({'msg': 'no file data to upload'}, 400)
    if 'attachment' not in request.files:
        return make_response({'msg': 'no file data to upload'}, 400)

    # add the attachment to the DB as binary data, and then point a new attachment to it
    file = request.files['attachment']
    file_name = file.filename
    binary_data = file.stream.read()
    binary_id = g.db.add_binary(binary_data)
    secret.add_attachment(binary_id, file_name)
    save_database(g.db)
    return make_response({'msg': 'ok. attachment uploaded.'}, 201)
