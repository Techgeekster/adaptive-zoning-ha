/**
 * Smart-vent control using Home Assistant's ha-control-slider
 * (same vertical slatted slider as cover more-info), snapped to 0 / 50 / 100.
 */
class FlairZoningVentSliderCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entityId = this._config.entity || "";
    this._name = this._config.name || "Vent";
  }

  set hass(hass) {
    this._hass = hass;
    void this._ensure();
  }

  getCardSize() {
    return 6;
  }

  _snap(value) {
    const num = Number(value);
    if (Number.isNaN(num) || num <= 25) return 0;
    if (num >= 75) return 100;
    return 50;
  }

  _currentTilt() {
    const st = this._hass && this._entityId ? this._hass.states[this._entityId] : null;
    if (!st) return 50;
    const tilt = st.attributes.current_tilt_position;
    if (tilt != null && !Number.isNaN(Number(tilt))) return this._snap(tilt);
    const pos = st.attributes.current_position;
    if (pos != null && !Number.isNaN(Number(pos))) return this._snap(pos);
    const state = String(st.state || "").toLowerCase();
    if (state === "open") return 100;
    if (state === "closed") return 0;
    return 50;
  }

  _label(value) {
    if (value <= 0) return "Closed";
    if (value >= 100) return "Open";
    return "Half";
  }

  async _ensure() {
    if (!this._root) this._render();
    await this._ensureSlider();
    this._sync();
  }

  async _ensureSlider() {
    if (this._sliderEl || !this._root) return;
    if (!customElements.get("ha-control-slider")) {
      try {
        const helpers = await window.loadCardHelpers();
        if (helpers && typeof helpers.importMoreInfoControl === "function") {
          helpers.importMoreInfoControl("cover");
        }
        if (this._entityId) {
          await helpers.createCardElement({
            type: "tile",
            entity: this._entityId,
            features: [{ type: "cover-tilt-position" }],
          });
        }
      } catch (_err) {
        // continue; whenDefined may still resolve
      }
      try {
        await Promise.race([
          customElements.whenDefined("ha-control-slider"),
          new Promise((resolve) => window.setTimeout(resolve, 4000)),
        ]);
      } catch (_err) {
        return;
      }
    }
    if (!customElements.get("ha-control-slider")) return;
    const host = this._root.getElementById("sliderHost");
    if (!host || host.querySelector("ha-control-slider")) return;
    const slider = document.createElement("ha-control-slider");
    slider.vertical = true;
    slider.min = 0;
    slider.max = 100;
    slider.step = 50;
    slider.mode = "end";
    slider.showHandle = true;
    slider.unit = "%";
    slider.label = this._name;
    slider.addEventListener("value-changed", (ev) => {
      const value = ev.detail && ev.detail.value;
      void this._commit(value);
    });
    host.appendChild(slider);
    this._sliderEl = slider;
  }

  _render() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; width: 100%; }
        .wrap {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, transparent));
          padding: 16px;
          box-sizing: border-box;
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 12px;
        }
        .name { font-weight: 600; font-size: 1.1rem; width: 100%; text-align: center; }
        .status { font-size: 1.4rem; font-weight: 600; }
        .sub { font-size: 0.8rem; opacity: 0.65; }
        #sliderHost {
          display: flex;
          justify-content: center;
          width: 100%;
          --control-slider-thickness: 130px;
          --control-slider-border-radius: 24px;
          --control-slider-color: var(--primary-color);
          --control-slider-background: var(--disabled-color);
          --control-slider-background-opacity: 0.2;
        }
        #sliderHost ha-control-slider {
          height: 45vh;
          max-height: 320px;
          min-height: 200px;
        }
        .presets {
          display: flex;
          gap: 8px;
          width: 100%;
          max-width: 360px;
        }
        .presets button {
          flex: 1;
          font: inherit;
          font-weight: 600;
          padding: 10px 8px;
          border-radius: 999px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: inherit;
          cursor: pointer;
        }
        .presets button.active {
          background: var(--primary-color, #03a9f4);
          color: var(--text-primary-color, #fff);
          border-color: transparent;
        }
      </style>
      <div class="wrap">
        <div class="name" id="name"></div>
        <div class="status" id="status"></div>
        <div class="sub" id="sub"></div>
        <div id="sliderHost"></div>
        <div class="presets">
          <button type="button" data-tilt="0">0%</button>
          <button type="button" data-tilt="50">50%</button>
          <button type="button" data-tilt="100">100%</button>
        </div>
      </div>
    `;
    this._root = root;
    root.querySelectorAll("[data-tilt]").forEach((btn) => {
      btn.addEventListener("click", () => this._commit(btn.getAttribute("data-tilt")));
    });
  }

  _sync() {
    if (!this._root || !this._hass) return;
    const tilt = this._currentTilt();
    this._root.getElementById("name").textContent = this._name;
    this._root.getElementById("status").textContent = this._label(tilt);
    this._root.getElementById("sub").textContent = `${tilt}%`;
    this._root.querySelectorAll("[data-tilt]").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.getAttribute("data-tilt")) === tilt);
    });
    if (this._sliderEl) {
      this._sliderEl.value = tilt;
      this._sliderEl.locale = this._hass.locale;
    }
  }

  async _commit(raw) {
    const tilt = this._snap(raw);
    if (this._sliderEl) this._sliderEl.value = tilt;
    this._root.querySelectorAll("[data-tilt]").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.getAttribute("data-tilt")) === tilt);
    });
    this._root.getElementById("status").textContent = this._label(tilt);
    this._root.getElementById("sub").textContent = `${tilt}%`;
    if (!this._hass || !this._entityId) return;
    await this._hass.callService("cover", "set_cover_tilt_position", {
      entity_id: this._entityId,
      tilt_position: tilt,
    });
  }
}

customElements.define("flair-zoning-vent-slider-card", FlairZoningVentSliderCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "custom:flair-zoning-vent-slider-card")) {
  window.customCards.push({
    type: "custom:flair-zoning-vent-slider-card",
    name: "Flair Zoning Vent Slider",
    description: "Home Assistant cover slider locked to 0 / 50 / 100%",
    preview: false,
  });
}
