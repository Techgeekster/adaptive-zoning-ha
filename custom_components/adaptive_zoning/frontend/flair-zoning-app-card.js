/**
 * Flair Zoning app shell — Flair-style home, in-app room drill-down, schedule, charts, settings.
 */
const FLAIR_ZONING_APP_CARD_BUILD = "0.3.217";
window.__FLAIR_ZONING_APP_CARD_BUILD = FLAIR_ZONING_APP_CARD_BUILD;
const FLAIR_ZONING_CHART_RANGES = [
  { id: "day", label: "Today" },
  { id: "week", label: "Week" },
  { id: "month", label: "Month" },
  { id: "quarter", label: "Quarter" },
  { id: "year", label: "Year" },
];
const FLAIR_ZONING_COMPARE_MODES = [
  { id: "off", label: "No comparison" },
  { id: "previous", label: "Previous period" },
  { id: "last_year", label: "Same period last year" },
];

class FlairZoningAppCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._zones = Array.isArray(this._config.zones) ? this._config.zones : [];
    this._entryId = this._config.entry_id || this._entryId || "";
    this._screen = this._screen || "home";
    this._chartsRanges = this._chartsRanges || {};
    this._chartsCompare = this._chartsCompare || {};
    this._selectedRoom = this._selectedRoom || null;
    this._children = this._children || {};
    this._roomCardEls = this._roomCardEls || [];
    const incoming = Array.isArray(this._config.rooms) ? this._config.rooms : [];
    if (this._roomsOrder && this._roomsOrder.length) {
      const byId = new Map(incoming.map((room) => [room.room_id, room]));
      this._rooms = this._roomsOrder.map((id) => byId.get(id)).filter(Boolean);
      incoming.forEach((room) => {
        if (!this._rooms.some((item) => item.room_id === room.room_id)) {
          this._rooms.push(room);
        }
      });
      this._rooms.forEach((room, index) => {
        room.sort_index = index;
      });
    } else {
      this._rooms = incoming;
    }
    this._maybeInit();
    this._syncChildConfigs();
  }

  set hass(hass) {
    this._hass = hass;
    this._maybeInit();
    this._syncChildren();
    this._syncRoomCards();
    this._updateScreens();
  }

  getCardSize() {
    return 8;
  }

  _maybeInit() {
    if (this._initialized || !this._hass) return;
    this._initialized = true;
    this._injectWideCss();
    this._renderShell();
    this._bindShellEvents();
    void this._mountChildren();
  }

  _syncChildConfigs() {
    if (!this._initialized) return;
    const home = this._children.home;
    if (home && typeof home.setConfig === "function") {
      home.setConfig({
        zones: this._zones,
        rooms: this._rooms,
        navigation_mode: "internal",
        entry_id: this._entryId,
      });
    }
    const schedule = this._children.schedule;
    if (schedule && typeof schedule.setConfig === "function") {
      schedule.setConfig({
        title: "Schedule",
        rooms: this._rooms,
        zones: this._zones,
        entry_id: this._entryId,
      });
    }
    const settings = this._children.settings;
    if (settings && typeof settings.setConfig === "function") {
      settings.setConfig({
        title: "Global options",
        entry_id: this._entryId,
      });
    }
  }

  _injectWideCss() {
    if (document.getElementById("flair-zoning-wide-css")) return;
    const style = document.createElement("style");
    style.id = "flair-zoning-wide-css";
    style.textContent = `
      html {
        --view-max-width: none;
        --ha-view-sections-column-max-width: none;
        --masonry-view-max-width: none;
        --lovelace-background: var(--lovelace-background);
      }
      ha-panel-lovelace,
      hui-root,
      #layout,
      #view,
      hui-view,
      hui-panel-view,
      hui-masonry-view,
      hui-sections-view,
      hui-view-container {
        max-width: none !important;
        width: 100% !important;
      }
      hui-panel-view,
      hui-panel-view > *,
      hui-card {
        max-width: none !important;
        width: 100% !important;
        display: block;
      }
    `;
    document.head.appendChild(style);
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host {
          display: block;
          width: 100%;
          max-width: none;
          margin: 0;
          font-family: var(--ha-font-family-body, Roboto, sans-serif);
        }
        .fz-shell {
          display: flex;
          flex-direction: column;
          min-height: 320px;
          width: 100%;
          max-width: none;
        }
        .fz-screen { display: none; }
        .fz-screen.active { display: block; }
        .fz-tabs {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          border-bottom: 1px solid var(--divider-color, rgba(255, 255, 255, 0.12));
          margin-bottom: 8px;
          background: var(--card-background-color, var(--secondary-background-color, #1c1c1c));
          border-radius: 12px 12px 0 0;
          overflow: hidden;
        }
        .fz-tab {
          border: none;
          background: none;
          cursor: pointer;
          padding: 12px 8px;
          font: inherit;
          font-size: 0.85rem;
          color: var(--secondary-text-color, rgba(255, 255, 255, 0.72));
        }
        .fz-tab.active {
          color: var(--primary-color, #03a9f4);
          font-weight: 600;
        }
        .fz-host {
          width: 100%;
          max-width: 100%;
          min-width: 0;
          overflow: visible;
          box-sizing: border-box;
        }
        .fz-settings-host {
          display: flex;
          flex-direction: column;
          gap: 12px;
          padding: 8px 8px 16px;
          min-height: 120px;
        }
        .fz-settings-status {
          opacity: 0.75;
          font-size: 0.85rem;
          padding: 12px 8px;
        }
        .fz-settings-loader {
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 12px;
          padding: 48px 16px;
          min-height: 180px;
          opacity: 0.9;
        }
        .fz-settings-loader p {
          margin: 0;
          font-size: 0.9rem;
          opacity: 0.8;
        }
        .fz-settings-spinner,
        .fz-page-spinner {
          width: 36px;
          height: 36px;
          border: 3px solid color-mix(in srgb, var(--primary-color, #03a9f4) 25%, transparent);
          border-top-color: var(--primary-color, #03a9f4);
          border-radius: 50%;
          animation: fz-spin 0.8s linear infinite;
        }
        .fz-page-loader {
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 12px;
          padding: 48px 16px;
          min-height: 200px;
        }
        .fz-page-loader p {
          margin: 0;
          font-size: 0.9rem;
          opacity: 0.8;
        }
        @keyframes fz-spin {
          to { transform: rotate(360deg); }
        }
        .fz-settings-error {
          color: var(--error-color, #f44336);
          opacity: 1;
        }
        .fz-charts-host {
          display: flex;
          flex-direction: column;
          gap: 8px;
          padding: 8px 8px 16px;
        }
        .fz-charts-intro,
        .fz-charts-empty {
          background: var(--card-background-color, var(--secondary-background-color, #1c1c1c));
          border-radius: 12px;
          padding: 14px 16px;
          color: var(--primary-text-color, #fff);
          border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.12));
          box-shadow: none;
        }
        .fz-charts-intro h3 {
          margin: 0 0 8px;
          font-size: 1rem;
          font-weight: 600;
          color: var(--primary-text-color, #fff);
        }
        .fz-charts-intro p,
        .fz-charts-empty p {
          margin: 0;
          font-size: 0.875rem;
          line-height: 1.45;
          color: var(--secondary-text-color, rgba(255, 255, 255, 0.78));
        }
        .fz-charts-sync {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 10px;
          margin-top: 12px;
        }
        .fz-charts-sync label {
          font-size: 0.8rem;
          color: var(--secondary-text-color, rgba(255, 255, 255, 0.78));
        }
        .fz-charts-sync select,
        .fz-charts-sync button {
          font: inherit;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.18));
          background: var(--secondary-background-color, rgba(255, 255, 255, 0.06));
          color: var(--primary-text-color, #fff);
          padding: 6px 10px;
        }
        .fz-charts-sync button {
          cursor: pointer;
        }
        .fz-charts-sync button:disabled {
          opacity: 0.55;
          cursor: not-allowed;
        }
        .fz-charts-sync-status {
          flex: 1 1 100%;
          font-size: 0.8rem;
          color: var(--secondary-text-color, rgba(255, 255, 255, 0.78));
          min-height: 1.2em;
        }
        .fz-charts-panel {
          background: var(--card-background-color, var(--secondary-background-color, #1c1c1c));
          border-radius: 12px;
          border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.12));
          overflow: hidden;
        }
        .fz-charts-panel-header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 14px 16px 10px;
          flex-wrap: wrap;
        }
        .fz-charts-panel-header h3 {
          margin: 0;
          font-size: 1rem;
          font-weight: 600;
          color: var(--primary-text-color, #fff);
        }
        .fz-charts-controls {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: flex-end;
          gap: 10px;
          margin-left: auto;
        }
        .fz-charts-range {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .fz-charts-range label {
          font-size: 0.85rem;
          color: var(--secondary-text-color, rgba(255, 255, 255, 0.78));
        }
        .fz-charts-range select {
          font: inherit;
          font-size: 0.85rem;
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.12));
          background: var(--card-background-color, var(--secondary-background-color, #1c1c1c));
          color: var(--primary-text-color, #fff);
          cursor: pointer;
        }
        .fz-charts-panel-body {
          padding: 0 8px 8px;
        }
        .fz-charts-graphs {
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .fz-room-topbar {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 12px 16px 8px;
        }
        .fz-room-back {
          border: none;
          background: none;
          cursor: pointer;
          font-size: 1.4rem;
          opacity: 0.7;
          color: inherit;
          padding: 0 4px;
        }
        .fz-room-title {
          margin: 0;
          font-size: 1.2rem;
          font-weight: 600;
        }
        .fz-room-cards {
          display: flex;
          flex-direction: column;
          gap: 8px;
          padding: 0 8px 16px;
          width: 100%;
          box-sizing: border-box;
        }
        .fz-room-cards ::slotted(*) {
          width: 100%;
          max-width: 100%;
          display: block;
        }
        .fz-room-cards ::slotted(.fz-page-loader) {
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 12px;
          padding: 48px 16px;
          min-height: 200px;
          width: 100%;
          box-sizing: border-box;
        }
        .fz-room-cards ::slotted(.fz-page-loader) p {
          margin: 0;
          font-size: 0.9rem;
          opacity: 0.8;
        }
        .fz-room-cards ::slotted(flair-zoning-compact-settings-card) {
          display: block;
          width: 100%;
        }
        .fz-room-cards ::slotted(.fz-room-compact-settings-host) {
          display: block;
          width: 100%;
        }
        .fz-room-cards ::slotted(.fz-room-compact-settings-host) .fz-compact-settings-card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
          box-sizing: border-box;
        }
        .fz-room-page-advanced {
          padding: 0 8px 8px;
        }
        .fz-room-page-advanced .fz-zone-advanced summary {
          font-size: 0.95rem;
        }
      </style>
      <div class="fz-shell">
        <div class="fz-tabs">
          <button type="button" class="fz-tab active" data-tab="home">Home</button>
          <button type="button" class="fz-tab" data-tab="schedule">Schedule</button>
          <button type="button" class="fz-tab" data-tab="charts">Charts</button>
          <button type="button" class="fz-tab" data-tab="settings">Settings</button>
        </div>
        <div class="fz-screen active" data-screen="home">
          <div class="fz-host fz-home-host"></div>
        </div>
        <div class="fz-screen" data-screen="room">
          <div class="fz-room-topbar">
            <button type="button" class="fz-room-back" id="fzRoomBack" title="Back to home">‹</button>
            <h2 class="fz-room-title" id="fzRoomTitle"></h2>
          </div>
          <div class="fz-room-cards" id="fzRoomCards">
            <slot name="room"></slot>
          </div>
        </div>
        <div class="fz-screen" data-screen="schedule">
          <div class="fz-host fz-schedule-host"></div>
        </div>
        <div class="fz-screen" data-screen="charts">
          <div class="fz-host fz-charts-host"></div>
        </div>
        <div class="fz-screen" data-screen="settings">
          <div class="fz-host fz-settings-host"></div>
        </div>
      </div>
    `;
    this._root = root;
  }

  _bindShellEvents() {
    if (!this._root) return;
    this._root.querySelectorAll(".fz-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._screen = btn.getAttribute("data-tab");
        if (this._screen === "settings") void this._mountSettingsChild();
        if (this._screen === "schedule") void this._mountScheduleChild();
        if (this._screen === "charts") void this._mountChartsTab();
        this._updateScreens();
      });
    });
    this._root.querySelector("#fzRoomBack").addEventListener("click", () => {
      this._screen = "home";
      this._selectedRoom = null;
      this._clearRoomCards();
      this._updateScreens();
    });
  }

  async _mountChildren() {
    if (!this._root || this._childrenMounted) return;

    const homeHost = this._root.querySelector(".fz-home-host");
    if (homeHost && !homeHost.querySelector(".fz-page-loader")) {
      homeHost.innerHTML =
        '<div class="fz-page-loader"><div class="fz-page-spinner" role="status" aria-live="polite"></div><p>Loading…</p></div>';
    }

    await this._raceWhenDefined("flair-zoning-home-card", 8000);
    await this._mountHomeChild();
    this._childrenMounted = true;

    void this._mountSecondaryChildren();
  }

  _showRoomLoader() {
    this._hideRoomLoader();
    const loader = document.createElement("div");
    loader.slot = "room";
    loader.className = "fz-page-loader";
    loader.id = "fzRoomLoader";
    loader.innerHTML =
      '<div class="fz-page-spinner" role="status" aria-live="polite"></div><p>Loading room…</p>';
    this.appendChild(loader);
    this._roomLoaderEl = loader;
  }

  _hideRoomLoader() {
    if (this._roomLoaderEl) {
      this._roomLoaderEl.remove();
      this._roomLoaderEl = null;
    }
    this.querySelector("#fzRoomLoader")?.remove();
  }

  _raceWhenDefined(tag, ms) {
    if (customElements.get(tag)) return Promise.resolve();
    return Promise.race([
      customElements.whenDefined(tag),
      new Promise((resolve) => window.setTimeout(resolve, ms)),
    ]);
  }

  _defineCompactSettingsCard() {
    const tag = "flair-zoning-compact-settings-card";
    if (customElements.get(tag)) return true;
    const CardClass = window.FlairZoningCompactSettingsCard;
    if (!CardClass) return false;
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.registerCard === "function") {
      ui.registerCard(tag, CardClass, FLAIR_ZONING_APP_CARD_BUILD);
    } else {
      customElements.define(tag, CardClass);
    }
    return Boolean(customElements.get(tag));
  }

  async _preloadCompactSettings() {
    if (this._defineCompactSettingsCard()) return true;
    const ensure = window.__flairZoningEnsureScript;
    if (typeof ensure === "function") {
      await ensure(
        "flair-zoning-compact-settings-card",
        "/flair_zoning_files/flair-zoning-compact-settings-card.js"
      );
    }
    return this._defineCompactSettingsCard();
  }

  _mountRoomAdvancedPanels(room, ui, meta) {
    const configs = this._roomAdvancedConfigs(room, ui, meta);
    if (!configs.length) return;

    const mountNow = () => {
      let mounted = 0;
      for (const config of configs) {
        try {
          const el = this._createCompactSettingsElement(config, ui);
          if (!el) continue;
          el.slot = "room";
          this.appendChild(el);
          this._roomCardEls.push(el);
          if (this._hass) {
            if (typeof el.hass !== "undefined") {
              el.hass = this._hass;
            } else if (typeof ui.syncAdvancedPanel === "function") {
              ui.syncAdvancedPanel(el, this._hass);
            }
          }
          mounted += 1;
        } catch (_err) {
          // keep other room cards visible
        }
      }
      return mounted;
    };

    if (this._hasRoomAdvancedPanel()) return;
    if (mountNow() > 0) return;

    const roomId = room?.room_id;
    void this._preloadCompactSettings().then(() => {
      if (roomId && this._selectedRoom?.room_id !== roomId) return;
      if (this._hasRoomAdvancedPanel()) return;
      if (mountNow() > 0) return;
      this._mountRoomAdvancedFallback(configs, ui);
    });
  }

  _hasRoomAdvancedPanel() {
    return Boolean(
      this.querySelector(
        'flair-zoning-compact-settings-card[slot="room"], .fz-room-compact-settings-host[slot="room"]'
      )
    );
  }

  _mountRoomAdvancedFallback(configs, ui) {
    if (!ui || !this._hass) return;
    for (const config of configs) {
      try {
        const host = document.createElement("div");
        host.className = "fz-room-compact-settings-host";
        if (typeof ui.ensureCompactSettingsHostStyles === "function") {
          ui.ensureCompactSettingsHostStyles(host);
        }
        if (typeof ui.mountCompactSettingsCard === "function") {
          ui.mountCompactSettingsCard(host, config, this._hass);
        } else if (typeof ui.mountCompactSettingsSections === "function") {
          ui.mountCompactSettingsSections(host, config, this._hass);
        }
        if (!host.childElementCount) continue;
        host.slot = "room";
        this.appendChild(host);
        this._roomCardEls.push(host);
      } catch (_err) {
        // keep other room cards visible
      }
    }
  }

  _roomAdvancedConfigs(room, ui, meta) {
    const configs = [];
    const sections =
      ui && typeof ui.roomAdvancedSections === "function"
        ? ui.roomAdvancedSections(room)
        : [];
    const usable = sections.filter(
      (section) =>
        (section.entities && section.entities.length) ||
        (section.fields && section.fields.length)
    );
    if (usable.length) {
      configs.push({
        title: "Advanced settings",
        sections: usable,
        entry_id: meta?.entry_id || this._entryId || null,
        room,
        room_id: room?.room_id,
      });
    }
    if (configs.length) return configs;

    const build = window.FlairZoningRoomCards;
    if (!build || typeof build.configs !== "function") return configs;
    for (const config of build.configs(room, meta)) {
      if (
        String(config?.type || "") ===
        "custom:flair-zoning-compact-settings-card"
      ) {
        configs.push(config);
      }
    }
    return configs;
  }

  _createCompactSettingsElement(config, ui) {
    if (this._defineCompactSettingsCard()) {
      try {
        const el = document.createElement("flair-zoning-compact-settings-card");
        if (typeof el.setConfig === "function") el.setConfig(config);
        return el;
      } catch (_err) {
        // fall through to ui-helpers host mount
      }
    }
    if (!ui || !this._hass) return null;
    const host = document.createElement("div");
    host.className = "fz-room-compact-settings-host";
    if (typeof ui.ensureCompactSettingsHostStyles === "function") {
      ui.ensureCompactSettingsHostStyles(host);
    }
    if (typeof ui.mountCompactSettingsCard === "function") {
      ui.mountCompactSettingsCard(host, config, this._hass);
    } else if (typeof ui.mountCompactSettingsSections === "function") {
      ui.mountCompactSettingsSections(host, config, this._hass);
    }
    return host.childElementCount ? host : null;
  }

  async _ensureComponent(tag, srcPath) {
    if (customElements.get(tag)) return true;
    const ensure = window.__flairZoningEnsureScript;
    if (typeof ensure === "function") {
      await ensure(tag, srcPath);
    } else {
      const version =
        window.__FLAIR_ZONING_CORE_VERSION || FLAIR_ZONING_APP_CARD_BUILD;
      const url = `${srcPath}?v=${version}`;
      if (!document.querySelector(`script[src="${url}"]`)) {
        await new Promise((resolve, reject) => {
          const script = document.createElement("script");
          script.src = url;
          script.onload = resolve;
          script.onerror = () => reject(new Error(`Failed to load ${url}`));
          document.head.appendChild(script);
        });
      }
    }
    await this._raceWhenDefined(tag, 15000);
    return Boolean(customElements.get(tag));
  }

  _settingsStatus(message) {
    const settingsHost = this._root && this._root.querySelector(".fz-settings-host");
    if (!settingsHost) return;
    let el = settingsHost.querySelector(".fz-settings-status");
    if (!message) {
      if (el) el.remove();
      return;
    }
    if (!el) {
      el = document.createElement("div");
      el.className = "fz-settings-status";
      settingsHost.prepend(el);
    }
    el.textContent = message;
  }

  async _mountHomeChild() {
    if (this._children.home || !this._root) return;
    const homeHost = this._root.querySelector(".fz-home-host");
    if (!homeHost) return;

    homeHost.querySelector(".fz-page-loader")?.remove();
    const home = document.createElement("flair-zoning-home-card");
    home.setConfig({
      zones: this._zones,
      rooms: this._rooms,
      navigation_mode: "internal",
      entry_id: this._entryId,
    });
    home.addEventListener("flair-room-selected", (ev) => {
      const room = ev.detail && ev.detail.room;
      if (!room) return;
      this._selectedRoom = room;
      this._screen = "room";
      void this._mountRoomCards(room);
      this._updateScreens();
    });
    home.addEventListener("flair-rooms-reordered", (ev) => {
      const rooms = ev.detail && ev.detail.rooms;
      const ids = ev.detail && ev.detail.room_ids;
      if (Array.isArray(rooms)) this._rooms = rooms;
      if (Array.isArray(ids)) this._roomsOrder = ids;
    });
    home.addEventListener("flair-navigate-tab", (ev) => {
      const tab = ev.detail && ev.detail.tab;
      if (!tab) return;
      this._screen = tab;
      this._updateScreens();
    });
    home.addEventListener("hass-more-info", (ev) => {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          bubbles: true,
          composed: true,
          detail: ev.detail,
        })
      );
    });
    this._children.home = home;
    homeHost.appendChild(home);
    if (this._hass) home.hass = this._hass;
  }

  async _mountSecondaryChildren() {
    if (!this._root) return;
    try {
      await this._refreshMeta();
      this._syncChildConfigs();
    } catch (err) {
      console.error("Flair Zoning meta refresh failed", err);
    }
    void this._mountSettingsChild();
    void this._mountScheduleChild();
    void this._mountChartsTab();
  }

  _settingsHost() {
    return this._root && this._root.querySelector(".fz-settings-host");
  }

  _showSettingsLoader(settingsHost) {
    if (!settingsHost) return;
    this._settingsStatus("");
    settingsHost.querySelector(".fz-settings-error")?.remove();
    if (settingsHost.querySelector(".fz-settings-loader")) return;
    const loader = document.createElement("div");
    loader.className = "fz-settings-loader";
    loader.innerHTML =
      '<div class="fz-settings-spinner" role="status" aria-live="polite"></div><p>Loading settings…</p>';
    settingsHost.appendChild(loader);
  }

  _hideSettingsLoader(settingsHost) {
    if (!settingsHost) return;
    settingsHost.querySelector(".fz-settings-loader")?.remove();
    this._settingsStatus("");
  }

  _showSettingsError(settingsHost, message) {
    if (!settingsHost) return;
    this._hideSettingsLoader(settingsHost);
    let el = settingsHost.querySelector(".fz-settings-error");
    if (!el) {
      el = document.createElement("div");
      el.className = "fz-settings-error fz-settings-status";
      settingsHost.appendChild(el);
    }
    el.textContent = message;
  }

  async _injectGlobalSettingsScript() {
    const tag = "flair-zoning-global-settings-card";
    const src = "/flair_zoning_files/flair-zoning-global-settings-card.js";
    const ensure = window.__flairZoningEnsureScript;
    if (typeof ensure === "function") {
      await Promise.race([
        ensure(tag, src),
        new Promise((resolve) => window.setTimeout(resolve, 6000)),
      ]);
      return;
    }
    const version =
      window.__FLAIR_ZONING_CORE_VERSION || FLAIR_ZONING_APP_CARD_BUILD;
    const url = `${src}?v=${version}`;
    if (document.querySelector(`script[src="${url}"]`)) return;
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = url;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error(`Failed to load ${url}`));
      document.head.appendChild(script);
    });
  }

  async _ensureGlobalSettingsDefined() {
    const tag = "flair-zoning-global-settings-card";
    this._defineGlobalSettingsCard();
    if (customElements.get(tag)) return true;
    await this._injectGlobalSettingsScript();
    this._defineGlobalSettingsCard();
    if (customElements.get(tag)) return true;
    await this._raceWhenDefined(tag, 6000);
    this._defineGlobalSettingsCard();
    return Boolean(customElements.get(tag));
  }

  _mountGlobalSettingsInto(settingsHost) {
    const tag = "flair-zoning-global-settings-card";
    this._hideSettingsLoader(settingsHost);
    settingsHost.querySelector(".fz-settings-error")?.remove();
    settingsHost.querySelector(tag)?.remove();

    const settings = document.createElement(tag);
    settings.setConfig({
      title: "Global options",
      entry_id: this._entryId,
    });
    this._children.settings = settings;
    settingsHost.prepend(settings);
    if (this._hass) settings.hass = this._hass;

    if (!settingsHost.querySelector(".fz-build-note")) {
      const buildNote = document.createElement("div");
      buildNote.className = "fz-build-note";
      buildNote.textContent = `Flair Zoning UI ${FLAIR_ZONING_APP_CARD_BUILD}`;
      buildNote.style.cssText =
        "opacity:0.55;font-size:0.75rem;text-align:center;padding:12px 8px 4px;";
      settingsHost.appendChild(buildNote);
    }
  }

  async _mountSettingsChild() {
    if (this._settingsMountPromise) return this._settingsMountPromise;
    this._settingsMountPromise = this._doMountSettingsChild().finally(() => {
      this._settingsMountPromise = null;
    });
    return this._settingsMountPromise;
  }

  _defineGlobalSettingsCard() {
    const tag = "flair-zoning-global-settings-card";
    if (customElements.get(tag)) return true;
    const CardClass = window.FlairZoningGlobalSettingsCard;
    if (!CardClass) return false;
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.registerCard === "function") {
      ui.registerCard(tag, CardClass, FLAIR_ZONING_APP_CARD_BUILD);
    } else {
      customElements.define(tag, CardClass);
    }
    return Boolean(customElements.get(tag));
  }

  async _doMountSettingsChild() {
    if (!this._root) return;
    const settingsHost = this._settingsHost();
    if (!settingsHost) return;

    const tag = "flair-zoning-global-settings-card";
    const existing = settingsHost.querySelector(tag);
    if (existing?.shadowRoot) {
      this._children.settings = existing;
      this._hideSettingsLoader(settingsHost);
      if (this._hass) existing.hass = this._hass;
      return;
    }

    if (
      this._children.settings?.isConnected &&
      this._children.settings.shadowRoot
    ) {
      this._hideSettingsLoader(settingsHost);
      if (this._hass) this._children.settings.hass = this._hass;
      return;
    }

    this._children.settings = null;
    if (existing) existing.remove();

    this._showSettingsLoader(settingsHost);

    try {
      const ready = await Promise.race([
        this._ensureGlobalSettingsDefined(),
        new Promise((resolve) => window.setTimeout(() => resolve(false), 12000)),
      ]);
      if (!ready) {
        this._showSettingsError(
          settingsHost,
          "Settings failed to load. Hard refresh (Ctrl+Shift+F5), then reload the Flair Zoning integration."
        );
        return;
      }
      this._mountGlobalSettingsInto(settingsHost);
    } catch (err) {
      console.error("Flair Zoning settings mount failed", err);
      this._showSettingsError(
        settingsHost,
        "Settings failed to load. Hard refresh (Ctrl+Shift+F5)."
      );
    }
  }

  async _mountScheduleChild() {
    if (this._children.schedule || !this._root) return;
    await this._raceWhenDefined("flair-zoning-schedule-card", 8000);
    if (this._children.schedule || !this._root) return;
    const scheduleHost = this._root.querySelector(".fz-schedule-host");
    if (!scheduleHost) return;
    try {
      const schedule = document.createElement("flair-zoning-schedule-card");
      schedule.setConfig({
        title: "Schedule",
        rooms: this._rooms,
        zones: this._zones,
        entry_id: this._entryId,
      });
      this._children.schedule = schedule;
      scheduleHost.appendChild(schedule);
      if (this._hass) schedule.hass = this._hass;
    } catch (err) {
      console.error("Flair Zoning schedule mount failed", err);
    }
  }

  _zoneRuntimeChartEntities(zone) {
    const status = (zone.entities && zone.entities.status) || [];
    const order = ["heating", "cooling", "fan", "eco", "idle"];
    return status
      .filter((id) => id && id.includes("_runtime_"))
      .sort((a, b) => {
        const modeA = order.find((mode) => a.includes(`_runtime_${mode}`)) || "";
        const modeB = order.find((mode) => b.includes(`_runtime_${mode}`)) || "";
        return order.indexOf(modeA) - order.indexOf(modeB);
      })
      .map((entityId) => {
        const mode = order.find((item) => entityId.includes(`_runtime_${item}`));
        return {
          entity: entityId,
          name: mode ? mode.charAt(0).toUpperCase() + mode.slice(1) : "Runtime",
          kind: "runtime",
        };
      });
  }

  _ensureChartRangeDefaults() {
    if (!this._chartsRanges) this._chartsRanges = {};
    if (!this._chartsCompare) this._chartsCompare = {};
    for (const zone of this._zones || []) {
      const key = `runtime-${zone.zone_id}`;
      if (!this._chartsRanges[key]) this._chartsRanges[key] = "day";
      if (!this._chartsCompare[key]) this._chartsCompare[key] = "off";
    }
  }

  _hasRuntimeChartEntities() {
    return (this._zones || []).some(
      (zone) => this._zoneRuntimeChartEntities(zone).length > 0
    );
  }

  _chartsIntroElement() {
    const el = document.createElement("div");
    el.className = "fz-charts-intro";
    el.innerHTML =
      "<h3>HVAC runtime</h3>" +
      "<p>Charts use Home Assistant Recorder history (about 10 days by default). Flair Zoning records daily runtime going forward. Use <strong>Sync from Recorder</strong> once to backfill from whatever HA still has.</p>" +
      "<p>To keep and chart longer history, raise <strong>Runtime retention (days)</strong> in Global settings and match HA Recorder <code>purge_keep_days</code>.</p>" +
      `<p class="fz-charts-build">UI ${FLAIR_ZONING_APP_CARD_BUILD}</p>`;

    const sync = document.createElement("div");
    sync.className = "fz-charts-sync";

    const syncBtn = document.createElement("button");
    syncBtn.type = "button";
    syncBtn.textContent = "Sync from Recorder";
    syncBtn.addEventListener("click", () => {
      void this._startHistorySync(syncBtn);
    });

    const status = document.createElement("div");
    status.className = "fz-charts-sync-status";
    status.textContent = "";

    sync.appendChild(syncBtn);
    sync.appendChild(status);
    el.appendChild(sync);

    this._chartsSyncStatusEl = status;
    this._chartsSyncButton = syncBtn;
    return el;
  }

  async _startHistorySync(button) {
    if (!this._hass) return;
    if (button) button.disabled = true;
    if (this._chartsSyncStatusEl) {
      this._chartsSyncStatusEl.textContent = "Starting history sync…";
    }
    try {
      const msg = {
        type: "flair_zoning/chart/history_sync_start",
      };
      if (this._entryId) msg.entry_id = this._entryId;
      await this._hass.callWS(msg);
      this._pollHistorySyncStatus();
    } catch (err) {
      if (this._chartsSyncStatusEl) {
        this._chartsSyncStatusEl.textContent =
          (err && err.message) || "History sync could not be started.";
      }
      if (button) button.disabled = false;
    }
  }

  _pollHistorySyncStatus() {
    if (this._historySyncPollTimer) {
      window.clearTimeout(this._historySyncPollTimer);
      this._historySyncPollTimer = null;
    }
    const poll = async () => {
      if (!this._hass) return;
      try {
        const msg = { type: "flair_zoning/chart/history_sync_status" };
        if (this._entryId) msg.entry_id = this._entryId;
        const status = await this._hass.callWS(msg);
        const text = status && status.message ? status.message : "";
        const progress =
          status && typeof status.progress === "number"
            ? ` (${status.progress}%)`
            : "";
        if (this._chartsSyncStatusEl) {
          this._chartsSyncStatusEl.textContent = `${text}${progress}`;
        }
        if (status && status.status === "running") {
          this._historySyncPollTimer = window.setTimeout(poll, 2000);
          return;
        }
        if (this._chartsSyncButton) this._chartsSyncButton.disabled = false;
        if (status && status.status === "done") {
          const graphsHost = this._root && this._root.querySelector(".fz-charts-graphs");
          if (graphsHost) {
            await this._renderChartsGraphs();
          }
        }
      } catch (err) {
        if (this._chartsSyncStatusEl) {
          this._chartsSyncStatusEl.textContent =
            (err && err.message) || "History sync status unavailable.";
        }
        if (this._chartsSyncButton) this._chartsSyncButton.disabled = false;
      }
    };
    void poll();
  }

  _chartsEmptyElement(message) {
    const el = document.createElement("div");
    el.className = "fz-charts-empty";
    const p = document.createElement("p");
    p.textContent = message;
    el.appendChild(p);
    return el;
  }

  async _ensureChartUi() {
    await Promise.race([
      customElements.whenDefined("flair-zoning-ui-helpers"),
      new Promise((resolve) => window.setTimeout(resolve, 2500)),
    ]);
    await Promise.race([
      customElements.whenDefined("flair-zoning-chart"),
      new Promise((resolve) => window.setTimeout(resolve, 2500)),
    ]);
  }

  _chartWatchEntities(entities) {
    const ids = new Set();
    for (const item of entities || []) {
      const entityId = item.entity || item.entity_id;
      if (entityId) ids.add(entityId);
    }
    for (const zone of this._zones || []) {
      if (zone.climate_entity_id) ids.add(zone.climate_entity_id);
      for (const entityId of (zone.entities && zone.entities.status) || []) {
        if (entityId && entityId.includes("_runtime_")) {
          ids.add(entityId);
        }
      }
    }
    return [...ids];
  }

  async _renderChartPanel(kind, title, entities) {
    const graphsHost =
      this._root && this._root.querySelector(".fz-charts-graphs");
    if (!graphsHost || !entities.length) return null;

    if (!this._chartsRanges) {
      this._chartsRanges = {};
    }
    if (!this._chartsCompare) {
      this._chartsCompare = {};
    }
    this._ensureChartRangeDefaults();

    let panel = graphsHost.querySelector(`[data-chart="${kind}"]`);
    if (!panel) {
      panel = document.createElement("div");
      panel.className = "fz-charts-panel";
      panel.setAttribute("data-chart", kind);
      graphsHost.appendChild(panel);
    }
    panel.replaceChildren();

    const rangeId = this._chartsRanges[kind] || "day";
    const compareId = this._chartsCompare[kind] || "off";

    const header = document.createElement("div");
    header.className = "fz-charts-panel-header";

    const heading = document.createElement("h3");
    heading.textContent = title;

    const controls = document.createElement("div");
    controls.className = "fz-charts-controls";

    const rangeWrap = document.createElement("div");
    rangeWrap.className = "fz-charts-range";
    const rangeLabel = document.createElement("label");
    rangeLabel.textContent = "Range";
    const rangeSelect = document.createElement("select");
    rangeSelect.setAttribute("aria-label", `${title} range`);
    for (const opt of FLAIR_ZONING_CHART_RANGES) {
      const option = document.createElement("option");
      option.value = opt.id;
      option.textContent = opt.label;
      option.selected = opt.id === rangeId;
      rangeSelect.appendChild(option);
    }
    rangeSelect.addEventListener("change", () => {
      this._chartsRanges[kind] = rangeSelect.value;
      void this._renderChartPanel(kind, title, entities);
    });

    const compareWrap = document.createElement("div");
    compareWrap.className = "fz-charts-range";
    const compareLabel = document.createElement("label");
    compareLabel.textContent = "Compare";
    const compareSelect = document.createElement("select");
    compareSelect.setAttribute("aria-label", `${title} comparison`);
    for (const opt of FLAIR_ZONING_COMPARE_MODES) {
      const option = document.createElement("option");
      option.value = opt.id;
      option.textContent = opt.label;
      option.selected = opt.id === compareId;
      compareSelect.appendChild(option);
    }
    compareSelect.addEventListener("change", () => {
      this._chartsCompare[kind] = compareSelect.value;
      void this._renderChartPanel(kind, title, entities);
    });

    rangeWrap.appendChild(rangeLabel);
    rangeWrap.appendChild(rangeSelect);
    compareWrap.appendChild(compareLabel);
    compareWrap.appendChild(compareSelect);
    controls.appendChild(rangeWrap);
    controls.appendChild(compareWrap);
    header.appendChild(heading);
    header.appendChild(controls);

    const body = document.createElement("div");
    body.className = "fz-charts-panel-body";
    panel.appendChild(header);
    panel.appendChild(body);

    const chart = document.createElement("flair-zoning-chart");
    if (this._hass) chart.hass = this._hass;
    chart.setConfig({
      entry_id: this._entryId,
      range: rangeId,
      compare: compareId,
      entities,
      watch_entities: this._chartWatchEntities(entities),
    });
    body.appendChild(chart);
    return chart;
  }

  async _renderChartsGraphs() {
    const host = this._root && this._root.querySelector(".fz-charts-host");
    const graphsHost = host && host.querySelector(".fz-charts-graphs");
    if (!graphsHost) return;

    graphsHost.replaceChildren();
    this._ensureChartRangeDefaults();
    const chartCards = [];

    try {
      for (const zone of this._zones || []) {
        const entities = this._zoneRuntimeChartEntities(zone);
        if (!entities.length) continue;
        const kind = `runtime-${zone.zone_id}`;
        const card = await this._renderChartPanel(
          kind,
          `${zone.name || zone.zone_id} runtime`,
          entities
        );
        if (card) chartCards.push(card);
      }
    } catch (_err) {
      graphsHost.appendChild(
        this._chartsEmptyElement(
          "History graphs could not load. Try refreshing the page."
        )
      );
    }

    if (!this._hasRuntimeChartEntities() && (this._zones || []).length) {
      graphsHost.appendChild(
        this._chartsEmptyElement(
          "History graphs will appear once chart sensors are registered. Try reloading the Flair Zoning integration."
        )
      );
    }

    this._children.charts = chartCards;
  }

  async _mountChartsTab() {
    if (!this._root || this._chartsMounted) return;
    const host = this._root.querySelector(".fz-charts-host");
    if (!host) return;

    try {
      await this._ensureChartUi();

      host.replaceChildren();
      host.appendChild(this._chartsIntroElement());

      const graphsHost = document.createElement("div");
      graphsHost.className = "fz-charts-graphs";
      host.appendChild(graphsHost);

      await this._renderChartsGraphs();

      this._chartsMounted = true;
    } catch (err) {
      console.error("Flair Zoning charts mount failed", err);
      if (!host.childElementCount) {
        host.appendChild(
          this._chartsEmptyElement("Charts could not load. Try refreshing the page.")
        );
      }
    }
  }

  _clearRoomCards() {
    this.querySelectorAll('[slot="room"]').forEach((el) => el.remove());
    this._roomCardEls = [];
  }

  async _refreshMeta() {
    if (!this._hass) return;
    try {
      const msg = { type: "flair_zoning/lovelace/config" };
      if (this._entryId) msg.entry_id = this._entryId;
      const meta = await this._hass.callWS(msg);
      if (Array.isArray(meta.zones)) this._zones = meta.zones;
      if (Array.isArray(meta.rooms)) {
        this._rooms = meta.rooms;
        const indexes = meta.rooms.map((room) => Number(room.sort_index) || 0);
        const saved = indexes.some((value) => value !== 0) || new Set(indexes).size > 1;
        if (saved) {
          this._roomsOrder = meta.rooms
            .slice()
            .sort((a, b) => (Number(a.sort_index) || 0) - (Number(b.sort_index) || 0))
            .map((room) => room.room_id);
        }
      }
      if (this._entryId && meta.entry_id) this._entryId = meta.entry_id;
    } catch (_err) {
      // keep strategy-provided rooms
    }
  }

  _freshRoom(room) {
    if (!this._hass || !room) return room;
    const cached =
      this._rooms.find((item) => item.room_id === room.room_id) || room;
    void this._refreshMeta().then(() => {
      this._syncChildConfigs();
      if (
        this._screen !== "room" ||
        this._selectedRoom?.room_id !== room.room_id ||
        this._hasRoomAdvancedPanel()
      ) {
        return;
      }
      const ui = window.FlairZoningUi;
      const fresh =
        this._rooms.find((item) => item.room_id === room.room_id) || room;
      this._mountRoomAdvancedPanels(fresh, ui, {
        zones: this._zones,
        rooms: this._rooms,
      });
    });
    return cached;
  }

  _ventItems(room) {
    const build = window.FlairZoningRoomCards;
    if (build && typeof build.ventItems === "function") {
      return build.ventItems(room, this._hass) || [];
    }
    const coverFromSelect = (entityId) => {
      const id = String(entityId || "");
      const match = id.match(/^select\.flair_zoning_vent_(.+)_obstruction_state$/);
      if (match) return `cover.${match[1]}`;
      const override = id.match(/^select\.flair_zoning_vent_(.+)_position_override$/);
      if (override) return `cover.${override[1]}`;
      return "";
    };
    const seen = new Set();
    const items = [];
    const add = (coverId, name) => {
      if (!coverId || !coverId.startsWith("cover.") || seen.has(coverId)) return;
      seen.add(coverId);
      items.push({ cover_entity_id: coverId, entity: coverId, name: name || "Vent" });
    };
    (room.vent_items || []).forEach((item, index) => {
      add(
        item.cover_entity_id || item.entity || coverFromSelect((item.controls || [])[0]),
        item.name || `Vent ${index + 1}`
      );
    });
    for (const coverId of room.entities?.vent_covers || []) add(coverId);
    for (const controlId of room.entities?.vents || []) add(coverFromSelect(controlId));
    return items;
  }

  _isVentLovelaceConfig(config) {
    const type = String((config && config.type) || "");
    if (type === "custom:flair-zoning-vent-slider-card") return true;
    if (type === "custom:flair-zoning-vent-control") return true;
    const content = String((config && config.content) || "");
    return type === "markdown" && content.includes("### Vents");
  }

  _ventRows(room) {
    const ui = window.FlairZoningUi;
    const sliders = this._ventItems(room);
    return sliders.map((slider) => {
      const controls =
        ui && typeof ui.resolveVentControls === "function"
          ? ui.resolveVentControls(room, slider)
          : slider.controls || [];
      return {
        ...slider,
        controls,
      };
    });
  }

  _refreshVentOverrides(wrap, room) {
    const ui = window.FlairZoningUi;
    if (!ui || !this._hass || !wrap || !room) return;
    if (typeof ui.mountVentOverrideColumn !== "function") return;
    wrap._fzAdvancedRefs = wrap._fzAdvancedRefs || {};
    for (const row of wrap.querySelectorAll(".fz-vent-row")) {
      const vent = row._fzVentData;
      const host = row.querySelector(".fz-vent-overrides-col");
      if (!vent || !host) continue;
      const refs = ui.mountVentOverrideColumn(host, vent, this._hass, room);
      Object.assign(wrap._fzAdvancedRefs, refs);
    }
  }

  _createVentsPanel(room) {
    const ui = window.FlairZoningUi;
    const vents = this._ventRows(room);
    const wrap = document.createElement("div");
    wrap.slot = "room";
    wrap.className = "fz-vents";
    const style = document.createElement("style");
    style.textContent = `
      .fz-vents { width: 100%; box-sizing: border-box; }
      .fz-vents-list {
        display: flex;
        flex-direction: row;
        flex-wrap: wrap;
        justify-content: center;
        align-items: flex-start;
        gap: 24px 32px;
        width: 100%;
      }
      .fz-vent-row {
        width: fit-content;
        max-width: 100%;
      }
      .fz-vent-row-main {
        display: flex;
        flex-direction: row;
        align-items: stretch;
        gap: 20px;
        width: fit-content;
        max-width: 100%;
      }
      .fz-vent-row-main flair-zoning-vent-control {
        flex: 0 0 auto;
        width: auto !important;
        max-width: none;
      }
      .fz-vent-overrides-col {
        display: flex;
        flex-direction: column;
        justify-content: center;
        gap: 10px;
        flex: 0 0 auto;
        width: auto;
        min-width: 140px;
        max-width: 220px;
      }
      .fz-vent-overrides-hint {
        margin: 10px 8px 0;
        font-size: 0.82rem;
        line-height: 1.45;
        opacity: 0.75;
        text-align: center;
      }
    `;
    wrap.appendChild(style);

    if (ui && typeof ui.ensureCompactSettingsHostStyles === "function") {
      ui.ensureCompactSettingsHostStyles(wrap);
    }

    const list = document.createElement("div");
    list.className = "fz-vents-list";
    wrap._fzRoomId = room?.room_id || "";
    wrap._fzAdvancedRefs = {};

    for (const vent of vents) {
      const row = document.createElement("div");
      row.className = "fz-vent-row";
      row._fzVentData = vent;
      const main = document.createElement("div");
      main.className = "fz-vent-row-main";
      main.appendChild(this._createVentControl(vent));

      const overridesHost = document.createElement("div");
      overridesHost.className = "fz-vent-overrides-col";
      if (ui && typeof ui.mountVentOverrideColumn === "function" && this._hass) {
        const refs = ui.mountVentOverrideColumn(
          overridesHost,
          vent,
          this._hass,
          room
        );
        Object.assign(wrap._fzAdvancedRefs, refs);
      }
      main.appendChild(overridesHost);
      row.appendChild(main);
      list.appendChild(row);
    }
    wrap.appendChild(list);

    const hasOverrides = vents.some(
      (vent) =>
        ui &&
        typeof ui.resolveVentControls === "function" &&
        ui.resolveVentControls(room, vent).length
    );
    if (hasOverrides && ui && typeof ui.ventOverrideHint === "function") {
      const hint = document.createElement("p");
      hint.className = "fz-vent-overrides-hint";
      hint.textContent = ui.ventOverrideHint();
      wrap.appendChild(hint);
    }

    return wrap;
  }

  _createVentControl(vent) {
    const el = document.createElement("flair-zoning-vent-control");
    el.setConfig({
      entity: vent.cover_entity_id || vent.entity,
      name: vent.name || "Vent",
    });
    return el;
  }

  _isRoomActiveConfig(config) {
    const name = String((config && config.name) || "").toLowerCase();
    const entity = String((config && config.entity) || "");
    return (
      name === "room active" ||
      (entity.includes("_active") &&
        String((config && config.button_type) || "") === "switch")
    );
  }

  async _mountRoomCards(room) {
    const ui = window.FlairZoningUi;
    const build = window.FlairZoningRoomCards;
    const title = this._root && this._root.querySelector("#fzRoomTitle");
    if (!ui || !build || !room) return;

    this._showRoomLoader();
    try {
      const fresh = this._freshRoom(room);
      if (title) title.textContent = fresh.name || room.name || "Room";
      this._clearRoomCards();

      const hasTemp =
        typeof ui.roomHasTemperature === "function"
          ? ui.roomHasTemperature(this._hass, fresh)
          : true;
      const meta = { zones: this._zones, rooms: this._rooms };
      const configs = build.configs(fresh, meta);
      const before = [];
      for (const config of configs) {
        if (this._isVentLovelaceConfig(config)) continue;
        const type = String((config && config.type) || "");
        if (type === "custom:flair-zoning-compact-settings-card") continue;
        if (!hasTemp && type === "thermostat") continue;
        before.push(config);
      }

      const mount = async (config) => {
        try {
          const el = await this._createRoomCard(config, ui);
          if (!el) return;
          el.slot = "room";
          this.appendChild(el);
          this._roomCardEls.push(el);
          if (this._hass) el.hass = this._hass;
        } catch (_err) {
          // skip broken card configs
        }
      };

      for (const config of before) await mount(config);

      const vents = this._ventRows(fresh);
      if (vents.length) {
        const panel = this._createVentsPanel(fresh);
        this.appendChild(panel);
        this._roomCardEls.push(panel);
        panel.querySelectorAll("flair-zoning-vent-control").forEach((el) => {
          this._roomCardEls.push(el);
          if (this._hass) el.hass = this._hass;
        });
        this._refreshVentOverrides(panel, fresh);
      }

      this._hideRoomLoader();
      this._mountRoomAdvancedPanels(fresh, ui, meta);
    } finally {
      this._hideRoomLoader();
    }
  }

  async _createRoomCard(config, ui) {
    const type = String((config && config.type) || "");
    if (type.startsWith("custom:flair-zoning-")) {
      const tag = type.slice("custom:".length);
      if (!customElements.get(tag)) {
        if (tag === "flair-zoning-compact-settings-card") {
          if (!this._defineCompactSettingsCard()) {
            await this._preloadCompactSettings();
          }
        } else {
          await Promise.race([
            customElements.whenDefined(tag),
            new Promise((resolve) => window.setTimeout(resolve, 2000)),
          ]);
        }
      }
      if (!customElements.get(tag)) return null;
      const el = document.createElement(tag);
      if (typeof el.setConfig === "function") el.setConfig(config);
      return el;
    }
    return ui.createCardElement(config);
  }

  _syncRoomCards() {
    if (!this._hass) return;
    const ui = window.FlairZoningUi;
    for (const el of this._roomCardEls) {
      if (el.classList && el.classList.contains("fz-room-compact-settings-host")) {
        if (ui && typeof ui.syncAdvancedPanel === "function") {
          ui.syncAdvancedPanel(el, this._hass);
        }
        continue;
      }
      if (el.classList && el.classList.contains("fz-vents")) {
        const room =
          this._rooms.find((item) => item.room_id === el._fzRoomId) ||
          this._selectedRoom;
        if (room && !el.querySelector(".fz-vent-overrides-col .fz-zone-field")) {
          this._refreshVentOverrides(el, room);
        }
        if (ui && typeof ui.syncAdvancedPanel === "function" && el._fzAdvancedRefs) {
          ui.syncAdvancedPanel(el, this._hass);
        }
        el.querySelectorAll("flair-zoning-vent-control").forEach((ventEl) => {
          ventEl.hass = this._hass;
        });
        continue;
      }
      el.hass = this._hass;
    }
  }

  _syncChildren() {
    if (!this._hass) return;
    Object.values(this._children).forEach((child) => {
      if (!child) return;
      if (Array.isArray(child)) {
        child.forEach((item) => {
          if (item) item.hass = this._hass;
        });
        return;
      }
      child.hass = this._hass;
    });
    if (this._screen === "settings") {
      const settingsHost = this._settingsHost();
      const hasCard = settingsHost?.querySelector(
        "flair-zoning-global-settings-card"
      )?.shadowRoot;
      if (!hasCard && !this._settingsMountPromise) {
        void this._mountSettingsChild();
      }
    }
  }

  _updateScreens() {
    if (!this._root) return;
    this._root.querySelectorAll(".fz-screen").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-screen") === this._screen);
    });
    this._root.querySelectorAll(".fz-tab").forEach((el) => {
      const tab = el.getAttribute("data-tab");
      const active =
        tab === this._screen || (tab === "home" && this._screen === "room");
      el.classList.toggle("active", active);
    });
  }
}

customElements.define("flair-zoning-app-card", FlairZoningAppCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "custom:flair-zoning-app-card")) {
  window.customCards.push({
    type: "custom:flair-zoning-app-card",
    name: "Flair Zoning App",
    description: "Flair-style mobile-friendly zoning UI",
    preview: false,
  });
}
