/**
 * Flair Zoning room detail — Flair-style thermostat shell with embedded HACS cards.
 */
class FlairZoningRoomCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._room = this._config.room || {};
    this._zones = Array.isArray(this._config.zones) ? this._config.zones : [];
    this._dashboardPath = this._config.dashboard_path || "flair-zoning";
    this._navigationMode = this._config.navigation_mode || "router";
    this._embeddedInApp = Boolean(this._config.embedded);
    this._advancedOpen = false;
    this._pendingSetPoint = null;
    this._embedded = {};
    this._ventRefs = [];
    this._ventSig = "";
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._renderShell();
      this._bindShellEvents();
      if (window.FlairZoningVentControl) {
        void window.FlairZoningVentControl.ensureCoverUi();
      }
    }
    this._renderThermostat();
    this._renderActiveToggle();
    this._renderVents();
    this._updateHeader();
    this._updateOverrideRow();
    if (this._advancedOpen) {
      this._renderAdvancedControls();
    }
    this._syncEmbeddedCards();
  }

  getCardSize() {
    return 10;
  }

  _ui() {
    return window.FlairZoningUi;
  }

  _entities() {
    return this._room.entities || {};
  }

  _zone() {
    return this._zones.find((z) => z.zone_id === this._room.zone_id) || null;
  }

  _syncEmbeddedCards() {
    const ui = this._ui();
    Object.entries(this._embedded).forEach(([key, entry]) => {
      if (key === "advanced" && entry?.host && ui?.syncAdvancedPanel) {
        ui.syncAdvancedPanel(entry.host, this._hass);
        return;
      }
      if (entry?.el && this._hass) {
        entry.el.hass = this._hass;
      }
    });
    this._syncVentPanels();
  }

  _syncVentPanels() {
    const ui = this._ui();
    for (const ref of this._ventRefs || []) {
      if (ref.el && this._hass) ref.el.hass = this._hass;
      if (ref.host && ui?.syncAdvancedPanel) {
        ui.syncAdvancedPanel(ref.host, this._hass);
      }
    }
  }

  async _ensureCompactSettings() {
    if (customElements.get("flair-zoning-compact-settings-card")) return true;
    const ensure = window.__flairZoningEnsureScript;
    const version =
      window.__FLAIR_ZONING_CORE_VERSION ||
      window.__FLAIR_ZONING_LOADER_VERSION ||
      "0.3.154";
    const src = `/flair_zoning_files/flair-zoning-compact-settings-card.js?v=${version}`;
    if (typeof ensure === "function") {
      await ensure("flair-zoning-compact-settings-card", src.split("?")[0]);
    } else if (!document.querySelector(`script[src^="${src.split("?")[0]}"]`)) {
      await new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = src;
        script.onload = resolve;
        script.onerror = () => reject(new Error(`Failed to load ${src}`));
        document.head.appendChild(script);
      });
    }
    await Promise.race([
      customElements.whenDefined("flair-zoning-compact-settings-card"),
      new Promise((resolve) => window.setTimeout(resolve, 15000)),
    ]);
    return Boolean(customElements.get("flair-zoning-compact-settings-card"));
  }

  async _ensureCard(key, host, config) {
    const ui = this._ui();
    if (!ui || !host || !config) return null;
    const sig = JSON.stringify(config);
    const existing = this._embedded[key];
    if (existing?.sig === sig && existing.el) {
      if (!host.contains(existing.el)) {
        host.innerHTML = "";
        host.appendChild(existing.el);
      }
      return existing.el;
    }
    host.innerHTML = "";
    try {
      const el = await ui.createCardElement(config);
      this._embedded[key] = { sig, el, host };
      host.appendChild(el);
      if (this._hass) el.hass = this._hass;
      return el;
    } catch (_err) {
      return null;
    }
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host {
          display: block; width: 100%; max-width: none; margin: 0;
          font-family: var(--ha-font-family-body, Roboto, sans-serif);
        }
        .card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 0 0 16px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
          box-sizing: border-box;
        }
        @media (min-width: 1200px) {
          .card { padding-bottom: 20px; }
          .thermostat { margin: 8px 48px 16px; padding: 24px 24px 16px; max-width: 720px; margin-left: auto; margin-right: auto; }
          .active-wrap, .section, .advanced-btn, .advanced-panel { margin-left: 48px; margin-right: 48px; }
          .advanced-btn { width: calc(100% - 96px); }
          .comfort-grid { grid-template-columns: repeat(3, minmax(160px, 1fr)); max-width: 720px; margin-left: auto; margin-right: auto; }
        }
        .topbar { display: flex; align-items: center; gap: 8px; padding: 12px 16px 0; }
        @media (min-width: 1200px) { .topbar { padding: 16px 32px 0; } }
        .back { border: none; background: none; cursor: pointer; font-size: 1.4rem; opacity: 0.7; color: inherit; }
        .title { margin: 0; font-size: 1.2rem; font-weight: 600; flex: 1; }
        .zone-tag { font-size: 0.75rem; opacity: 0.65; padding: 8px 16px 0; }
        @media (min-width: 1200px) { .zone-tag { padding: 8px 32px 0; } }
        .thermostat {
          margin: 8px 16px 16px; padding: 20px 16px 16px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          border-radius: 16px; text-align: center;
        }
        .setpoint-big { font-size: 3rem; font-weight: 700; line-height: 1; margin: 0; }
        @media (min-width: 1200px) { .setpoint-big { font-size: 3.5rem; } }
        .setpoint-label { font-size: 0.8rem; opacity: 0.65; margin: 4px 0 12px; }
        .readouts { display: flex; justify-content: center; gap: 20px; font-size: 0.9rem; opacity: 0.8; margin-bottom: 14px; }
        .set-slider { width: 100%; margin: 8px 0 16px; accent-color: var(--primary-color, #03a9f4); }
        .comfort-grid {
          display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px;
          margin-top: 4px;
        }
        @media (max-width: 640px) {
          .comfort-grid { grid-template-columns: 1fr; }
        }
        .comfort-slot { min-height: 72px; }
        .comfort-slot ha-card, .comfort-slot :host { --ha-card-box-shadow: none; }
        .active-wrap {
          margin: 0 16px 16px; padding: 0;
          border: none; border-radius: 12px;
        }
        .active-host { min-height: 56px; }
        .override-row {
          display: flex; align-items: center; justify-content: space-between;
          gap: 10px; margin: 0 16px 10px; flex-wrap: wrap;
        }
        .override-badge {
          display: inline-flex; align-items: center;
          font-size: 0.78rem; font-weight: 600; padding: 6px 10px;
          border-radius: 999px;
          background: color-mix(in srgb, var(--warning-color, #ff9800) 18%, transparent);
          border: 1px solid color-mix(in srgb, var(--warning-color, #ff9800) 45%, transparent);
        }
        .return-auto-btn {
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: inherit; border-radius: 999px; font-size: 0.82rem;
          font-weight: 600; padding: 8px 14px; cursor: pointer;
        }
        .return-auto-btn:hover {
          background: var(--primary-color, #03a9f4);
          color: var(--text-primary-color, #fff);
          border-color: transparent;
        }
        .active-reason { font-size: 0.85rem; opacity: 0.72; margin-top: 6px; padding: 0 4px; }
        .section { padding: 0 16px 12px; }
        .section h3 {
          margin: 0 0 10px; font-size: 0.75rem; text-transform: uppercase;
          letter-spacing: 0.06em; opacity: 0.65;
        }
        .vent-card {
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          border-radius: 12px; padding: 8px 8px 4px; margin-bottom: 10px;
        }
        #ventCards {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 8px;
        }
        .vent-slider-host { min-height: 0; }
        .vent-settings-host { margin-top: 4px; }
        .fz-vent-settings-grid {
          display: grid;
          gap: 8px;
        }
        .fz-vent-settings-grid .fz-zone-field {
          display: flex;
          flex-direction: column;
          gap: 6px;
          font-size: 0.82rem;
        }
        .fz-vent-settings-grid .fz-zone-field-title { font-weight: 500; opacity: 0.95; }
        .fz-vent-settings-grid .fz-zone-input {
          font: inherit;
          padding: 6px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, #ccc);
          color: var(--primary-text-color, #111);
          width: 100%;
          box-sizing: border-box;
          background: var(--primary-background-color, #fff);
        }
        .vent-cover-host { min-height: 64px; }
        .vent-controls-host { display: grid; gap: 8px; margin-top: 4px; }
        .vent-control-slot { min-height: 56px; }
        .advanced-btn {
          display: flex; align-items: center; justify-content: space-between;
          width: calc(100% - 32px); margin: 0 16px 12px; padding: 14px 16px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          border-radius: 12px; background: var(--secondary-background-color, rgba(255,255,255,0.04));
          color: inherit; font: inherit; font-weight: 600; cursor: pointer;
        }
        .advanced-btn .chev { opacity: 0.55; transition: transform 0.15s ease; }
        .advanced-btn.open .chev { transform: rotate(90deg); }
        .advanced-panel {
          display: none; margin: 0 16px 8px;
        }
        .advanced-panel.open { display: block; }
        .advanced-host { min-height: 48px; }
        .topbar.hidden { display: none; }
        .fz-compact-section {
          margin-top: 8px;
          border-top: 1px solid var(--divider-color, rgba(255, 255, 255, 0.08));
          padding-top: 8px;
        }
        .fz-compact-section:first-child { border-top: none; padding-top: 0; margin-top: 0; }
        .fz-compact-section summary {
          cursor: pointer;
          font-weight: 600;
          padding: 8px 0;
          list-style: none;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .fz-compact-section summary::-webkit-details-marker { display: none; }
        .fz-compact-section summary .chev {
          opacity: 0.55;
          transition: transform 0.15s ease;
        }
        .fz-compact-section[open] summary .chev { transform: rotate(90deg); }
        .fz-zone-advanced-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
          gap: 12px;
          margin: 0 0 12px;
        }
        .fz-advanced-section-hint {
          font-size: 0.82rem;
          line-height: 1.45;
          opacity: 0.75;
          margin: 0 0 10px;
        }
      </style>
      <div class="card">
        <div class="topbar ${this._embeddedInApp ? "hidden" : ""}">
          <button class="back" id="back" title="Back to home">‹</button>
          <h2 class="title">${this._room.name || "Room"}</h2>
        </div>
        <div class="zone-tag" id="zoneTag"></div>
        <div class="thermostat" id="thermostat"></div>
        <div class="override-row" id="overrideRow" hidden>
          <span class="override-badge" id="overrideBadge">Override</span>
          <button type="button" class="return-auto-btn" id="returnAutoBtn">Return to auto</button>
        </div>
        <div class="active-wrap">
          <div class="active-host" id="activeHost"></div>
          <div class="active-reason" id="activeReason"></div>
        </div>
        <div class="section" id="ventsSection">
          <h3>Vents</h3>
          <div id="ventCards"></div>
        </div>
        <button class="advanced-btn" id="advancedBtn" type="button">
          <span>Advanced settings</span><span class="chev">›</span>
        </button>
        <div class="advanced-panel" id="advancedPanel">
          <div class="advanced-host" id="advancedHost"></div>
        </div>
      </div>
    `;
    this._root = root;
  }

  _bindShellEvents() {
    this._root.getElementById("back").addEventListener("click", () => {
      if (this._navigationMode === "internal") {
        this.dispatchEvent(
          new CustomEvent("flair-navigate-home", { bubbles: true, composed: true })
        );
        return;
      }
      window.history.pushState(null, "", `/lovelace/${this._dashboardPath}/home`);
      window.dispatchEvent(new Event("location-changed", { bubbles: true, composed: true }));
    });
    this._root.getElementById("advancedBtn").addEventListener("click", () => {
      this._advancedOpen = !this._advancedOpen;
      const btn = this._root.getElementById("advancedBtn");
      const panel = this._root.getElementById("advancedPanel");
      btn.classList.toggle("open", this._advancedOpen);
      panel.classList.toggle("open", this._advancedOpen);
      if (this._advancedOpen) {
        this._renderAdvancedControls();
      }
    });
    this._root.getElementById("returnAutoBtn").addEventListener("click", () => {
      const ui = this._ui();
      if (ui && this._hass) void ui.returnRoomToAuto(this._hass, this._room, this._config?.entry_id);
    });
  }

  _renderThermostat() {
    const ui = this._ui();
    const host = this._root.getElementById("thermostat");
    if (!ui || !this._hass || !host) return;

    if (!ui.roomHasTemperature(this._hass, this._room)) {
      host.innerHTML = `<div class="setpoint-label">No Temp Sensor</div>`;
      return;
    }

    const ids = ui.roomEntityIds(this._room);
    const unit = ui.tempUnit(this._hass, this._room);
    const bounds = ui.roomMinMax(this._hass, this._room);
    const setPoint =
      this._pendingSetPoint ?? ui.roomSetPoint(this._hass, this._room) ?? bounds.min;
    const temp = ui.roomTemperature(this._hass, this._room);
    const humidity = ui.roomHumidity(this._hass, this._room);
    const zone = this._zone();
    const modeLabel = this._modeLabel(zone?.hvac_mode);

    host.innerHTML = `
      <div class="setpoint-big">${Math.round(setPoint * 10) / 10}°</div>
      <div class="setpoint-label">Set point · ${modeLabel}</div>
      <div class="readouts">
        <span>Temp ${temp != null ? ui.formatTemp(temp, unit) : "—"}</span>
        <span>Humidity ${humidity != null ? `${Math.round(humidity)}%` : "—"}</span>
      </div>
      <input class="set-slider" id="setSlider" type="range"
        min="${bounds.min}" max="${bounds.max}" step="${bounds.step}" value="${setPoint}" />
      <div class="comfort-grid" id="comfortGrid"></div>
    `;

    const applySetPoint = async (value) => {
      const num = Number(value);
      if (Number.isNaN(num)) return;
      this._pendingSetPoint = num;
      await ui.ensureSetPointOverride(this._hass, this._room);
      if (ids.climate) await ui.setClimateTemperature(this._hass, ids.climate, num);
      if (ids.setPoint) await ui.setNumber(this._hass, ids.setPoint, num);
      this._pendingSetPoint = null;
      this._renderThermostat();
    };

    host.querySelector("#setSlider").addEventListener("change", (ev) => {
      applySetPoint(ev.target.value);
    });

    this._renderComfortFields();
  }

  async _renderComfortFields() {
    const ui = this._ui();
    const grid = this._root?.getElementById("comfortGrid");
    if (!ui || !this._hass || !grid) return;

    const ids = ui.roomEntityIds(this._room);
    const fields = [
      { key: "min", entity: ids.min, label: "Min" },
      { key: "max", entity: ids.max, label: "Max" },
      { key: "threshold", entity: ids.threshold, label: "Threshold" },
    ].filter((field) => field.entity);

    grid.innerHTML = fields
      .map(
        (field) =>
          `<div class="comfort-slot" data-comfort-key="${field.key}" data-entity="${field.entity}"></div>`
      )
      .join("");

    for (const field of fields) {
      const slot = grid.querySelector(`[data-comfort-key="${field.key}"]`);
      await this._ensureCard(`comfort-${field.key}`, slot, {
        type: "custom:numberbox-card",
        entity: field.entity,
        name: field.label,
      });
    }
  }

  async _renderActiveToggle() {
    const ui = this._ui();
    const host = this._root.getElementById("activeHost");
    if (!ui || !this._hass || !host) return;

    const ids = ui.roomEntityIds(this._room);
    if (!ids.active) {
      host.innerHTML = "";
      return;
    }

    await this._ensureCard("active", host, {
      type: "custom:bubble-card",
      card_type: "button",
      button_type: "switch",
      entity: ids.active,
      name: "Active",
      icon: "mdi:power",
    });
  }

  _renderVents() {
    const ui = this._ui();
    const host = this._root.getElementById("ventCards");
    const section = this._root.getElementById("ventsSection");
    if (!ui || !this._hass || !host) return;

    const vents = ui.ventStatuses(this._hass, this._room);
    section.hidden = vents.length === 0;
    const signature = vents
      .map(
        (vent) =>
          `${vent.cover_entity_id || ""}:${(vent.controls || []).join(",")}:${vent.name || ""}`
      )
      .join("|");

    if (this._ventSig === signature && host.querySelector("flair-zoning-vent-control")) {
      this._syncVentPanels();
      return;
    }
    this._ventSig = signature;
    this._ventRefs = [];

    host.innerHTML = vents
      .map(
        (vent, index) => `
          <div class="vent-card" data-vent-index="${index}">
            <div class="vent-slider-host" data-vent-slider="${index}"></div>
            <div class="vent-settings-host" data-vent-settings="${index}"></div>
          </div>
        `
      )
      .join("");

    for (let index = 0; index < vents.length; index += 1) {
      const vent = vents[index];
      const sliderHost = host.querySelector(`[data-vent-slider="${index}"]`);
      if (vent.cover_entity_id && sliderHost) {
        const el = document.createElement("flair-zoning-vent-control");
        el.setConfig({
          entity: vent.cover_entity_id,
          name: vent.name || `Vent ${index + 1}`,
        });
        sliderHost.appendChild(el);
        el.hass = this._hass;
        this._ventRefs.push({ el });
      }
      const settingsHost = host.querySelector(`[data-vent-settings="${index}"]`);
      if (
        settingsHost &&
        vent.controls?.length &&
        typeof ui.mountVentSettingsFields === "function"
      ) {
        ui.mountVentSettingsFields(settingsHost, vent.controls, this._hass, [vent]);
        this._ventRefs.push({ host: settingsHost });
      }
    }
  }

  _advancedEntityIds() {
    const ui = this._ui();
    if (ui && typeof ui.roomAdvancedEntityIds === "function") {
      return ui.roomAdvancedEntityIds(this._room);
    }
    const entities = this._entities();
    const ids = ui?.roomEntityIds(this._room) || {};
    return [
      ids.threshold,
      ids.inactiveThreshold,
      ...(entities.controls || []),
      ...(entities.fallbacks || []),
    ].filter(Boolean);
  }

  _ventAdvancedEntityIds() {
    const ids = [];
    for (const vent of this._room.vent_items || []) {
      for (const controlId of vent.controls || []) {
        if (controlId && !ids.includes(controlId)) ids.push(controlId);
      }
    }
    for (const id of this._entities().vents || []) {
      if (id && !ids.includes(id)) ids.push(id);
    }
    return ids;
  }

  async _renderAdvancedControls() {
    const host = this._root.getElementById("advancedHost");
    if (!host || !this._hass) return;

    const ui = this._ui();
    const sections =
      ui && typeof ui.roomAdvancedSections === "function"
        ? ui.roomAdvancedSections(this._room)
        : [];
    if (!sections.length) {
      host.innerHTML =
        '<div style="opacity:0.7;font-size:0.9rem;padding:8px 0;">No advanced settings for this room.</div>';
      return;
    }

    const ready = await this._ensureCompactSettings();
    if (ready) {
      let card = this._embedded.advanced?.el;
      const sig = JSON.stringify(sections);
      if (!card || this._embedded.advanced?.sig !== sig) {
        host.innerHTML = "";
        card = document.createElement("flair-zoning-compact-settings-card");
        card.setConfig({
          bare: true,
          sections,
          open: false,
          entry_id: this._config?.entry_id,
          room: this._room,
          room_id: this._room?.room_id,
        });
        host.appendChild(card);
        this._embedded.advanced = { sig, el: card, host };
      }
      card.hass = this._hass;
      return;
    }

    if (ui && typeof ui.mountCompactSettingsSections === "function") {
      ui.mountCompactSettingsSections(
        host,
        {
          bare: true,
          sections,
          open: false,
          entry_id: this._config?.entry_id,
          room: this._room,
          room_id: this._room?.room_id,
        },
        this._hass
      );
      this._embedded.advanced = { host };
      return;
    }

    host.innerHTML =
      '<div style="opacity:0.7;font-size:0.9rem;padding:8px 0;">Advanced settings failed to load.</div>';
  }

  _updateOverrideRow() {
    if (!this._root || !this._hass) return;
    const ui = this._ui();
    const row = this._root.getElementById("overrideRow");
    const badge = this._root.getElementById("overrideBadge");
    if (!ui || !row || !badge) return;
    const active = ui.roomUserOverrideActive(this._hass, this._room);
    row.hidden = !active;
    if (!active) return;
    badge.textContent = ui.roomUserOverrideSummary(this._hass, this._room);
    badge.title = badge.textContent;
  }

  _updateHeader() {
    if (!this._root || !this._hass) return;
    const zone = this._zone();
    this._root.getElementById("zoneTag").textContent = zone
      ? `${zone.name} zone · ${this._modeLabel(zone.hvac_mode)}`
      : "";

    const ui = this._ui();
    const reasonEntity = ui?.findEntity(this._entities().status, "active_reason");
    const reasonEl = this._root.getElementById("activeReason");
    if (!reasonEntity) {
      reasonEl.textContent = "";
      return;
    }
    const st = this._hass.states[reasonEntity];
    if (!st?.state || st.state === "unknown" || st.state === "unavailable") {
      reasonEl.textContent = "Room is inactive";
      return;
    }
    reasonEl.textContent = String(st.state)
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  _modeLabel(mode) {
    const map = {
      cool: "Cooling",
      heat: "Heating",
      heat_cool: "Auto",
      off: "Off",
      fan: "Fan",
      eco: "Eco",
    };
    return map[String(mode || "").toLowerCase()] || mode || "";
  }
}

customElements.define("flair-zoning-room-card", FlairZoningRoomCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "custom:flair-zoning-room-card")) {
  window.customCards.push({
    type: "custom:flair-zoning-room-card",
    name: "Flair Zoning Room",
    description: "Flair-style room detail with thermostat and vent controls",
    preview: false,
  });
}
