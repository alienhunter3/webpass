(function () {
  const statusEl = document.getElementById("status");
  const setupEl = document.getElementById("setup");
  const unlockEl = document.getElementById("unlock");
  const matchesEl = document.getElementById("matches");
  const lockBtn = document.getElementById("lock");
  const listEl = document.getElementById("list");
  const emptyEl = document.getElementById("empty");
  const siteEl = document.getElementById("site");
  const httpWarning = document.getElementById("http-warning");
  const httpConfirmWrap = document.getElementById("http-confirm-wrap");
  const httpConfirm = document.getElementById("http-confirm");
  const masterInput = document.getElementById("master");

  let currentTab = null;
  let currentHost = "";

  function show(el, on) {
    el.hidden = !on;
  }

  function setStatus(text, isError) {
    if (!text) {
      show(statusEl, false);
      statusEl.textContent = "";
      return;
    }
    statusEl.textContent = text;
    statusEl.className = isError ? "status warn" : "status";
    show(statusEl, true);
  }

  function hidePanels() {
    show(setupEl, false);
    show(unlockEl, false);
    show(matchesEl, false);
  }

  async function currentActiveTab() {
    // The popup is its own window. After it opens, lastFocusedWindow can be
    // the popup, which has no page tab. Use the last focused normal window.
    const win = await chrome.windows.getLastFocused({ windowTypes: ["normal"] });
    if (!win || win.id == null) {
      return null;
    }
    const tabs = await chrome.tabs.query({ active: true, windowId: win.id });
    return tabs[0] || null;
  }

  function allowHttpFill() {
    if (!currentTab || !currentTab.url || currentTab.url.indexOf("http://") !== 0) {
      return true;
    }
    return httpConfirm.checked;
  }

  async function copyText(value) {
    await navigator.clipboard.writeText(value || "");
  }

  function renderMatches(items) {
    listEl.textContent = "";
    show(emptyEl, items.length === 0);
    items.forEach(function (item) {
      const li = document.createElement("li");
      const title = document.createElement("div");
      title.className = "title";
      title.textContent = item.title || "(untitled)";
      const username = document.createElement("div");
      username.className = "username";
      username.textContent = item.username || "";
      const url = document.createElement("div");
      url.className = "url";
      url.textContent = item.url || "";
      const actions = document.createElement("div");
      actions.className = "actions";

      const fillBtn = document.createElement("button");
      fillBtn.type = "button";
      fillBtn.textContent = "Fill";
      fillBtn.addEventListener("click", function () {
        fillEntry(item.uuid);
      });

      const copyUser = document.createElement("button");
      copyUser.type = "button";
      copyUser.textContent = "Copy username";
      copyUser.addEventListener("click", function () {
        copyField(item.uuid, "username");
      });

      const copyPass = document.createElement("button");
      copyPass.type = "button";
      copyPass.textContent = "Copy password";
      copyPass.addEventListener("click", function () {
        copyField(item.uuid, "password");
      });

      actions.appendChild(fillBtn);
      actions.appendChild(copyUser);
      actions.appendChild(copyPass);
      li.appendChild(title);
      li.appendChild(username);
      li.appendChild(url);
      li.appendChild(actions);
      listEl.appendChild(li);
    });
  }

  async function copyField(uuid, field) {
    try {
      const secret = await webpassApi.getSecret(uuid);
      await copyText(secret[field] || "");
      setStatus(field === "password" ? "Password copied." : "Username copied.", false);
    } catch (err) {
      setStatus(err.message || String(err), true);
      if (err.code === "locked" || err.code === "auth") {
        await showUnlock();
      }
    }
  }

  async function fillEntry(uuid) {
    if (!allowHttpFill()) {
      setStatus("Confirm the HTTP warning before filling.", true);
      return;
    }
    try {
      const response = await chrome.runtime.sendMessage({
        type: "fill",
        tabId: currentTab.id,
        uuid: uuid,
        expectedHost: currentHost,
        allowHttp: allowHttpFill(),
      });
      if (!response || !response.ok) {
        const reason = response && response.result && response.result.reason;
        if (reason === "no-password-field") {
          setStatus("No visible password field. Use Copy instead.", true);
          return;
        }
        setStatus((response && response.error) || "Could not fill this page.", true);
        return;
      }
      setStatus("Filled the login form.", false);
    } catch (err) {
      setStatus(err.message || String(err), true);
    }
  }

  async function showUnlock() {
    hidePanels();
    show(lockBtn, false);
    show(unlockEl, true);
    masterInput.value = "";
    masterInput.focus();
  }

  async function loadMatches() {
    hidePanels();
    show(lockBtn, true);
    currentTab = await currentActiveTab();
    if (!currentTab || !currentTab.url) {
      setStatus("Could not read this tab. Click the webpass toolbar icon and try again.", true);
      return;
    }
    currentHost = webpassApi.hostnameFromTabUrl(currentTab.url) || "";
    if (!currentHost) {
      setStatus("This page has no website host to match.", true);
      return;
    }
    const isHttp = currentTab.url.indexOf("http://") === 0;
    show(httpWarning, isHttp);
    show(httpConfirmWrap, isHttp);
    httpConfirm.checked = false;
    siteEl.textContent = currentHost;
    show(matchesEl, true);
    try {
      const items = await webpassApi.searchByHost(currentHost);
      renderMatches(items);
      setStatus("", false);
    } catch (err) {
      renderMatches([]);
      setStatus(err.message || String(err), true);
      if (err.code === "locked" || err.code === "auth") {
        await showUnlock();
      }
    }
  }

  async function refresh() {
    setStatus("", false);
    const settings = await webpassApi.getSettings();
    const permitted = await webpassApi.hasHostPermission(settings.baseUrl);
    if (!permitted) {
      hidePanels();
      show(lockBtn, false);
      show(setupEl, true);
      return;
    }
    const password = await webpassApi.getMasterPassword();
    if (!password) {
      await showUnlock();
      return;
    }
    await loadMatches();
  }

  document.getElementById("unlock-form").addEventListener("submit", async function (event) {
    event.preventDefault();
    const password = masterInput.value;
    masterInput.value = "";
    if (!password) {
      setStatus("Enter the master password.", true);
      return;
    }
    setStatus("Unlocking…", false);
    try {
      await webpassApi.verifyUnlock(password);
      await webpassApi.unlock(password);
      await loadMatches();
    } catch (err) {
      await webpassApi.lock();
      setStatus(err.message || String(err), true);
      await showUnlock();
    }
  });

  lockBtn.addEventListener("click", async function () {
    await chrome.runtime.sendMessage({ type: "lock" });
    setStatus("Locked.", false);
    await showUnlock();
  });

  document.getElementById("open-options").addEventListener("click", function () {
    chrome.runtime.openOptionsPage();
  });

  refresh();
})();
