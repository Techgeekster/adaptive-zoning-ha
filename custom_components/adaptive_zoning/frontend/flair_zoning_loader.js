/**
 * Flair Zoning strategy loader — registers ll-strategy-* immediately, loads core JS.
 */
(function () {
  // HA builds tags as `ll-strategy-{kind}-{name}` after stripping `custom:`.
  // Register underscore + hyphen, with and without the `custom-` prefix, plus
  // legacy `ll-strategy-{name}` tags from older HA frontends.
  const STRATEGIES = [
    ["ll-strategy-dashboard-flair_zoning", "dashboard"],
    ["ll-strategy-dashboard-flair-zoning", "dashboard"],
    ["ll-strategy-dashboard-custom-flair_zoning", "dashboard"],
    ["ll-strategy-dashboard-custom-flair-zoning", "dashboard"],
    ["ll-strategy-view-flair_zoning", "view"],
    ["ll-strategy-view-flair-zoning", "view"],
    ["ll-strategy-view-custom-flair_zoning", "view"],
    ["ll-strategy-view-custom-flair-zoning", "view"],
    ["ll-strategy-section-flair_zoning", "section"],
    ["ll-strategy-section-flair-zoning", "section"],
    ["ll-strategy-section-custom-flair_zoning", "section"],
    ["ll-strategy-section-custom-flair-zoning", "section"],
    ["ll-strategy-flair_zoning", "view"],
    ["ll-strategy-flair-zoning", "view"],
  ];

  let impl = null;
  let readyResolve;
  const ready = new Promise((resolve) => {
    readyResolve = resolve;
  });

  function createDeferredClass(kind) {
    class FlairZoningDeferredStrategy extends HTMLElement {
      static async generate(config, hass) {
        await ready;
        if (!impl || !impl[kind]) {
          throw new Error("Flair Zoning strategy module still loading");
        }
        return impl[kind](config, hass);
      }
    }
    return FlairZoningDeferredStrategy;
  }

  function defineStrategy(tag, kind) {
    if (customElements.get(tag)) return true;
    try {
      customElements.define(tag, createDeferredClass(kind));
    } catch (_err) {
      // Native registry may already own this tag (scoped-registry race).
    }
    if (customElements.get(tag)) return true;
    try {
      customElements.define(tag, createDeferredClass(kind));
    } catch (_err2) {
      // Still unavailable in the active registry.
    }
    return Boolean(customElements.get(tag));
  }

  function ensureStrategyElements() {
    for (const [tag, kind] of STRATEGIES) {
      defineStrategy(tag, kind);
    }
  }

  ensureStrategyElements();
  if (typeof customElements.whenDefined === "function") {
    customElements
      .whenDefined("home-assistant")
      .then(ensureStrategyElements)
      .catch(ensureStrategyElements);
  }
  [0, 16, 50, 100, 250, 500, 1000, 2000, 4000, 8000].forEach((ms) => {
    window.setTimeout(ensureStrategyElements, ms);
  });

  if (window.__flairZoningLoaderInit) return;
  window.__flairZoningLoaderInit = true;

  const LOADER_VERSION = "0.3.235";

  window.__flairZoningBoot = (handlers) => {
    impl = handlers;
    if (readyResolve) readyResolve();
  };

  function loaderVersionFromScript() {
    const script =
      document.currentScript ||
      [...document.querySelectorAll("script")].find((entry) =>
        (entry.src || "").includes("/flair_zoning_files/flair_zoning_loader.js")
      );
    if (!script || !script.src) return LOADER_VERSION;
    try {
      return (
        new URL(script.src, window.location.origin).searchParams.get("v") ||
        LOADER_VERSION
      );
    } catch (_err) {
      return LOADER_VERSION;
    }
  }

  const CORE_VERSION = loaderVersionFromScript();
  const CORE_URL = `/flair_zoning_files/flair_zoning.js?v=${CORE_VERSION}`;
  window.__FLAIR_ZONING_LOADER_VERSION = LOADER_VERSION;
  window.__FLAIR_ZONING_CORE_VERSION = CORE_VERSION;

  document
    .querySelectorAll('script[src*="/flair_zoning_files/flair_zoning.js"]')
    .forEach((entry) => {
      try {
        const entryUrl = new URL(entry.src, window.location.origin).href;
        const coreUrl = new URL(CORE_URL, window.location.origin).href;
        if (entryUrl !== coreUrl) entry.remove();
      } catch (_err) {
        entry.remove();
      }
    });

  if (
    ![...document.querySelectorAll("script")].some((entry) =>
      (entry.src || "").includes("/flair_zoning_files/flair_zoning.js")
    )
  ) {
    const script = document.createElement("script");
    script.src = CORE_URL;
    script.async = false;
    document.head.appendChild(script);
  }
})();
