/**
 * Flair Zoning page spinner — classic script (not module) so it runs as soon as
 * Lovelace loads resources, before the strategy module finishes booting.
 */
(function () {
  if (window.__flairZoningSpinnerInit) return;
  window.__flairZoningSpinnerInit = true;

  const SPINNER_VERSION = "0.3.182";

  function isFlairZoningRoute() {
    return /flair[-_]?zoning/i.test(window.location.pathname || "");
  }

  function mountTarget() {
    return document.body || document.documentElement;
  }

  function ensureSpinnerStyles() {
    if (document.getElementById("fz-strategy-spinner-css")) return;
    const style = document.createElement("style");
    style.id = "fz-strategy-spinner-css";
    style.textContent = `
      #fz-strategy-page-loader {
        position: fixed;
        inset: 0;
        z-index: 100000;
        display: flex;
        align-items: center;
        justify-content: center;
        background: var(--primary-background-color, #111);
        color: var(--primary-text-color, #fff);
        pointer-events: none;
      }
      #fz-strategy-page-loader .fz-strategy-spinner-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 12px;
        padding: 24px;
      }
      #fz-strategy-page-loader .fz-strategy-spinner {
        width: 40px;
        height: 40px;
        border: 3px solid color-mix(in srgb, var(--primary-color, #03a9f4) 25%, transparent);
        border-top-color: var(--primary-color, #03a9f4);
        border-radius: 50%;
        animation: fz-strategy-spin 0.8s linear infinite;
      }
      #fz-strategy-page-loader p {
        margin: 0;
        font-size: 0.95rem;
        opacity: 0.85;
      }
      @keyframes fz-strategy-spin {
        to { transform: rotate(360deg); }
      }
    `;
    (document.head || mountTarget()).appendChild(style);
  }

  function showPageSpinner() {
    if (!isFlairZoningRoute() && !window.__flairZoningForceSpinner) return;
    window.__flairZoningSpinnerActive = true;
    ensureSpinnerStyles();
    if (document.getElementById("fz-strategy-page-loader")) return;
    const el = document.createElement("div");
    el.id = "fz-strategy-page-loader";
    el.innerHTML =
      '<div class="fz-strategy-spinner-wrap"><div class="fz-strategy-spinner" role="status" aria-live="polite"></div><p>Loading Flair Zoning…</p></div>';
    mountTarget().appendChild(el);
  }

  function hidePageSpinner() {
    window.__flairZoningSpinnerActive = false;
    document.getElementById("fz-strategy-page-loader")?.remove();
  }

  function markPageReady() {
    window.__flairZoningPageReady = true;
    hidePageSpinner();
  }

  window.__flairZoningShowPageSpinner = showPageSpinner;
  window.__flairZoningHidePageSpinner = hidePageSpinner;
  window.__flairZoningMarkPageReady = markPageReady;
  window.__FLAIR_ZONING_SPINNER_VERSION = SPINNER_VERSION;

  function onRouteMaybeShow() {
    if (isFlairZoningRoute()) {
      if (!window.__flairZoningPageReady) {
        showPageSpinner();
      }
    }
  }

  function bindNavigation() {
    window.addEventListener("location-changed", onRouteMaybeShow);
    window.addEventListener("popstate", onRouteMaybeShow);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", onRouteMaybeShow, { once: true });
  } else {
    onRouteMaybeShow();
  }
  bindNavigation();

  window.setTimeout(onRouteMaybeShow, 0);
  window.setTimeout(onRouteMaybeShow, 50);

  window.setTimeout(() => {
    if (window.__flairZoningSpinnerActive && !window.__flairZoningPageReady) {
      hidePageSpinner();
    }
  }, 90000);
})();
