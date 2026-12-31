(function () {
  const form = document.getElementById("options-form");
  const baseInput = document.getElementById("base-url");
  const lockInput = document.getElementById("auto-lock");
  const statusEl = document.getElementById("status");

  function setStatus(text, isError) {
    statusEl.hidden = !text;
    statusEl.textContent = text || "";
    statusEl.className = isError ? "status warn" : "status";
  }

  async function load() {
    const settings = await webpassApi.getSettings();
    baseInput.value = settings.baseUrl;
    lockInput.value = String(settings.autoLockMinutes);
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    let baseUrl;
    try {
      baseUrl = webpassApi.normalizeBaseUrl(baseInput.value);
      const parsed = new URL(baseUrl + "/");
      if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
        throw new Error("URL must be http or https.");
      }
    } catch (err) {
      setStatus("Enter a valid http(s) base URL.", true);
      return;
    }
    let minutes = parseInt(lockInput.value, 10);
    if (!Number.isFinite(minutes) || minutes < 1 || minutes > 240) {
      setStatus("Auto-lock must be between 1 and 240 minutes.", true);
      return;
    }
    const previous = await webpassApi.getSettings();
    const origin = webpassApi.originPattern(baseUrl);
    const granted = await chrome.permissions.request({ origins: [origin] });
    if (!granted) {
      setStatus("Host permission was not granted. The extension cannot reach the server.", true);
      return;
    }
    if (previous.baseUrl !== baseUrl) {
      const oldOrigin = webpassApi.originPattern(previous.baseUrl);
      if (oldOrigin !== origin) {
        await chrome.permissions.remove({ origins: [oldOrigin] });
      }
    }
    await webpassApi.saveSettings(baseUrl, minutes);
    await webpassApi.lock();
    if (baseUrl.indexOf("http://") === 0) {
      setStatus("Saved. HTTP sends the master password without TLS. Prefer HTTPS.", true);
      return;
    }
    setStatus("Saved. Unlock the extension from the toolbar popup.", false);
  });

  load();
})();
