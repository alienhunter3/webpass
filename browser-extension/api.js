/* Shared helpers for the popup, options page, and service worker.
 * The master password is stored only in chrome.storage.session.
 */
(function (root) {
  const DEFAULT_BASE_URL = "https://ext1.tuxhunter.net/password";
  const DEFAULT_AUTO_LOCK_MINUTES = 15;
  const SESSION_PASSWORD = "masterPassword";
  const SESSION_UNLOCKED_AT = "unlockedAt";
  const SESSION_ACTIVITY_AT = "lastActivityAt";
  const LOCAL_BASE_URL = "baseUrl";
  const LOCAL_AUTO_LOCK = "autoLockMinutes";

  function normalizeBaseUrl(value) {
    const text = String(value || "").trim();
    if (!text) {
      return DEFAULT_BASE_URL;
    }
    return text.replace(/\/+$/, "");
  }

  function apiRoot(baseUrl) {
    return normalizeBaseUrl(baseUrl) + "/api";
  }

  function originPattern(baseUrl) {
    const parsed = new URL(normalizeBaseUrl(baseUrl) + "/");
    return parsed.origin + "/*";
  }

  function basicAuthHeader(password) {
    try {
      return "Basic " + btoa("webpass:" + password);
    } catch (err) {
      return null;
    }
  }

  async function getSettings() {
    const stored = await chrome.storage.local.get({
      [LOCAL_BASE_URL]: DEFAULT_BASE_URL,
      [LOCAL_AUTO_LOCK]: DEFAULT_AUTO_LOCK_MINUTES,
    });
    let minutes = parseInt(stored[LOCAL_AUTO_LOCK], 10);
    if (!Number.isFinite(minutes) || minutes < 1) {
      minutes = DEFAULT_AUTO_LOCK_MINUTES;
    }
    if (minutes > 240) {
      minutes = 240;
    }
    return {
      baseUrl: normalizeBaseUrl(stored[LOCAL_BASE_URL]),
      autoLockMinutes: minutes,
    };
  }

  async function saveSettings(baseUrl, autoLockMinutes) {
    await chrome.storage.local.set({
      [LOCAL_BASE_URL]: normalizeBaseUrl(baseUrl),
      [LOCAL_AUTO_LOCK]: autoLockMinutes,
    });
  }

  async function readSession() {
    return chrome.storage.session.get({
      [SESSION_PASSWORD]: "",
      [SESSION_UNLOCKED_AT]: 0,
      [SESSION_ACTIVITY_AT]: 0,
    });
  }

  async function getMasterPassword() {
    const settings = await getSettings();
    const session = await readSession();
    const password = session[SESSION_PASSWORD] || "";
    if (!password) {
      return "";
    }
    const last = session[SESSION_ACTIVITY_AT] || session[SESSION_UNLOCKED_AT] || 0;
    const idleMs = settings.autoLockMinutes * 60 * 1000;
    if (!last || Date.now() - last > idleMs) {
      await lock();
      return "";
    }
    return password;
  }

  async function unlock(password) {
    const now = Date.now();
    await chrome.storage.session.set({
      [SESSION_PASSWORD]: password,
      [SESSION_UNLOCKED_AT]: now,
      [SESSION_ACTIVITY_AT]: now,
    });
  }

  async function touchActivity() {
    const password = (await readSession())[SESSION_PASSWORD];
    if (!password) {
      return;
    }
    await chrome.storage.session.set({
      [SESSION_ACTIVITY_AT]: Date.now(),
    });
  }

  async function lock() {
    await chrome.storage.session.remove([
      SESSION_PASSWORD,
      SESSION_UNLOCKED_AT,
      SESSION_ACTIVITY_AT,
    ]);
  }

  async function hasHostPermission(baseUrl) {
    return chrome.permissions.contains({
      origins: [originPattern(baseUrl)],
    });
  }

  async function apiFetch(path, options) {
    const settings = await getSettings();
    const password = options.password != null ? options.password : await getMasterPassword();
    if (!password) {
      const error = new Error("locked");
      error.code = "locked";
      throw error;
    }
    const header = basicAuthHeader(password);
    if (!header) {
      const error = new Error("This master password contains characters the extension cannot send.");
      error.code = "password-encoding";
      throw error;
    }
    const permitted = await hasHostPermission(settings.baseUrl);
    if (!permitted) {
      const error = new Error("Grant the extension access to the webpass server in Options.");
      error.code = "permission";
      throw error;
    }
    const url = apiRoot(settings.baseUrl) + path;
    let response;
    try {
      response = await fetch(url, {
        method: options.method || "GET",
        headers: {
          Authorization: header,
          Accept: "application/json",
          "Content-Type": options.body ? "application/json" : "application/json",
        },
        body: options.body ? JSON.stringify(options.body) : undefined,
        cache: "no-store",
        credentials: "omit",
        referrerPolicy: "no-referrer",
      });
    } catch (err) {
      const error = new Error("Could not reach the webpass server.");
      error.code = "network";
      throw error;
    }
    await touchActivity();
    let payload = null;
    const text = await response.text();
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (err) {
        payload = null;
      }
    }
    if (response.status === 401) {
      await lock();
      const error = new Error("Master password was rejected.");
      error.code = "auth";
      throw error;
    }
    if (response.status === 403) {
      const error = new Error((payload && payload.msg) || "The server refused the request.");
      error.code = "forbidden";
      throw error;
    }
    if (!response.ok) {
      const error = new Error((payload && payload.msg) || ("Server returned " + response.status));
      error.code = "http";
      error.status = response.status;
      throw error;
    }
    return payload;
  }

  async function verifyUnlock(password) {
    // A host the vault will not contain. An older server ignores host and
    // returns every summary; that response has no host_match flag.
    const payload = await apiFetch("/secret/search", {
      method: "POST",
      password: password,
      body: { host: "unlock-check.invalid" },
    });
    if (!payload || payload.host_match !== true) {
      const error = new Error(
        "This webpass server does not support host lookup. Deploy the updated pywebpass before using the extension. The vault was not downloaded."
      );
      error.code = "old-server";
      throw error;
    }
    return true;
  }

  async function searchByHost(host) {
    const payload = await apiFetch("/secret/search", {
      method: "POST",
      body: { host: host },
    });
    if (!payload || payload.host_match !== true) {
      const error = new Error(
        "This webpass server does not support host lookup. Deploy the updated pywebpass before using the extension. The vault was not downloaded."
      );
      error.code = "old-server";
      throw error;
    }
    return Array.isArray(payload.data) ? payload.data : [];
  }

  async function getSecret(uuid) {
    const payload = await apiFetch("/secret/" + encodeURIComponent(uuid), {
      method: "GET",
    });
    if (!payload || !payload.data) {
      throw new Error("Secret was not returned.");
    }
    return payload.data;
  }

  function hostnameFromTabUrl(tabUrl) {
    try {
      const parsed = new URL(tabUrl);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        return null;
      }
      return parsed.hostname || null;
    } catch (err) {
      return null;
    }
  }

  const MULTI_SUFFIXES = {
    "ac.uk": true, "co.uk": true, "gov.uk": true, "ltd.uk": true, "me.uk": true,
    "net.uk": true, "org.uk": true, "plc.uk": true, "sch.uk": true,
    "com.au": true, "net.au": true, "org.au": true, "edu.au": true, "gov.au": true,
    "co.nz": true, "net.nz": true, "org.nz": true, "co.jp": true, "or.jp": true,
    "ne.jp": true, "ac.jp": true, "com.br": true, "co.za": true, "com.cn": true,
    "co.in": true, "com.mx": true, "co.kr": true, "com.tw": true, "com.sg": true,
    "com.hk": true, "co.il": true, "com.tr": true, "github.io": true,
    "herokuapp.com": true, "appspot.com": true, "pages.dev": true, "web.app": true,
    "firebaseapp.com": true, "blogspot.com": true, "wordpress.com": true,
  };

  function hostnameFromEntryUrl(value) {
    const text = String(value || "").trim();
    if (!text) {
      return null;
    }
    let candidate = text;
    if (text.indexOf("://") === -1) {
      candidate = text.indexOf("//") === 0 ? "https:" + text : "https://" + text;
    }
    try {
      return new URL(candidate).hostname || null;
    } catch (err) {
      return null;
    }
  }

  function isIpOrSingleLabel(host) {
    if (!host) {
      return true;
    }
    if (host.indexOf(":") !== -1) {
      return true;
    }
    if (/^\d{1,3}(\.\d{1,3}){3}$/.test(host)) {
      return true;
    }
    return host.indexOf(".") === -1;
  }

  function registrableDomain(host) {
    host = String(host || "").toLowerCase().replace(/\.$/, "");
    if (!host || isIpOrSingleLabel(host)) {
      return host;
    }
    const labels = host.split(".");
    for (let i = 0; i < labels.length; i += 1) {
      const suffix = labels.slice(i).join(".");
      if (MULTI_SUFFIXES[suffix]) {
        if (i === 0) {
          return host;
        }
        return labels.slice(i - 1).join(".");
      }
    }
    if (labels.length >= 2) {
      return labels.slice(-2).join(".");
    }
    return host;
  }

  function hostsMatch(pageHost, entryUrl) {
    const entryHost = hostnameFromEntryUrl(entryUrl);
    if (!pageHost || !entryHost) {
      return false;
    }
    const page = pageHost.toLowerCase();
    const entry = entryHost.toLowerCase();
    if (page === entry) {
      return true;
    }
    if (isIpOrSingleLabel(page) || isIpOrSingleLabel(entry)) {
      return false;
    }
    return registrableDomain(page) === registrableDomain(entry);
  }

  root.webpassApi = {
    DEFAULT_BASE_URL,
    DEFAULT_AUTO_LOCK_MINUTES,
    normalizeBaseUrl,
    apiRoot,
    originPattern,
    getSettings,
    saveSettings,
    getMasterPassword,
    unlock,
    touchActivity,
    lock,
    hasHostPermission,
    verifyUnlock,
    searchByHost,
    getSecret,
    hostnameFromTabUrl,
    hostnameFromEntryUrl,
    hostsMatch,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
