# webpass Chromium extension

Manifest V3 extension that fills logins from a self-hosted pywebpass server. No native helper, no client certificate, and no build step.

## Install

1. Deploy the matching pywebpass server change first. Host lookup uses `POST /api/secret/search` with a JSON `host` field. An older server ignores that field.
2. Open `chrome://extensions` (Chromium: `chromium://extensions`).
3. Turn on **Developer mode**.
4. Click **Load unpacked** and choose this `browser-extension` folder.
5. Open the extension **Options**. Leave the default base URL `https://ext1.tuxhunter.net/password`, or set your own. Click **Save and grant access** so Chromium can talk to that origin only.
6. Open the toolbar popup, enter the KeePass master password, and unlock.

The production UI is served at `https://ext1.tuxhunter.net/password`. nginx proxies `/password` to the app, and `APP_PATH=/password`, so the REST API base is `https://ext1.tuxhunter.net/password/api`. The options field is the app base URL, not the `/api` URL.

## Use

- Unlock with the master password. The password stays in `chrome.storage.session` (memory for this browser session). It is not written to `chrome.storage.local`, `chrome.storage.sync`, or disk.
- **Lock** drops it immediately. It also drops after the idle timeout (default 15 minutes, configurable) and when the browser exits.
- On a normal `https://` page the popup lists entries whose stored URL matches the tab host: title and username. **Fill** fetches the password for that one entry and fills the top frame only.
- **Copy username** / **Copy password** are the fallback when the form cannot be filled.
- Keyboard shortcut: `Ctrl+Shift+L` (`Command+Shift+L` on macOS). If the vault is unlocked and exactly one entry matches, it fills. If several match, or the page is HTTP, it opens the popup instead of guessing.

Fill happens only after you click **Fill** or use the shortcut. The extension does not fill on page load.

## Security model

- Every API request sends the master password as the HTTP Basic password. The username is ignored. Use HTTPS.
- Search sends the tab host in the JSON body, not in the URL, matching the server's existing search rule.
- The list call does not request `fetch_all`. Passwords are not downloaded until you fill or copy one entry.
- The extension checks the response for `host_match: true`. If that flag is missing, it treats the server as too old, shows an error, and does **not** display or fetch the full vault.
- Fill is limited to the top frame of the tab whose host was matched. After the secret is fetched, the entry URL is checked against that host again.
- `http://` pages show a warning. Fill requires an extra confirmation.
- Host permission is requested only for the configured server origin. Page access uses `activeTab` after you open the popup or press the shortcut, not `<all_urls>`.
- The server still opens the KeePass file per request and sends `Cache-Control: no-store`.

## Limitations

- Matching uses the KeePass URL field only. Entries with an empty URL do not appear for a site.
- Host matching treats `accounts.example.com` and `example.com` as the same site. It does not use the full Public Suffix List; a short list of common multi-part suffixes is built in.
- Fill looks for a visible password field and a username/email field before it. Unusual forms, shadow DOM, and cross-origin iframes are not filled. Use the copy buttons.
- The shortcut fills only when there is exactly one match.
- Master passwords with characters outside Latin-1 cannot be sent (`btoa`), same limit as the web UI.
- Chromium must be able to reach the server. CORS is not required for extension requests once host permission is granted.
- This folder is loaded unpacked. It is not a Chrome Web Store package.
