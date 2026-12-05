/* UI mirrors server decisions. Every paid action is also authorized by the API. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const i18n = window.headbopI18n;
  const dialog = $("purchase-dialog");
  let access = null;
  let returnFocus;
  let challenge;
  let pending = false;
  async function api(path, body) {
    const response = await fetch(path, { method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": window.headbopAuth?.csrf || "" },
      body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(20000) });
    const data = await response.json();
    if (!response.ok) throw new Error(i18n.translateError(data));
    return data;
  }
  function message(value, error = false) {
    $("purchase-message").textContent = value;
    $("purchase-message").hidden = !value;
    $("purchase-message").classList.toggle("error", error);
  }
  async function refresh() {
    if (!window.headbopAuth?.csrf) return;
    try {
      access = await api("/api/access");
      i18n.bindText($("preview-allowance"), access.premium ? "commerce.premium" : "commerce.remaining", { count: access.remaining });
      $("purchase-checkout").disabled = !access.payments_available;
      $("purchase-unavailable").hidden = access.payments_available;
      $("recover-submit").disabled = !access.payments_available;
    } catch (_) {
      access = null;
      i18n.bindText($("preview-allowance"), "commerce.checking");
    }
    return access;
  }
  for (const [id, paidValue, fallback] of [["fps", "60", "30"], ["resolution", "1080", "720"]]) {
    $(id).addEventListener("change", async () => {
      if ($(id).value === paidValue && !(await window.headbopCommerce.requirePremium())) {
        $(id).value = fallback;
        $(id).dispatchEvent(new Event("change"));
      }
    });
  }
  function open(recovery = false) {
    if (!dialog.open) returnFocus = document.activeElement;
    $("recovery-panel").hidden = !recovery;
    message("");
    if (!dialog.open) { dialog.showModal(); $("purchase-close").focus({ preventScroll: true }); dialog.scrollTop = 0; }
    if (recovery) $("recovery-email").focus();
    refresh();
  }
  function close() { dialog.close(); }
  dialog.addEventListener("close", () => { returnFocus?.focus?.({ preventScroll: true }); });
  dialog.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const items = [...dialog.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),[tabindex="0"]')]
      .filter(node => node.getClientRects().length > 0);
    const first = items[0], last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  $("purchase-close").addEventListener("click", close);
  $("purchase-recover").addEventListener("click", () => { $("recovery-panel").hidden = false; $("recovery-email").focus(); });
  $("access-button").addEventListener("click", () => open(true));
  document.querySelectorAll("[data-purchase]").forEach(button => button.addEventListener("click", async () => {
    try { await window.headbopAuth.ensure(); open(); } catch (_) { location.hash = "#studio"; }
  }));
  $("purchase-checkout").addEventListener("click", async () => {
    if (pending) return;
    pending = true; $("purchase-checkout").disabled = true; message("");
    try {
      const result = await api("/api/checkout", {});
      const destination = new URL(result.url);
      if (destination.protocol !== "https:" || destination.hostname !== "pay.cakto.com.br") throw new Error(i18n.t("error.payments_unavailable"));
      // Keep the current project open while the hosted checkout runs separately.
      const anchor = document.createElement("a");
      anchor.href = destination.href; anchor.target = "_blank"; anchor.rel = "noopener noreferrer";
      document.body.append(anchor); anchor.click(); anchor.remove();
      $("recovery-panel").hidden = false;
      message(i18n.t("commerce.afterCheckout"));
    } catch (error) { message(error.message || i18n.t("error.network"), true); }
    finally { pending = false; refresh(); }
  });
  $("recovery-form").addEventListener("submit", async event => {
    event.preventDefault(); if (pending) return;
    pending = true; $("recover-submit").disabled = true;
    try {
      const result = await api("/api/access/recover", { email: $("recovery-email").value.trim(), order: $("recovery-order").value.trim() });
      challenge = result.challenge;
      $("verification-form").hidden = false;
      message(i18n.t("commerce.codeSent")); $("recovery-code").focus();
    } catch (error) { message(error.message || i18n.t("error.network"), true); }
    finally { pending = false; $("recover-submit").disabled = false; }
  });
  $("verification-form").addEventListener("submit", async event => {
    event.preventDefault(); if (pending) return;
    pending = true; $("verify-submit").disabled = true;
    try {
      await api("/api/access/verify", { challenge, code: $("recovery-code").value.trim() });
      await window.headbopAuth.ensure();
      await refresh(); close();
      document.dispatchEvent(new Event("headbop:premium"));
    } catch (error) { message(error.message || i18n.t("error.network"), true); }
    finally { pending = false; $("verify-submit").disabled = false; }
  });
  document.addEventListener("headbop:session", refresh);
  window.addEventListener("focus", refresh);
  window.headbopCommerce = {
    refresh, open, get access() { return access; },
    async requirePremium() {
      const current = await refresh();
      if (current?.premium) return true;
      open(); return false;
    },
    async canRender() {
      const current = await refresh();
      if (!current) return true; // Server remains authoritative during connectivity failures.
      if (current.premium || current.remaining > 0) return true;
      open(); return false;
    },
  };
})();
