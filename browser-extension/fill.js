/* Injected into the top frame only, after an explicit Fill action. */
function webpassFillLogin(username, password) {
  function visible(el) {
    if (!el || el.disabled || el.readOnly) {
      return false;
    }
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") {
      return false;
    }
    if (parseFloat(style.opacity || "1") === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function setValue(el, value) {
    el.focus();
    el.value = value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function fieldType(el) {
    return (el.getAttribute("type") || "text").toLowerCase();
  }

  const passwordFields = Array.from(document.querySelectorAll('input[type="password"]')).filter(visible);
  if (!passwordFields.length) {
    return { ok: false, reason: "no-password-field" };
  }
  const passwordField = passwordFields[0];
  const userTypes = { text: true, email: true, tel: true, url: true, "": true };
  const candidates = Array.from(document.querySelectorAll("input")).filter(function (el) {
    if (!visible(el) || el === passwordField) {
      return false;
    }
    return !!userTypes[fieldType(el)];
  });
  let usernameField = null;
  for (let i = 0; i < candidates.length; i += 1) {
    const position = candidates[i].compareDocumentPosition(passwordField);
    if (position & Node.DOCUMENT_POSITION_FOLLOWING) {
      usernameField = candidates[i];
    }
  }
  if (!usernameField) {
    const named = candidates.find(function (el) {
      const hint = (
        (el.getAttribute("autocomplete") || "") + " " +
        (el.getAttribute("name") || "") + " " +
        (el.getAttribute("id") || "")
      ).toLowerCase();
      return hint.indexOf("user") !== -1 || hint.indexOf("email") !== -1 || hint.indexOf("login") !== -1;
    });
    usernameField = named || null;
  }
  if (usernameField && username) {
    setValue(usernameField, username);
  }
  if (password) {
    setValue(passwordField, password);
  }
  return {
    ok: true,
    filledUsername: !!(usernameField && username),
    filledPassword: !!password,
  };
}
