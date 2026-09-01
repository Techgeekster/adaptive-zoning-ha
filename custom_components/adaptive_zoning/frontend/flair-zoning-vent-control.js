/**
 * Instant vent position control — presets show immediately; HA cover UI loads in background.
 */
class FlairZoningVentControl extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entityId = this._config.entity || this._config.cover_entity_id || "";
    this._name = this._config.name || "Vent";
  }

  set hass(hass) {
    this._hass = hass;
    void this._ensure();
  }

  connectedCallback() {
    this.style.display = "block";
    this.style.width = "auto";
    this.style.maxWidth = "100%";
    this.style.minWidth = "0";
    void this._ensure();
  }

  async _ensure() {
    if (!this._hass || !this._entityId) return;
    if (!this._shell) this._renderShell();
    this._syncPresets();
    if (!this._native && !this._nativeLoading) {
      this._nativeLoading = true;
      void this._mountNative().finally(() => {
        this._nativeLoading = false;
      });
    } else if (this._native) {
      this._syncNative();
      this._hideNativeLabels();
    }
  }

  _renderShell() {
    this.innerHTML = "";
    const style = document.createElement("style");
    style.textContent = `
      :host {
        display: block;
        width: auto;
        max-width: 100%;
      }
      .fz-vent-layout {
        display: flex;
        flex-direction: row;
        align-items: stretch;
        gap: 20px;
        width: fit-content;
        max-width: 100%;
        padding: 8px 8px 12px;
        box-sizing: border-box;
      }
      .fz-vent-presets {
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        align-items: stretch;
        flex: 0 0 auto;
        min-width: 4.75rem;
        min-height: 120px;
        padding: 0;
        box-sizing: border-box;
      }
      .fz-vent-presets button {
        display: flex;
        align-items: center;
        justify-content: center;
        font: inherit;
        font-size: 0.82rem;
        font-weight: 600;
        padding: 10px 12px;
        border-radius: 999px;
        border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.14));
        background: var(--secondary-background-color, #2a2a2a);
        color: inherit;
        cursor: pointer;
        min-width: 4.75rem;
        white-space: nowrap;
        flex: 0 0 auto;
      }
      .fz-vent-slider-col {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: flex-start;
        width: fit-content;
        max-width: calc(100% - 5.5rem);
        flex: 0 1 auto;
        min-width: 0;
      }
      .fz-vent-native-name {
        text-align: center;
        font-weight: 600;
        font-size: 1rem;
        padding: 0 0 6px;
        width: 100%;
        box-sizing: border-box;
      }
      .fz-vent-native-host {
        display: flex;
        justify-content: center;
        align-items: stretch;
        width: fit-content;
        max-width: 100%;
        min-height: 120px;
      }
      .fz-vent-native-host > * {
        max-width: 100%;
      }
      .fz-vent-native-host ha-tile-card,
      .fz-vent-native-host hui-tile-card {
        --tile-spacing: 0px;
        width: fit-content;
      }
      .fz-vent-native-host .primary,
      .fz-vent-native-host .secondary,
      .fz-vent-native-host .info,
      .fz-vent-native-host .tile-header,
      .fz-vent-native-host .header,
      .fz-vent-native-host .entity-name,
      .fz-vent-native-host .name,
      .fz-vent-native-host ha-tile-info,
      .fz-vent-native-host [class*="entity-name"] {
        display: none !important;
      }
    `;
    this.appendChild(style);

    const layout = document.createElement("div");
    layout.className = "fz-vent-layout";

    const presets = document.createElement("div");
    presets.className = "fz-vent-presets";
    [100, 50, 0].forEach((value) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = `${value}%`;
      btn.setAttribute("data-tilt", String(value));
      btn.addEventListener("click", () => this._setTilt(value));
      presets.appendChild(btn);
    });
    layout.appendChild(presets);
    this._presets = presets;

    const sliderCol = document.createElement("div");
    sliderCol.className = "fz-vent-slider-col";

    const name = document.createElement("div");
    name.className = "fz-vent-native-name";
    name.textContent = this._name;
    sliderCol.appendChild(name);

    const host = document.createElement("div");
    host.className = "fz-vent-native-host";
    sliderCol.appendChild(host);
    layout.appendChild(sliderCol);

    this.appendChild(layout);
    this._shell = host;
  }

  _hideNativeLabels() {
    if (!this._shell) return;
    const selectors = [
      ".primary",
      ".secondary",
      ".info",
      ".tile-header",
      ".header",
      ".entity-name",
      ".name",
      "ha-tile-info",
      '[class*="entity-name"]',
    ].join(", ");
    const hideIn = (root) => {
      if (!root || !root.querySelectorAll) return;
      root.querySelectorAll(selectors).forEach((el) => {
        el.style.display = "none";
      });
    };
    hideIn(this._shell);
    this._shell.querySelectorAll("*").forEach((el) => {
      if (el.shadowRoot) hideIn(el.shadowRoot);
    });
  }

  _syncPresetHeights() {
    if (!this._presets || !this._shell) return;
    const sliderHeight = Math.max(this._shell.offsetHeight, 120);
    this._presets.style.minHeight = `${sliderHeight}px`;
  }

  _currentTilt() {
    const st = this._hass && this._entityId ? this._hass.states[this._entityId] : null;
    if (!st) return 0;
    const tilt = st.attributes.current_tilt_position;
    if (tilt != null && !Number.isNaN(Number(tilt))) return this._snap(tilt);
    const pos = st.attributes.current_position;
    if (pos != null && !Number.isNaN(Number(pos))) return this._snap(pos);
    const state = String(st.state || "").toLowerCase();
    if (state === "open") return 100;
    if (state === "closed") return 0;
    return 0;
  }

  _snap(value) {
    const num = Number(value);
    if (Number.isNaN(num) || num <= 25) return 0;
    if (num >= 75) return 100;
    return 50;
  }

  _syncPresets() {
    if (!this._presets) return;
    const tilt = this._currentTilt();
    this._presets.querySelectorAll("[data-tilt]").forEach((btn) => {
      const active = Number(btn.getAttribute("data-tilt")) === tilt;
      btn.style.background = active
        ? "var(--primary-color, #03a9f4)"
        : "var(--secondary-background-color, #2a2a2a)";
      btn.style.color = active ? "var(--text-primary-color, #111)" : "inherit";
      btn.style.borderColor = active
        ? "transparent"
        : "var(--divider-color, rgba(255,255,255,0.14))";
    });
    this._syncPresetHeights();
  }

  async _setTilt(raw) {
    const tilt = this._snap(raw);
    if (!this._hass || !this._entityId) return;
    const st = this._hass.states[this._entityId];
    const features = Number((st && st.attributes && st.attributes.supported_features) || 0);
    if (features & 128) {
      await this._hass.callService("cover", "set_cover_tilt_position", {
        entity_id: this._entityId,
        tilt_position: tilt,
      });
    } else {
      await this._hass.callService("cover", "set_cover_position", {
        entity_id: this._entityId,
        position: tilt,
      });
    }
    this._syncPresets();
  }

  async _mountNative() {
    if (this._native || !this._shell) return;
    await FlairZoningVentControl.ensureCoverUi();
    const state = this._hass.states[this._entityId];
    if (!state) return;

    if (customElements.get("ha-state-control-cover-tilt-position")) {
      const el = document.createElement("ha-state-control-cover-tilt-position");
      el.hass = this._hass;
      el.stateObj = state;
      this._shell.appendChild(el);
      this._native = el;
      this._afterNativeMount();
      return;
    }

    if (customElements.get("more-info-cover")) {
      const el = document.createElement("more-info-cover");
      el.hass = this._hass;
      el.stateObj = state;
      this._shell.appendChild(el);
      this._native = el;
      this._afterNativeMount();
      return;
    }

    if (typeof window.loadCardHelpers === "function") {
      try {
        const helpers = await window.loadCardHelpers();
        const card = await helpers.createCardElement({
          type: "tile",
          entity: this._entityId,
          name: "",
          show_entity_name: false,
          hide_state: true,
          vertical: true,
          features: [{ type: "cover-tilt-position" }],
        });
        card.hass = this._hass;
        this._shell.appendChild(card);
        this._native = card;
      } catch (_err) {
        // presets remain usable without the visual slider
      }
    }
    this._afterNativeMount();
  }

  _afterNativeMount() {
    this._syncNative();
    this._syncPresets();
    this._hideNativeLabels();
    window.requestAnimationFrame(() => {
      this._hideNativeLabels();
      this._syncPresetHeights();
    });
    window.setTimeout(() => {
      this._hideNativeLabels();
      this._syncPresetHeights();
    }, 120);
  }

  _syncNative() {
    if (!this._native || !this._hass) return;
    const state = this._hass.states[this._entityId];
    this._native.hass = this._hass;
    if (state) this._native.stateObj = state;
  }

  static async ensureCoverUi() {
    if (
      customElements.get("more-info-cover") ||
      customElements.get("ha-state-control-cover-tilt-position")
    ) {
      return;
    }
    try {
      const helpers = await window.loadCardHelpers();
      if (helpers && typeof helpers.importMoreInfoControl === "function") {
        helpers.importMoreInfoControl("cover");
      }
    } catch (_err) {
      // whenDefined below still runs
    }
    await Promise.race([
      customElements.whenDefined("ha-state-control-cover-tilt-position"),
      customElements.whenDefined("more-info-cover"),
      new Promise((resolve) => window.setTimeout(resolve, 800)),
    ]);
  }
}

window.FlairZoningVentControl = FlairZoningVentControl;

if (!customElements.get("flair-zoning-vent-control")) {
  customElements.define("flair-zoning-vent-control", FlairZoningVentControl);
}
