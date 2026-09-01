/**
 * Flair Zoning boot — tiny classic JS entry (runs before ES modules).
 * Registers strategy stubs + in-panel loader card immediately.
 */
(function () {
  if (window.__flairZoningBootInit) return;
  window.__flairZoningBootInit = true;

  const BOOT_VERSION = "0.3.184";

  function bootVersionFromScript() {
    const script =
      document.currentScript ||
      [...document.querySelectorAll("script")].find((entry) =>
        (entry.src || "").includes("/flair_zoning_files/flair_zoning_boot.js")
      );
    if (!script || !script.src) return BOOT_VERSION;
    try {
      return (
        new URL(script.src, window.location.origin).searchParams.get("v") ||
        BOOT_VERSION
      );
    } catch (_err) {
      return BOOT_VERSION;
    }
  }

  const VERSION = bootVersionFromScript();
  window.__FLAIR_ZONING_BOOT_VERSION = VERSION;

  if (!customElements.get("flair-zoning-page-loader")) {
    class FlairZoningPageLoader extends HTMLElement {
      connectedCallback() {
        if (this._rendered) return;
        this._rendered = true;
        const root = this.shadowRoot || this.attachShadow({ mode: "open" });
        root.innerHTML = `
          <style>
            :host {
              display: block;
              width: 100%;
              min-height: 280px;
            }
            .wrap {
              display: flex;
              flex-direction: column;
              align-items: center;
              justify-content: center;
              gap: 16px;
              min-height: 280px;
              padding: 48px 16px;
              box-sizing: border-box;
              color: var(--primary-text-color, #fff);
            }
            .spin {
              width: 44px;
              height: 44px;
              border: 4px solid rgba(3, 169, 244, 0.22);
              border-top-color: #03a9f4;
              border-radius: 50%;
              animation: fz-spin 0.75s linear infinite;
              box-sizing: border-box;
            }
            p {
              margin: 0;
              font: 500 15px/1.4 var(--ha-font-family-body, Roboto, sans-serif);
              opacity: 0.88;
            }
            @keyframes fz-spin { to { transform: rotate(360deg); } }
          </style>
          <div class="wrap" role="status" aria-live="polite">
            <div class="spin"></div>
            <p>Loading Flair Zoning…</p>
          </div>
        `;
      }

      getCardSize() {
        return 4;
      }
    }
    customElements.define("flair-zoning-page-loader", FlairZoningPageLoader);
  }

  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "custom:flair-zoning-page-loader")) {
    window.customCards.push({
      type: "custom:flair-zoning-page-loader",
      name: "Flair Zoning Loader",
      description: "In-dashboard loading placeholder",
    });
  }

  const LOADER_CARD = { type: "custom:flair-zoning-page-loader" };

  function bootView(config) {
    const cfg = config || {};
    return {
      title: cfg.title || "Flair Zoning",
      path: cfg.path || "flair-zoning",
      panel: true,
      cards: [LOADER_CARD],
    };
  }

  function bootDashboard(config) {
    const cfg = config || {};
    return {
      title: cfg.title || "Flair Zoning",
      views: [bootView(cfg)],
    };
  }

  function bootSection() {
    return { type: "grid", cards: [LOADER_CARD] };
  }

  function bootForKind(kind, config) {
    if (kind === "dashboard") return bootDashboard(config);
    if (kind === "section") return bootSection();
    return bootView(config);
  }

  let impl = window.__flairZoningStrategyImpl || null;
  let coreRequested = false;

  function loadCoreChain() {
    if (coreRequested) return;
    coreRequested = true;
    const loaderUrl = `/flair_zoning_files/flair_zoning_loader.js?v=${VERSION}`;
    if (
      ![...document.querySelectorAll("script")].some((entry) =>
        (entry.src || "").includes("/flair_zoning_files/flair_zoning_loader.js")
      )
    ) {
      const boot = document.createElement("script");
      boot.src = loaderUrl;
      boot.async = false;
      document.head.appendChild(boot);
    }
  }

  function reloadLovelaceView() {
    window.dispatchEvent(new CustomEvent("location-changed"));
    try {
      const ha = document.querySelector("home-assistant");
      const main = ha?.shadowRoot?.querySelector("home-assistant-main");
      const panel = main?.shadowRoot?.querySelector("ha-panel-lovelace");
      if (panel?.lovelace?.loadConfig) {
        panel.lovelace.loadConfig(false);
      } else if (panel?.lovelace?.reload) {
        panel.lovelace.reload();
      }
    } catch (_err) {
      // Best-effort refresh once the real strategy module is ready.
    }
  }

  window.__flairZoningBoot = (handlers) => {
    impl = handlers;
    window.__flairZoningStrategyImpl = handlers;
    reloadLovelaceView();
  };

  window.__flairZoningMarkPageReady = function () {};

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

  function createStrategyClass(kind) {
    class FlairZoningBootStrategy extends HTMLElement {
      static async generate(config, hass) {
        loadCoreChain();
        if (impl && impl[kind]) {
          return impl[kind](config, hass);
        }
        return bootForKind(kind, config);
      }
    }
    return FlairZoningBootStrategy;
  }

  function defineStrategy(tag, kind) {
    if (customElements.get(tag)) return true;
    try {
      customElements.define(tag, createStrategyClass(kind));
    } catch (_err) {
      // Scoped-registry race on some HA builds.
    }
    return Boolean(customElements.get(tag));
  }

  function ensureStrategies() {
    for (const [tag, kind] of STRATEGIES) {
      defineStrategy(tag, kind);
    }
  }

  ensureStrategies();
  if (typeof customElements.whenDefined === "function") {
    customElements
      .whenDefined("home-assistant")
      .then(ensureStrategies)
      .catch(ensureStrategies);
  }
  [0, 16, 50, 100, 250, 500].forEach((ms) => {
    window.setTimeout(ensureStrategies, ms);
  });
})();
