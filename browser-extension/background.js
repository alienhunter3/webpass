importScripts("api.js", "fill.js");

const ALARM_NAME = "webpass-autolock";

async function ensureAlarm() {
  await chrome.alarms.create(ALARM_NAME, { periodInMinutes: 1 });
}

async function restrictSessionStorage() {
  if (chrome.storage.session && chrome.storage.session.setAccessLevel) {
    await chrome.storage.session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
  }
}

chrome.runtime.onInstalled.addListener(async function () {
  await restrictSessionStorage();
  const stored = await chrome.storage.local.get(["baseUrl", "autoLockMinutes"]);
  const update = {};
  if (!stored.baseUrl) {
    update.baseUrl = webpassApi.DEFAULT_BASE_URL;
  }
  if (!stored.autoLockMinutes) {
    update.autoLockMinutes = webpassApi.DEFAULT_AUTO_LOCK_MINUTES;
  }
  if (Object.keys(update).length) {
    await chrome.storage.local.set(update);
  }
  await ensureAlarm();
});

chrome.runtime.onStartup.addListener(async function () {
  await restrictSessionStorage();
  await webpassApi.lock();
  await ensureAlarm();
});

chrome.alarms.onAlarm.addListener(async function (alarm) {
  if (alarm.name !== ALARM_NAME) {
    return;
  }
  await webpassApi.getMasterPassword();
});

async function activeTab() {
  const win = await chrome.windows.getLastFocused({ windowTypes: ["normal"] });
  if (!win || win.id == null) {
    return null;
  }
  const tabs = await chrome.tabs.query({ active: true, windowId: win.id });
  return tabs[0] || null;
}

async function fillTab(tab, secret) {
  const results = await chrome.scripting.executeScript({
    target: { tabId: tab.id, frameIds: [0] },
    func: webpassFillLogin,
    args: [secret.username || "", secret.password || ""],
  });
  return results && results[0] ? results[0].result : { ok: false, reason: "inject-failed" };
}

chrome.runtime.onMessage.addListener(function (message, _sender, sendResponse) {
  (async function () {
    if (!message || !message.type) {
      sendResponse({ ok: false, error: "unknown message" });
      return;
    }
    if (message.type === "lock") {
      await webpassApi.lock();
      sendResponse({ ok: true });
      return;
    }
    if (message.type === "fill") {
      const tab = await chrome.tabs.get(message.tabId);
      if (!tab || !tab.url) {
        sendResponse({ ok: false, error: "No active tab." });
        return;
      }
      const pageHost = webpassApi.hostnameFromTabUrl(tab.url);
      if (!pageHost || pageHost !== message.expectedHost) {
        sendResponse({ ok: false, error: "The tab host changed. Open the popup again." });
        return;
      }
      if (tab.url.indexOf("http://") === 0 && !message.allowHttp) {
        sendResponse({ ok: false, error: "Refusing to fill an HTTP page without confirmation.", code: "http" });
        return;
      }
      const password = await webpassApi.getMasterPassword();
      if (!password) {
        sendResponse({ ok: false, error: "Locked.", code: "locked" });
        return;
      }
      const secret = await webpassApi.getSecret(message.uuid);
      if (!webpassApi.hostsMatch(pageHost, secret.url)) {
        sendResponse({ ok: false, error: "That entry's URL does not match this site." });
        return;
      }
      const result = await fillTab(tab, secret);
      sendResponse({ ok: !!(result && result.ok), result: result });
      return;
    }
    sendResponse({ ok: false, error: "unknown message" });
  })().catch(function (err) {
    sendResponse({ ok: false, error: err.message || String(err), code: err.code });
  });
  return true;
});

chrome.commands.onCommand.addListener(async function (command) {
  if (command !== "fill-best-match") {
    return;
  }
  const password = await webpassApi.getMasterPassword();
  if (!password) {
    try {
      await chrome.action.openPopup();
    } catch (err) {
      await chrome.action.setBadgeText({ text: "lock" });
    }
    return;
  }
  const tab = await activeTab();
  if (!tab || !tab.url) {
    return;
  }
  if (tab.url.indexOf("http://") === 0) {
    try {
      await chrome.action.openPopup();
    } catch (err) {
      await chrome.action.setBadgeText({ text: "http" });
    }
    return;
  }
  const host = webpassApi.hostnameFromTabUrl(tab.url);
  if (!host) {
    return;
  }
  try {
    const matches = await webpassApi.searchByHost(host);
    if (matches.length !== 1) {
      try {
        await chrome.action.openPopup();
      } catch (err) {
        await chrome.action.setBadgeText({ text: String(matches.length) });
      }
      return;
    }
    const secret = await webpassApi.getSecret(matches[0].uuid);
    if (!webpassApi.hostsMatch(host, secret.url)) {
      return;
    }
    await fillTab(tab, secret);
    await chrome.action.setBadgeText({ text: "" });
  } catch (err) {
    try {
      await chrome.action.openPopup();
    } catch (openErr) {
      await chrome.action.setBadgeText({ text: "err" });
    }
  }
});
