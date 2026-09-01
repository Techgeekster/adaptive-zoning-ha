/**
 * Per-zone advanced settings — compact layout matching global settings card.
 */
class FlairZoningZoneSettingsCard extends HTMLElement {
  connectedCallback() {
    this.style.display = "block";
  }

  setConfig(config) {
    this._innerConfig = {
      bare: true,
      zones: (config && config.zones) || [],
    };
    this._ensureInner();
    this._inner.setConfig(this._innerConfig);
  }

  set hass(hass) {
    this._hass = hass;
    this._ensureInner();
    this._inner.hass = hass;
  }

  getCardSize() {
    return 4;
  }

  _ensureInner() {
    if (!this._inner) {
      this.innerHTML = "";
      this._inner = document.createElement("flair-zoning-compact-settings-card");
      this.appendChild(this._inner);
    }
  }
}

if (!customElements.get("flair-zoning-zone-settings-card")) {
  customElements.define(
    "flair-zoning-zone-settings-card",
    FlairZoningZoneSettingsCard
  );
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "flair-zoning-zone-settings-card")) {
  window.customCards.push({
    type: "flair-zoning-zone-settings-card",
    name: "Flair Zoning Zone Settings",
    description: "Compact per-zone advanced settings for Flair Zoning",
  });
}
