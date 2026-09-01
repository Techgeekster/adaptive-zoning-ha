/**
 * Compact collapsible entity settings — inherit checkbox + value per override field.
 *
 * config.sections: [{ title, entities: string[] }]
 * config.zones: optional — builds one section per zone
 */
(function () {
  const CARD_BUILD = "0.3.174";
  const TAG = "flair-zoning-compact-settings-card";
  window.__flairZoningCardBuild = window.__flairZoningCardBuild || {};
  if (window.__flairZoningCardBuild[TAG] === CARD_BUILD) return;
  window.__flairZoningCardBuild[TAG] = CARD_BUILD;

class FlairZoningCompactSettingsCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._bare = Boolean(config.bare);
    this._openSections = Boolean(config.open);
    this._sections = this._resolveSections(this._config);
    if (!this._rendered) {
      this._rendered = true;
      this._renderShell();
    } else {
      this._updateHeader();
    }
    void this._mountSections();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._rendered = true;
      this._renderShell();
    }
    if (this._mountSignature && this._fieldRefs) {
      this._syncFieldValues();
    } else {
      void this._mountSections();
    }
  }

  getCardSize() {
    return 4;
  }

  _ui() {
    return window.FlairZoningUi;
  }

  static isSettingsEntity(entityId) {
    if (!entityId) return false;
    const domain = String(entityId).split(".")[0];
    return domain === "number" || domain === "select" || domain === "switch";
  }

  static isInheritSourceEntity(entityId) {
    const id = String(entityId || "");
    if (!id.includes("_source")) return false;
    return (
      id.includes("set_point_threshold") ||
      id.includes("inactive_set_point_threshold") ||
      id.includes("max_restriction_ratio") ||
      id.includes("eco_adjustment_period") ||
      id.includes("_set_point_source") ||
      id.includes("_min_source") ||
      id.includes("_max_source")
    );
  }

  static shouldDisplayEntity(entityId) {
    if (!entityId) return false;
    if (!FlairZoningCompactSettingsCard.isSettingsEntity(entityId)) return false;
    if (FlairZoningCompactSettingsCard.isInheritSourceEntity(entityId)) return false;
    const id = String(entityId);
    if (
      id.startsWith("select.") &&
      id.includes("flair_zoning_room_") &&
      (id.includes("_set_point_source") ||
        id.includes("_min_source") ||
        id.includes("_max_source") ||
        /_set_point_threshold$/.test(id) ||
        /_inactive_set_point_threshold$/.test(id))
    ) {
      return false;
    }
    if (id.includes("restriction_ratio_risk_acked")) return false;
    return true;
  }

  static pairedAckEntity(ratioEntityId) {
    const id = String(ratioEntityId || "");
    if (!id.includes("max_restriction_ratio")) return null;
    return id
      .replace("number.", "switch.")
      .replace("_max_restriction_ratio", "_restriction_ratio_risk_acked");
  }

  static pairedSourceEntity(numberEntityId) {
    const id = String(numberEntityId || "");
    if (!id.startsWith("number.") || !id.includes("flair_zoning")) return null;
    if (id.includes("inactive_set_point_threshold")) {
      if (id.includes("_custom")) {
        return id.replace("number.", "select.").replace("_custom", "");
      }
      return id.replace("number.", "select.").replace(
        "inactive_set_point_threshold",
        "inactive_set_point_threshold_source"
      );
    }
    if (id.includes("set_point_threshold")) {
      if (id.includes("_custom")) {
        return id.replace("number.", "select.").replace("_custom", "");
      }
      return id.replace("number.", "select.").replace(
        /set_point_threshold$/,
        "set_point_threshold_source"
      );
    }
    if (id.includes("max_restriction_ratio")) {
      return id.replace("number.", "select.").replace(
        "max_restriction_ratio",
        "max_restriction_ratio_source"
      );
    }
    if (id.includes("eco_adjustment_period_minutes")) {
      return id.replace("number.", "select.").replace(
        "eco_adjustment_period_minutes",
        "eco_adjustment_period_minutes_source"
      );
    }
    if (id.includes("_set_point") && !id.includes("threshold")) {
      return id.replace("number.", "select.").replace(
        /_set_point$/,
        "_set_point_source"
      );
    }
    if (id.endsWith("_min")) {
      return id.replace("number.", "select.").replace(/_min$/, "_min_source");
    }
    if (id.endsWith("_max")) {
      return id.replace("number.", "select.").replace(/_max$/, "_max_source");
    }
    return null;
  }

  static resolveInheritGroup(entityId) {
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.resolveInheritGroup === "function") {
      return ui.resolveInheritGroup(entityId);
    }
    const sourceFromNumber =
      FlairZoningCompactSettingsCard.pairedSourceEntity(entityId);
    if (sourceFromNumber) {
      return {
        valueEntityId: entityId,
        sourceEntityId: sourceFromNumber,
        valueKind: "number",
      };
    }
    const id = String(entityId || "");
    if (
      id.startsWith("select.") &&
      id.includes("flair_zoning") &&
      (id.includes("sensor_fallback") ||
        id.includes("vent_fallback") ||
        id.includes("open_response") ||
        id.includes("motion_timeout"))
    ) {
      return {
        valueEntityId: entityId,
        sourceEntityId: entityId,
        valueKind: "select",
      };
    }
    return null;
  }

  static isFlairZoningEntity(entityId) {
    return String(entityId || "").includes("flair_zoning");
  }

  static fieldValue(state, entityId, hass) {
    if (state && state.state !== "unavailable" && state.state !== "unknown" && state.state !== "") {
      return String(state.state);
    }
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.numericInheritFallback === "function") {
      return ui.numericInheritFallback(hass, entityId);
    }
    return "";
  }

  static sortEntities(entityIds) {
    const rank = (entityId) => {
      const id = String(entityId || "");
      if (id.includes("_set_point") && !id.includes("threshold")) return 5;
      if (id.endsWith("_min") || id.match(/[_\.]min$/)) return 6;
      if (id.endsWith("_max") || id.match(/[_\.]max$/)) return 7;
      if (id.includes("set_point_threshold")) return 10;
      if (id.includes("inactive_set_point_threshold")) return 20;
      if (id.includes("max_restriction_ratio")) return 15;
      if (id.includes("sensor_fallback")) return 30;
      if (id.includes("vent_fallback")) return 31;
      if (id.includes("open_response")) return 32;
      if (id.includes("motion_timeout")) return 33;
      if (id.includes("motion_enabled")) return 34;
      return 100;
    };
    return (entityIds || [])
      .slice()
      .sort((a, b) => rank(a) - rank(b) || String(a).localeCompare(String(b)));
  }

  static zoneAdvancedEntities(zone) {
    const entities = zone.entities || {};
    const seen = new Set();
    const result = [];
    const add = (entityId) => {
      if (!FlairZoningCompactSettingsCard.shouldDisplayEntity(entityId)) return;
      if (seen.has(entityId)) return;
      seen.add(entityId);
      result.push(entityId);
    };
    for (const entityId of entities.controls || []) {
      if (entityId && !entityId.includes("_hvac_mode") && !entityId.includes("_fan_mode")) {
        add(entityId);
      }
    }
    for (const entityId of entities.fallbacks || []) add(entityId);
    for (const entityId of entities.safety || []) {
      if (entityId && !String(entityId).includes("structure_manual_ok")) add(entityId);
    }
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.expectedZoneAdvancedEntityIds === "function") {
      for (const entityId of ui.expectedZoneAdvancedEntityIds(zone)) add(entityId);
    }
    return FlairZoningCompactSettingsCard.sortEntities(result);
  }

  static entityLabel(entityId, state, ventItems) {
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.ventControlLabel === "function") {
      const ventLabel = ui.ventControlLabel(entityId, ventItems, state);
      if (ventLabel) return ventLabel;
    }
    const id = String(entityId || "");
    if (!id) return "";
    if (id.includes("inactive_set_point_threshold")) return "Inactive set point threshold";
    if (id.includes("set_point_threshold")) return "Active set point threshold";
    if (id.includes("max_restriction_ratio")) return "Max restriction ratio";
    if (id.includes("eco_adjustment_period")) return "Eco adjustment period (minutes)";
    if (id.includes("_set_point") && !id.includes("threshold")) return "Set point";
    if (id.endsWith("_min") || id.match(/[_\.]min$/)) return "Min";
    if (id.endsWith("_max") || id.match(/[_\.]max$/)) return "Max";
    if (id.includes("sensor_fallback")) return "If temperature sensor goes offline";
    if (id.includes("vent_fallback")) return "If a smart vent goes offline";
    if (id.includes("open_response")) return "Open response";
    if (id.includes("motion_timeout")) return "Motion timeout";
    if (id.includes("motion_enabled")) return "Motion-based active mode";
    if (id.includes("_hvac_mode")) return "HVAC mode";
    if (id.includes("position_override")) return "Position override";
    if (id.includes("obstruct")) return "Obstruction";
    if (id.includes("user_thermostat_override")) return "User thermostat override";
    return id.split(".").pop().replace(/_/g, " ");
  }

  static defaultSelectOptions(entityId) {
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.defaultSelectOptions === "function") {
      const options = ui.defaultSelectOptions(entityId);
      if (options.length) return options;
    }
    const id = String(entityId || "");
    if (id.includes("obstruct")) return ["Clear", "Obstructed"];
    if (id.includes("position_override")) return ["Auto", "Open", "Half", "Closed"];
    if (id.includes("_vent_") && id.includes("_position")) {
      return ["Open", "Half", "Closed"];
    }
    return [];
  }

  _resolveSections(config) {
    const filterEntities = (entities) =>
      FlairZoningCompactSettingsCard.sortEntities(
        (entities || []).filter((entityId) =>
          FlairZoningCompactSettingsCard.shouldDisplayEntity(entityId)
        )
      );

    if (Array.isArray(config.sections) && config.sections.length) {
      return config.sections
        .map((section) => ({
          title: section.title || "Settings",
          hint: section.hint || "",
          ventItems: section.ventItems || [],
          hvacModeEntityId: section.hvacModeEntityId || null,
          gridMin: section.gridMin || null,
          entities: filterEntities(section.entities),
          fields: (section.fields || []).slice(),
        }))
        .filter(
          (section) =>
            section.entities.length ||
            section.fields.length ||
            section.hvacModeEntityId
        );
    }
    if (Array.isArray(config.zones)) {
      return (config.zones || [])
        .map((zone) => {
          const entities = FlairZoningCompactSettingsCard.zoneAdvancedEntities(zone);
          return {
            title: zone.name || zone.zone_id || "Zone",
            entities,
          };
        })
        .filter((section) => section.entities.length);
    }
    if (Array.isArray(config.entities) && config.entities.length) {
      return [
        {
          title: config.section_title || "Settings",
          entities: filterEntities(config.entities),
        },
      ];
    }
    return [];
  }

  _updateHeader() {
    const root = this.shadowRoot;
    if (!root) return;
    const title = root.querySelector("h2");
    const hint = root.querySelector(".hint");
    if (title) title.textContent = this._config.title || "Settings";
    if (hint) {
      if (this._config.hint) {
        hint.textContent = this._config.hint;
        hint.style.display = "";
      } else {
        hint.style.display = "none";
      }
    }
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; font-family: var(--ha-font-family-body, Roboto, sans-serif); }
        .card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
        }
        .bare { padding: 0; }
        h2 { margin: 0 0 4px; font-size: 1.2rem; }
        .hint { font-size: 0.85rem; opacity: 0.75; margin: 0 0 12px; }
        .sections { display: flex; flex-direction: column; gap: 0; }
        details.advanced {
          margin-top: 8px;
          border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.08));
          padding-top: 8px;
        }
        details.advanced:first-child { border-top: none; padding-top: 0; margin-top: 0; }
        details.advanced summary {
          cursor: pointer;
          font-weight: 600;
          padding: 8px 0;
          list-style: none;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        details.advanced summary::-webkit-details-marker { display: none !important; }
        details.advanced summary .chev {
          opacity: 0.55;
          transition: transform 0.15s ease;
          flex: 0 0 auto;
          line-height: 1;
        }
        details.advanced[open] summary .chev {
          transform: rotate(90deg);
        }
        .section-hint {
          font-size: 0.82rem;
          line-height: 1.45;
          opacity: 0.75;
          margin: 0 0 10px;
        }
        .section-leading {
          margin: 0 0 10px;
          max-width: min(100%, 240px);
        }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
          gap: 12px;
          margin: 0 0 12px;
        }
        .field-group {
          display: flex;
          flex-direction: column;
          gap: 6px;
          font-size: 0.85rem;
        }
        .field-title {
          font-weight: 500;
          opacity: 0.95;
        }
        .inherit-row {
          display: flex;
          align-items: flex-start;
          gap: 8px;
          font-size: 0.8rem;
          line-height: 1.35;
          opacity: 0.88;
        }
        .inherit-row span {
          flex: 1;
        }
        .sub-row {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 0.8rem;
          opacity: 0.85;
          margin-top: 2px;
        }
        .field-group.disabled { opacity: 0.72; }
        label.plain-checkbox {
          display: flex;
          flex-direction: row;
          align-items: center;
          gap: 8px;
          font-size: 0.85rem;
        }
        input, select {
          font: inherit;
          padding: 6px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, #ccc);
          color: var(--primary-text-color, #111);
          width: 100%;
          box-sizing: border-box;
        }
        input {
          background: var(--primary-background-color, #fff);
        }
        select.fz-select {
          cursor: pointer;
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
        input[type="checkbox"] {
          width: auto;
          flex: 0 0 auto;
          padding: 0;
          margin-top: 2px;
        }
        input:disabled, select:disabled {
          cursor: not-allowed;
          opacity: 0.6;
        }
        .empty {
          font-size: 0.85rem;
          opacity: 0.72;
          margin: 0;
        }
      </style>
      <div class="${this._bare ? "bare" : "card"}">
        ${this._bare ? "" : `<h2>${this._config.title || "Settings"}</h2>`}
        ${
          !this._bare && this._config.hint
            ? `<p class="hint">${this._config.hint}</p>`
            : ""
        }
        <div class="sections" id="sections"></div>
      </div>
    `;
    this._fieldRefs = {};
  }

  _state(entityId) {
    return this._hass && entityId ? this._hass.states[entityId] : null;
  }

  _mountEntityGrid(host, entityIds, section) {
    host.innerHTML = "";
    const grid = document.createElement("div");
    grid.className = "grid";
    host.appendChild(grid);
    this._currentVentItems = section?.ventItems || [];

    for (const field of section?.fields || []) {
      const custom = this._createEntityMultiSelectField(field);
      if (custom) grid.appendChild(custom);
    }

    const seen = new Set();
    for (const entityId of entityIds) {
      const group = FlairZoningCompactSettingsCard.resolveInheritGroup(entityId);
      if (group) {
        if (seen.has(group.valueEntityId)) continue;
        seen.add(group.valueEntityId);
        const field = this._createInheritGroup(group);
        if (field) grid.appendChild(field);
        continue;
      }
      if (seen.has(entityId)) continue;
      seen.add(entityId);
      const field = this._createPlainField(entityId);
      if (field) grid.appendChild(field);
    }

    this._currentVentItems = [];

    if (!grid.childElementCount) {
      host.innerHTML = '<p class="empty">No editable settings.</p>';
    }
  }

  _createEntityMultiSelectField(field) {
    const ui = this._ui();
    if (ui && typeof ui.mountHaEntitySelectorField === "function") {
      return ui.mountHaEntitySelectorField(this._hass, field, {
        room: this._config.room || { room_id: this._config.room_id },
        entryId: this._config.entry_id,
        refs: this._fieldRefs,
      });
    }
    return null;
  }

  _syncEntityMultiSelect(ref) {
    const ui = this._ui();
    if (ref?.kind === "ha-entity-selector" && ui && typeof ui.syncHaEntitySelectorRef === "function") {
      ui.syncHaEntitySelectorRef(this._hass, ref);
    }
  }

  _createInheritGroup(group) {
    const ui = this._ui();
    const { valueEntityId, sourceEntityId, valueKind } = group;
    const valueState = this._state(valueEntityId);
    const sourceState = this._state(sourceEntityId);
    const inheriting = ui
      ? ui.isInheritingSelect(this._hass, sourceEntityId)
      : String(sourceState?.state || "").startsWith("Inherit from");
    const inheritLabel = ui
      ? ui.inheritOptionLabel(this._hass, sourceEntityId)
      : "Inherit from parent";
    const isRatio = String(valueEntityId).includes("max_restriction_ratio");
    const ackEntityId = isRatio
      ? FlairZoningCompactSettingsCard.pairedAckEntity(valueEntityId)
      : null;

    const wrap = document.createElement("div");
    wrap.className = "field-group";

    const title = document.createElement("div");
    title.className = "field-title";
    title.textContent = FlairZoningCompactSettingsCard.entityLabel(
      valueEntityId,
      this._state(valueEntityId),
      this._currentVentItems
    );
    wrap.appendChild(title);

    const inheritRow = document.createElement("div");
    inheritRow.className = "inherit-row";
    const inheritInput = document.createElement("input");
    inheritInput.type = "checkbox";
    inheritInput.checked = inheriting;
    inheritInput.addEventListener("change", () => {
      void this._onInheritToggle(group, inheritInput.checked);
    });
    inheritRow.appendChild(inheritInput);
    const inheritText = document.createElement("span");
    inheritText.textContent = inheritLabel;
    inheritRow.appendChild(inheritText);
    wrap.appendChild(inheritRow);

    let valueInput;
    if (valueKind === "number") {
      valueInput = document.createElement("input");
      valueInput.type = "number";
      valueInput.step = String(valueState?.attributes?.step ?? (isRatio ? 0.01 : 0.1));
      if (valueState?.attributes?.min != null) {
        valueInput.min = String(valueState.attributes.min);
      } else if (isRatio) {
        valueInput.min = "0.2";
        valueInput.max = "0.5";
      }
      if (valueState?.attributes?.max != null) {
        valueInput.max = String(valueState.attributes.max);
      }
      valueInput.value = FlairZoningCompactSettingsCard.fieldValue(
        valueState,
        valueEntityId,
        this._hass
      );
      valueInput.addEventListener("change", () => {
        void this._setNumber(valueEntityId, valueInput.value);
      });
    } else {
      valueInput = document.createElement("select");
      valueInput.className = "fz-select";
      valueInput.addEventListener("change", () => {
        void this._setSelect(valueEntityId, valueInput.value);
      });
    }
    wrap.appendChild(valueInput);

    let ackInput = null;
    if (ackEntityId) {
      const ackState = this._state(ackEntityId);
      const ackRow = document.createElement("div");
      ackRow.className = "sub-row";
      ackInput = document.createElement("input");
      ackInput.type = "checkbox";
      ackInput.checked = ackState?.state === "on";
      ackInput.addEventListener("change", () => {
        void this._setSwitch(ackEntityId, ackInput.checked).then(() => {
          this._syncInheritGroup(valueEntityId);
        });
      });
      ackRow.appendChild(ackInput);
      ackRow.appendChild(
        document.createTextNode("Acknowledge restriction ratio risk")
      );
      wrap.appendChild(ackRow);
      this._fieldRefs[ackEntityId] = { input: ackInput, kind: "switch" };
    }

    const ref = {
      kind: "inherit-group",
      input: valueInput,
      wrap,
      inheritInput,
      valueInput,
      valueEntityId,
      sourceEntityId,
      valueKind,
      ackEntityId,
      ackInput,
    };
    this._fieldRefs[valueEntityId] = ref;
    this._syncInheritGroup(valueEntityId);
    return wrap;
  }

  _createPlainField(entityId) {
    const state = this._state(entityId);
    const domain = entityId.split(".")[0];
    const labelText = FlairZoningCompactSettingsCard.entityLabel(
      entityId,
      state,
      this._currentVentItems
    );

    if (domain === "switch") {
      const label = document.createElement("label");
      label.className = "plain-checkbox";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = state?.state === "on";
      input.addEventListener("change", () => {
        void this._setSwitch(entityId, input.checked);
      });
      label.appendChild(input);
      label.appendChild(document.createTextNode(labelText));
      this._fieldRefs[entityId] = { input, kind: "switch" };
      return label;
    }

    if (domain === "select") {
      const wrap = document.createElement("div");
      wrap.className = "field-group";
      const title = document.createElement("div");
      title.className = "field-title";
      title.textContent = labelText;
      wrap.appendChild(title);
      const select = document.createElement("select");
      select.className = "fz-select";
      select.addEventListener("change", () => {
        void this._setSelect(entityId, select.value);
      });
      wrap.appendChild(select);
      const ref = {
        input: select,
        kind: "select",
        wrap,
        titleEl: title,
        ventItems: this._currentVentItems,
      };
      this._fieldRefs[entityId] = ref;
      this._syncPlainSelect(entityId, ref);
      return wrap;
    }

    return null;
  }

  _populateSelect(ref, options, currentValue) {
    const input = ref?.input || ref?.valueInput;
    if (!input) return;
    const ui = this._ui();
    const signature = options.join("\u0000");
    if (ref.optionSignature !== signature) {
      ref.optionSignature = signature;
      if (ui && typeof ui.fillSelectElement === "function") {
        ui.fillSelectElement(input, options, currentValue);
      } else {
        input.innerHTML = "";
        for (const option of options) {
          const opt = document.createElement("option");
          opt.value = option;
          opt.textContent = option;
          input.appendChild(opt);
        }
        if (currentValue) input.value = currentValue;
      }
    } else if (currentValue && input.value !== currentValue) {
      input.value = currentValue;
    }
  }

  _syncPlainSelect(entityId, ref) {
    if (!ref?.input) return;
    const state = this._state(entityId);
    let options = state?.attributes?.options || [];
    if (!options.length) {
      options = FlairZoningCompactSettingsCard.defaultSelectOptions(entityId);
    }

    if (ref.titleEl) {
      ref.titleEl.textContent = FlairZoningCompactSettingsCard.entityLabel(
        entityId,
        state,
        ref.ventItems
      );
    }

    const unavailable = state?.state === "unavailable";
    ref.input.disabled = unavailable && !options.length;

    const nextValue =
      state?.state &&
      state.state !== "unknown" &&
      state.state !== "unavailable" &&
      state.state !== ""
        ? state.state
        : "";
    this._populateSelect(ref, options.length ? options : [nextValue || "Loading…"], nextValue);

    if (document.activeElement === ref.input) return;
  }

  async _onInheritToggle(group, inherit) {
    const ui = this._ui();
    if (ui && typeof ui.setInherit === "function") {
      await ui.setInherit(this._hass, group.sourceEntityId, inherit);
    }
    this._syncInheritGroup(group.valueEntityId);
  }

  _syncInheritGroup(valueEntityId) {
    const ref = this._fieldRefs?.[valueEntityId];
    if (!ref || ref.kind !== "inherit-group") return;

    const ui = this._ui();
    const sourceState = this._state(ref.sourceEntityId);
    const valueState = this._state(ref.valueEntityId);
    const inheriting = ui
      ? ui.isInheritingSelect(this._hass, ref.sourceEntityId)
      : String(sourceState?.state || "").startsWith("Inherit from");

    if (document.activeElement !== ref.inheritInput) {
      ref.inheritInput.checked = inheriting;
    }

    const inheritLabel = ui
      ? ui.inheritOptionLabel(this._hass, ref.sourceEntityId)
      : "Inherit from parent";
    const inheritText = ref.inheritInput.nextElementSibling;
    if (inheritText) inheritText.textContent = inheritLabel;

    const isRatio = String(ref.valueEntityId).includes("max_restriction_ratio");
    let valueEnabled = !inheriting;

    if (isRatio && !inheriting && ref.ackEntityId) {
      const ackState = this._state(ref.ackEntityId);
      const acked =
        ackState?.state === "on" ||
        (ref.ackInput && ref.ackInput.checked);
      valueEnabled = acked;
      if (ref.ackInput && document.activeElement !== ref.ackInput) {
        ref.ackInput.checked = ackState?.state === "on";
      }
    }

    ref.valueInput.disabled = !valueEnabled;
    ref.wrap.classList.toggle("disabled", inheriting);
    ref.valueInput.style.display =
      ref.valueKind === "select" && inheriting ? "none" : "";

    if (document.activeElement === ref.valueInput) return;

    if (ref.valueKind === "number") {
      let displayValue = FlairZoningCompactSettingsCard.fieldValue(
        valueState,
        ref.valueEntityId,
        this._hass
      );
      if (displayValue === "" && !inheriting && ui) {
        displayValue = ui.numericInheritFallback(this._hass, ref.valueEntityId);
      }
      ref.valueInput.value = displayValue;
      ref.valueInput.placeholder = inheriting && !displayValue ? "—" : "";
    } else if (ref.valueKind === "select" && ui && ref.valueInput) {
      let options = ui.overrideSelectOptions(this._hass, ref.sourceEntityId);
      if (!options.length) {
        options = FlairZoningCompactSettingsCard.defaultSelectOptions(
          ref.sourceEntityId
        );
      }
      const current =
        valueState?.state || sourceState?.state || options[0] || "";
      this._populateSelect(ref, options, current);
    }
  }

  async _setNumber(entityId, value) {
    if (!this._hass || value === "") return;
    await this._hass.callService("number", "set_value", {
      entity_id: entityId,
      value: Number(value),
    });
  }

  async _setSelect(entityId, option) {
    if (!this._hass || !option) return;
    await this._hass.callService("select", "select_option", {
      entity_id: entityId,
      option,
    });
  }

  async _setSwitch(entityId, on) {
    if (!this._hass) return;
    await this._hass.callService("switch", on ? "turn_on" : "turn_off", {
      entity_id: entityId,
    });
  }

  _applyFieldState(entityId, ref) {
    if (ref?.kind === "ha-entity-selector") {
      this._syncEntityMultiSelect(ref);
      return;
    }
    if (ref?.kind === "entity-multi-select") {
      this._syncEntityMultiSelect(ref);
      return;
    }
    if (ref?.kind === "inherit-group") {
      this._syncInheritGroup(entityId);
      return;
    }
    if (!ref?.input) return;
    const state = this._state(entityId);
    if (ref.kind === "switch") {
      if (document.activeElement !== ref.input && state) {
        ref.input.checked = state.state === "on";
      }
      if (String(entityId).includes("restriction_ratio_risk_acked")) {
        const ratioEntityId = entityId
          .replace("switch.", "number.")
          .replace("_restriction_ratio_risk_acked", "_max_restriction_ratio");
        this._syncInheritGroup(ratioEntityId);
      }
      return;
    }
    if (ref.kind === "select") {
      this._syncPlainSelect(entityId, ref);
    }
  }

  _syncFieldValues() {
    if (!this._hass || !this._fieldRefs) return;
    for (const [entityId, ref] of Object.entries(this._fieldRefs)) {
      this._applyFieldState(entityId, ref);
    }
  }

  async _mountSections() {
    const root = this.shadowRoot;
    if (!root) return;
    const host = root.getElementById("sections");
    if (!host) return;

    const signature = (this._sections || [])
      .map(
        (section) =>
          `${section.title}:${section.hvacModeEntityId || ""}:${(section.entities || []).join(",")}:${(section.fields || [])
            .map((field) => `${field.key}:${(field.value || []).join("|")}`)
            .join(";")}`
      )
      .join("|");

    if (this._mountSignature === signature) {
      this._syncFieldValues();
      return;
    }
    this._mountSignature = signature;
    this._fieldRefs = {};

    host.innerHTML = "";
    if (!this._sections.length) {
      host.innerHTML = '<p class="empty">No settings available.</p>';
      return;
    }

    for (const section of this._sections) {
      const details = document.createElement("details");
      details.className = "advanced";
      if (this._openSections) details.open = true;
      const summary = document.createElement("summary");
      summary.innerHTML =
        '<span class="chev" aria-hidden="true">›</span><span class="summary-label"></span>';
      summary.querySelector(".summary-label").textContent = section.title;
      details.appendChild(summary);
      if (section.hint) {
        const hint = document.createElement("p");
        hint.className = "section-hint";
        hint.textContent = section.hint;
        details.appendChild(hint);
      }
      if (section.hvacModeEntityId) {
        const lead = document.createElement("div");
        lead.className = "section-leading";
        const hvacField = this._createPlainField(section.hvacModeEntityId);
        if (hvacField) lead.appendChild(hvacField);
        details.appendChild(lead);
      }
      const gridHost = document.createElement("div");
      gridHost.className = "section-grid";
      if (section.gridMin) {
        gridHost.style.gridTemplateColumns = `repeat(auto-fit, minmax(${section.gridMin}px, 1fr))`;
      }
      details.appendChild(gridHost);
      host.appendChild(details);
      this._mountEntityGrid(gridHost, section.entities, section);
    }
  }
}

window.FlairZoningCompactSettingsCard = FlairZoningCompactSettingsCard;

if (!customElements.get(TAG)) {
  customElements.define(TAG, FlairZoningCompactSettingsCard);
} else if (window.FlairZoningUi && window.FlairZoningUi.registerCard) {
  window.FlairZoningUi.registerCard(
    TAG,
    FlairZoningCompactSettingsCard,
    CARD_BUILD
  );
}

window.customCards = window.customCards || [];
if (
  !window.customCards.some((c) => c.type === "flair-zoning-compact-settings-card")
) {
  window.customCards.push({
    type: "flair-zoning-compact-settings-card",
    name: "Flair Zoning Compact Settings",
    description: "Compact collapsible settings sections for Flair Zoning",
  });
}
})();
