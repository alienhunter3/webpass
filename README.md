# pywebpass

Self-hosted KeePass password manager with a Flask REST API, web UI, `webpass-client` CLI, and an unpacked Chromium extension in `browser-extension/`.

## Install

```bash
pip install .
# or editable:
pip install -e .
```

That install does not include uWSGI. Production behind nginx needs uWSGI built into the virtualenv, a `wsgi.py` beside `webpass.ini`, and the nginx `HTTPS` / `REQUEST_SCHEME` params. `python3 -m venv --clear` deletes those files and the instance folder. See [docs/deployment.md](docs/deployment.md).

## Run locally

```bash
mkdir -p instance
# required: instance/passwords.kdbx
# instance/config.py must set REQUIRE_HTTPS = False for this HTTP server
flask --app pywebpass run
```

Startup exits if `passwords.kdbx` is missing or not readable. `REQUIRE_HTTPS` defaults to true, so local HTTP needs that one line in `config.py`. Production keeps the instance folder (`passwords.kdbx` and `config.py`) and must copy it when rebuilding the venv. uWSGI should set `need-app = true` so a failed app load stops the process. The nginx `location` must pass `REQUEST_SCHEME` and `HTTPS` from `uwsgi_params`.

pykeepass is pinned to 4.1.1.post1 (4.2.0 corrupts KDBX 3.1 files on save). Use a KDBX 4 database with Argon2 at about 64 MiB; the server derives the key on every request. See [docs/deployment.md](docs/deployment.md).

See [docs/getting-started.md](docs/getting-started.md) and [docs/deployment.md](docs/deployment.md).

The Chromium extension is loaded unpacked from `browser-extension/`. Host lookup needs the server search change deployed first. See [browser-extension/README.md](browser-extension/README.md).

## Documentation

Build and preview the MkDocs site (client + REST API reference via mkdocstrings):

```bash
pip install -r requirements-docs.txt
pip install -e .
mkdocs serve
```

Then open the URL printed by MkDocs (typically http://127.0.0.1:8000).
