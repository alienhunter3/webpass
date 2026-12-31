# Chromium extension

The unpacked extension lives in [`browser-extension/`](../browser-extension/README.md). It fills logins from the REST API. It does not install a native helper and does not use client certificates.

## Server requirement

Host lookup needs the updated `POST /api/secret/search` handler. The request body may include `host` (a hostname or URL). The response then includes `host_match: true` and summaries without passwords.

Deploy that server change to the production instance before expecting the extension to list matches. Production serves the UI at `https://ext1.tuxhunter.net/password`; the API is under `/password/api` because `APP_PATH=/password`.

If the extension talks to an older server, that server ignores `host` and returns every entry summary for an empty search. The extension requires `host_match` in the response. When the flag is missing it shows an error and does not list those entries, and it does not call `fetch_all`.

## Install and configure

See the [extension README](../browser-extension/README.md) for Load unpacked, the default base URL, session-only master password storage, fill rules, and limitations.
