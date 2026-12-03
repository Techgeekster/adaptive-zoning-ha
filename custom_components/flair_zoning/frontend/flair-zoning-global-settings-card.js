/**
 * Flair Zoning global options card.
 *
 * Registers as custom:flair-zoning-global-settings-card and talks to
 * flair_zoning/global_options/{get,save} (admin) WebSocket APIs.
 */
class FlairZoningGlobalSettingsCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._options = null;
    this._status = "";
    this._autoSaveTimer = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._rendered = true;
      this._renderShell();
      this._load();
    } else {
      this._syncEntitySelects();
    }
  }

  getCardSize() {
    return 6;
  }

  _commonFields() {
    return [
      { key: "temperature_unit", label: "Temperature unit", type: "select", options: ["F", "C"] },
      { key: "default_set_point", label: "Default set point", type: "number", step: "0.1" },
      { key: "default_min", label: "Default min", type: "number", step: "0.1" },
      { key: "default_max", label: "Default max", type: "number", step: "0.1" },
      {
        key: "set_point_threshold",
        label: "Active set-point threshold",
        type: "number",
        step: "0.1",
        hint: "Degrees from set point before an active room requests heating or cooling.",
      },
      {
        key: "inactive_set_point_threshold",
        label: "Inactive set-point threshold",
        type: "number",
        step: "0.1",
        hint: "Same band, for rooms marked inactive.",
      },
      {
        key: "inactive_override_floor",
        label: "Inactive override safety floor",
        type: "number",
        step: "0.1",
        hint: "When a schedule event overrides inactive rooms, they still call for heat below this temperature.",
      },
      {
        key: "inactive_override_ceiling",
        label: "Inactive override safety ceiling",
        type: "number",
        step: "0.1",
        hint: "When a schedule event overrides inactive rooms, they still call for cooling above this temperature.",
      },
    ];
  }

  _advancedFields() {
    return [
      {
        type: "restriction_ratio_group",
        ratioKey: "max_restriction_ratio",
        ackKey: "max_restriction_ratio_risk_acked",
        label: "Max restriction ratio",
        step: "0.01",
        hint: "Max closed-vent weight allowed per zone (~0.33 default).",
      },
      {
        key: "connection_alert_grace_minutes",
        label: "Connection alert grace (min)",
        type: "number",
        step: "1",
        hint: "Wait time before a lost Flair link triggers an alert.",
      },
      {
        key: "hvac_clash_debounce_minutes",
        label: "HVAC clash debounce (min)",
        type: "number",
        step: "1",
        hint: "One zone heating while another cools. Minutes that must last before an alert.",
      },
      {
        key: "control_interval_seconds",
        label: "Control interval (s)",
        type: "number",
        step: "5",
        hint: "How often room temperatures are rechecked and vents are adjusted.",
      },
      {
        key: "runtime_retention_days",
        label: "Runtime retention (days)",
        type: "number",
        step: "1",
        hint: "Days of per-zone heat and cool runtime kept for charts. Default is 10.",
      },
      {
        key: "motion_timeout_minutes_default",
        label: "Motion timeout default (min)",
        type: "number",
        step: "1",
        hint: "Default minutes before motion-based inactivity times out.",
      },
      {
        key: "open_window_door_response_default",
        label: "Open window/door default",
        type: "select",
        options: [
          { value: "none", label: "None" },
          { value: "suspend_zone", label: "Suspend zone" },
          { value: "suspend_room", label: "Suspend room" },
          { value: "fan_only", label: "Fan only" },
        ],
        hint: "Default when a window or door opens. None means no action.",
      },
      {
        key: "sensor_fallback_default",
        label: "If a temperature sensor goes offline",
        type: "select",
        options: [
          { value: "enabled", label: "Open vents" },
          { value: "disabled", label: "Half-open vents" },
        ],
        hint: "After the connection grace period, that room's smart vents fully open (more airflow) or stay half open (safer). Rooms can override this.",
      },
      {
        key: "vent_fallback_default",
        label: "If a smart vent goes offline",
        type: "select",
        options: [
          { value: "enabled", label: "Open remaining vents" },
          { value: "disabled", label: "Half-open remaining vents" },
        ],
        hint: "After the connection grace period, the other online vents in that room fully open or stay half open. Rooms can override this.",
      },
      {
        key: "eco_mode_default",
        label: "Eco mode default",
        type: "select",
        options: [
          { value: "enabled", label: "Enabled" },
          { value: "disabled", label: "Disabled" },
        ],
        hint: "Whether Eco is on by default for zones and rooms that inherit it.",
      },
      {
        key: "hvac_clash_script_entity_id",
        label: "HVAC clash script",
        type: "entity_select",
        domain: "script",
        hint: "Optional script when a clash alert fires (heat in one zone, cool in another).",
      },
      {
        key: "manual_override_timeout_hours",
        label: "Manual override timeout (hours)",
        type: "number",
        step: "1",
        hint: "Hours before a manual override expires.",
      },
      {
        key: "outdoor_temperature_entity_id",
        label: "Outdoor temperature",
        type: "entity_select",
        domain: "sensor",
        hint: "Used by Eco to decide when fan recirculation is pointless (e.g. cooling while outdoor is much hotter).",
      },
      {
        key: "eco_cooling_delta",
        label: "Eco outdoor delta",
        type: "number",
        step: "0.5",
        hint: "Degrees outdoor must exceed the room (cooling) or fall below it (heating) before Eco skips fan when no peer room can supply mixing air.",
      },
      {
        key: "eco_adjustment_period_minutes",
        label: "Eco adjustment period (minutes)",
        type: "number",
        step: "5",
        hint: "Under Eco, fan tries to even rooms / drift toward set point for this many minutes (default 120). If the room does not improve—or outdoor weather makes fan recirculation pointless—heat or cool escalates. Zones may override in Advanced.",
      },
    ];
  }

  _fields() {
    const fields = [];
    for (const field of this._commonFields().concat(this._advancedFields())) {
      if (field.type === "restriction_ratio_group") {
        fields.push({
          key: field.ackKey,
          type: "checkbox",
        });
        fields.push({
          key: field.ratioKey,
          type: "number",
        });
      } else {
        fields.push(field);
      }
    }
    return fields;
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; font-family: var(--ha-font-family-body, Roboto, sans-serif); }
        .card {
          position: relative;
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
        }
        h2 { margin: 0 0 4px; font-size: 1.2rem; }
        .hint { font-size: 0.85rem; opacity: 0.75; margin: 0 0 12px; }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          column-gap: 12px;
          row-gap: 22px;
          margin-bottom: 12px;
        }
        label { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; opacity: 0.9; }
        .field-block { display: flex; flex-direction: column; gap: 4px; }
        .field-hint { font-size: 0.75rem; opacity: 0.72; line-height: 1.3; }
        label.checkbox { flex-direction: row; align-items: center; gap: 8px; }
        .ratio-group { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; opacity: 0.9; }
        .ratio-group-title { opacity: 0.95; }
        .ratio-ack {
          display: flex;
          flex-direction: row;
          align-items: center;
          gap: 8px;
          margin-top: 2px;
          font-size: 0.8rem;
          opacity: 0.88;
        }
        label.disabled { opacity: 0.5; }
        input, select, button {
          font: inherit; padding: 6px 10px; border-radius: 8px;
          border: 1px solid var(--divider-color, #ccc);
          color: var(--primary-text-color, #111);
        }
        input, button {
          background: var(--primary-background-color, #fff);
        }
        select.fz-select {
          cursor: pointer;
          width: 100%;
          box-sizing: border-box;
          appearance: none;
          -webkit-appearance: none;
          -moz-appearance: none;
          background-color: var(--primary-background-color, #fff);
          background-repeat: no-repeat;
          background-position: right 8px center;
          background-size: 16px;
          padding-right: 32px;
          background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='%23888' d='M7 10l5 5 5-5z'/%3E%3C/svg%3E");
        }
        input:disabled { cursor: not-allowed; opacity: 0.6; }
        select:disabled { cursor: not-allowed; opacity: 0.65; }
        button { cursor: pointer; }
        button:disabled { cursor: wait; opacity: 0.7; }
        .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
        .status { min-height: 1.2em; font-size: 0.85rem; margin-top: 8px; }
        .status.busy { opacity: 1; font-weight: 600; }
        .status.ok { color: var(--success-color, #4caf50); opacity: 1; }
        .status.err { color: var(--error-color, #f44336); opacity: 1; }
        details.advanced {
          margin-top: 8px; border-top: 1px solid var(--divider-color, rgba(0,0,0,0.08));
          padding-top: 8px;
        }
        details.advanced summary {
          cursor: pointer;
          font-weight: 600;
          padding: 8px 0;
          list-style: none;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        details.advanced summary::-webkit-details-marker { display: none; }
        details.advanced summary .chev {
          opacity: 0.55;
          transition: transform 0.15s ease;
          flex: 0 0 auto;
          line-height: 1;
        }
        details.advanced[open] summary .chev {
          transform: rotate(90deg);
        }
        .hidden { display: none !important; }
        .busy-overlay {
          position: absolute; inset: 0;
          background: color-mix(in srgb, #000 45%, transparent);
          display: flex; flex-direction: column;
          align-items: center; justify-content: center;
          gap: 12px; z-index: 30; border-radius: inherit;
        }
        .busy-spinner {
          width: 36px; height: 36px;
          border: 3px solid color-mix(in srgb, var(--primary-color, #03a9f4) 25%, transparent);
          border-top-color: var(--primary-color, #03a9f4);
          border-radius: 50%;
          animation: fz-spin 0.8s linear infinite;
        }
        .busy-label { font-size: 0.9rem; opacity: 0.9; margin: 0; color: #fff; }
        @keyframes fz-spin { to { transform: rotate(360deg); } }
      </style>
      <div class="card">
        <h2>${this._config.title || "Global options"}</h2>
        <p class="hint">Common defaults for new zones and rooms. Structure changes stay in Configure.</p>
        <div class="status" id="status"></div>
        <div class="grid" id="commonFields"></div>
        <details class="advanced">
          <summary><span class="chev" aria-hidden="true">›</span><span>Advanced</span></summary>
          <div class="grid" id="advancedFields"></div>
        </details>
        <div id="busyOverlay" class="busy-overlay hidden"></div>
      </div>
    `;
  }

  _scheduleAutoSave() {
    if (this._autoSaveTimer) window.clearTimeout(this._autoSaveTimer);
    this._autoSaveTimer = window.setTimeout(() => {
      this._autoSaveTimer = null;
      void this._save();
    }, 600);
  }

  _onFieldEdited() {
    this._scheduleAutoSave();
  }

  _setStatus(text, kind) {
    this._status = text || "";
    const el = this.shadowRoot && this.shadowRoot.getElementById("status");
    if (!el) return;
    el.textContent = this._status;
    el.classList.remove("busy", "ok", "err");
    if (kind) el.classList.add(kind);
  }

  _setBusy(label) {
    this._busy = Boolean(label);
    const root = this.shadowRoot;
    if (!root) return;
    const overlay = root.getElementById("busyOverlay");
    if (!overlay) return;
    if (!label) {
      overlay.classList.add("hidden");
      overlay.innerHTML = "";
      return;
    }
    overlay.innerHTML = `
      <div class="busy-spinner" role="status" aria-live="polite"></div>
      <p class="busy-label">${label}</p>
    `;
    overlay.classList.remove("hidden");
  }

  _ackChecked() {
    const el = this.shadowRoot && this.shadowRoot.getElementById(
      "max_restriction_ratio_risk_acked"
    );
    return Boolean(el && el.checked);
  }

  _syncRatioEnabled() {
    const root = this.shadowRoot;
    if (!root) return;
    const input = root.getElementById("max_restriction_ratio");
    if (!input) return;
    const enabled = this._ackChecked();
    input.disabled = !enabled;
    if (input.parentElement) {
      input.parentElement.classList.toggle("disabled", !enabled);
    }
  }

  _appendFieldHint(parent, text) {
    if (!parent || !text) return;
    const hint = document.createElement("span");
    hint.className = "field-hint";
    hint.textContent = text;
    parent.appendChild(hint);
  }

  _wrapField(field, node) {
    if (!field.hint) return node;
    const block = document.createElement("div");
    block.className = "field-block";
    block.appendChild(node);
    this._appendFieldHint(block, field.hint);
    return block;
  }

  _optionValue(opt) {
    return typeof opt === "object" && opt != null ? opt.value : opt;
  }

  _optionLabel(opt) {
    return typeof opt === "object" && opt != null ? opt.label : opt;
  }

  _entitySelectOptions(field) {
    const ui = window.FlairZoningUi;
    const current = this._options?.[field.key] || "";
    if (ui && typeof ui.entitySelectOptions === "function") {
      return ui.entitySelectOptions(this._hass, field.domain, current);
    }
    const options = [{ value: "", label: "None" }];
    if (current) options.push({ value: current, label: current });
    return options;
  }

  _syncEntitySelect(field, select) {
    if (!select || !field || field.type !== "entity_select") return;
    const current = this._options?.[field.key] || "";
    const options = this._entitySelectOptions(field);
    const signature = options.map((opt) => `${opt.value}\u0000${opt.label}`).join("\u0001");
    if (select.dataset.optionSignature === signature) {
      if (document.activeElement !== select && select.value !== String(current || "")) {
        select.value = String(current || "");
      }
      return;
    }
    select.dataset.optionSignature = signature;
    const active = document.activeElement === select;
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.fillSelectElement === "function") {
      ui.fillSelectElement(select, options, current || "");
    } else {
      select.innerHTML = "";
      for (const opt of options) {
        const option = document.createElement("option");
        option.value = opt.value;
        option.textContent = opt.label;
        select.appendChild(option);
      }
      select.value = String(current || "");
    }
    if (active) select.focus();
  }

  _syncEntitySelects() {
    const root = this.shadowRoot;
    if (!root || !this._hass) return;
    for (const field of this._fields()) {
      if (field.type !== "entity_select") continue;
      const select = root.getElementById(field.key);
      if (select) this._syncEntitySelect(field, select);
    }
  }

  _renderRestrictionRatioGroup(field, options) {
    const block = document.createElement("div");
    block.className = "field-block";

    const group = document.createElement("div");
    group.className = "ratio-group";

    const title = document.createElement("div");
    title.className = "ratio-group-title";
    title.textContent = field.label;
    group.appendChild(title);

    const ratioInput = document.createElement("input");
    ratioInput.type = "number";
    ratioInput.id = field.ratioKey;
    ratioInput.step = field.step || "0.01";
    ratioInput.value =
      options[field.ratioKey] == null ? "" : String(options[field.ratioKey]);
    ratioInput.addEventListener("input", () => {
      this._onFieldEdited();
    });
    group.appendChild(ratioInput);

    const ackRow = document.createElement("label");
    ackRow.className = "ratio-ack";
    const ackInput = document.createElement("input");
    ackInput.type = "checkbox";
    ackInput.id = field.ackKey;
    ackInput.checked = Boolean(options[field.ackKey]);
    ackInput.addEventListener("change", () => {
      this._syncRatioEnabled();
      this._onFieldEdited();
    });
    ackRow.appendChild(ackInput);
    ackRow.appendChild(document.createTextNode("Acknowledge restriction ratio risk"));
    group.appendChild(ackRow);

    block.appendChild(group);
    this._appendFieldHint(block, field.hint);
    this._syncRatioEnabled();
    return block;
  }

  _renderField(field, options) {
    const label = document.createElement("label");
    if (field.type === "checkbox") {
      label.className = "checkbox";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.id = field.key;
      input.checked = Boolean(options[field.key]);
      input.addEventListener("change", () => {
        if (field.key === "max_restriction_ratio_risk_acked") {
          this._syncRatioEnabled();
        }
        this._onFieldEdited();
      });
      label.appendChild(input);
      label.appendChild(document.createTextNode(field.label));
      return this._wrapField(field, label);
    }
    if (field.type === "select") {
      label.textContent = field.label;
      const select = document.createElement("select");
      select.id = field.key;
      select.className = "fz-select";
      for (const opt of field.options) {
        const option = document.createElement("option");
        option.value = this._optionValue(opt);
        option.textContent = this._optionLabel(opt);
        if (String(options[field.key] || "") === option.value) option.selected = true;
        select.appendChild(option);
      }
      select.addEventListener("change", () => {
        this._onFieldEdited();
      });
      label.appendChild(select);
      return this._wrapField(field, label);
    }
    if (field.type === "entity_select") {
      label.textContent = field.label;
      const select = document.createElement("select");
      select.id = field.key;
      select.className = "fz-select";
      select.addEventListener("change", () => {
        this._onFieldEdited();
      });
      this._syncEntitySelect(field, select);
      label.appendChild(select);
      return this._wrapField(field, label);
    }

    label.textContent = field.label;
    const input = document.createElement("input");
    input.id = field.key;
    input.type = field.type === "number" ? "number" : "text";
    if (field.step) input.step = field.step;
    const value = options[field.key];
    input.value = value == null ? "" : String(value);
    input.addEventListener("input", () => {
      this._onFieldEdited();
    });
    if (field.requiresAck && !Boolean(options.max_restriction_ratio_risk_acked)) {
      input.disabled = true;
      label.classList.add("disabled");
    }
    label.appendChild(input);
    return this._wrapField(field, label);
  }

  _fillFields() {
    const root = this.shadowRoot;
    if (!root) return;
    const common = root.getElementById("commonFields");
    const advanced = root.getElementById("advancedFields");
    common.innerHTML = "";
    advanced.innerHTML = "";
    const options = this._options || {};
    for (const field of this._commonFields()) {
      common.appendChild(this._renderField(field, options));
    }
    for (const field of this._advancedFields()) {
      if (field.type === "restriction_ratio_group") {
        advanced.appendChild(this._renderRestrictionRatioGroup(field, options));
      } else {
        advanced.appendChild(this._renderField(field, options));
      }
    }
    this._syncRatioEnabled();
  }

  _readFields() {
    const root = this.shadowRoot;
    const next = { ...(this._options || {}) };
    for (const field of this._fields()) {
      const el = root.getElementById(field.key);
      if (!el) continue;
      if (field.type === "checkbox") {
        next[field.key] = Boolean(el.checked);
      } else if (field.type === "number") {
        next[field.key] = el.value === "" ? null : Number(el.value);
      } else if (field.type === "entity_select") {
        next[field.key] = el.value === "" ? null : el.value;
      } else {
        next[field.key] = el.value === "" ? null : el.value;
      }
    }
    return next;
  }

  async _load() {
    if (!this._hass || this._busy) return;
    if (this._autoSaveTimer) {
      window.clearTimeout(this._autoSaveTimer);
      this._autoSaveTimer = null;
    }
    this._setBusy("Loading…");
    this._setStatus("Loading…", "busy");
    try {
      const msg = { type: "flair_zoning/global_options/get" };
      if (this._config.entry_id) msg.entry_id = this._config.entry_id;
      const result = await this._hass.callWS(msg);
      this._options = result.global_options || {};
      this._fillFields();
      this._syncEntitySelects();
      this._setStatus("", "");
    } catch (err) {
      this._setStatus(`Load failed: ${err}`, "err");
    } finally {
      this._setBusy(false);
    }
  }

  async _save() {
    if (!this._hass || this._busy) return;
    const global_options = this._readFields();
    this._setStatus("Saving…", "busy");
    try {
      const msg = {
        type: "flair_zoning/global_options/save",
        global_options,
      };
      if (this._config.entry_id) msg.entry_id = this._config.entry_id;
      const result = await this._hass.callWS(msg);
      this._options = result.global_options || global_options;
      this._setStatus("Saved", "ok");
      window.setTimeout(() => {
        if (this._status === "Saved") this._setStatus("", "");
      }, 2000);
    } catch (err) {
      this._setStatus(`Save failed: ${err}`, "err");
    }
  }
}

const CARD_BUILD = "0.3.195";

window.FlairZoningGlobalSettingsCard = FlairZoningGlobalSettingsCard;

if (!customElements.get("flair-zoning-global-settings-card")) {
  customElements.define(
    "flair-zoning-global-settings-card",
    FlairZoningGlobalSettingsCard
  );
} else if (window.FlairZoningUi && window.FlairZoningUi.registerCard) {
  window.FlairZoningUi.registerCard(
    "flair-zoning-global-settings-card",
    FlairZoningGlobalSettingsCard,
    CARD_BUILD
  );
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "flair-zoning-global-settings-card")) {
  window.customCards.push({
    type: "flair-zoning-global-settings-card",
    name: "Flair Zoning Global Settings",
    description: "Edit Flair Zoning integration-wide options",
  });
}
