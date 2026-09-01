/**
 * Shared helpers for Flair Zoning Lovelace custom cards.
 */
window.FlairZoningUi = {
  ENTITY_PREFIX: "flair_zoning_",

  selectFieldCss() {
    return `
      select.fz-select {
        cursor: pointer;
        appearance: none;
        -webkit-appearance: none;
        -moz-appearance: none;
        background-repeat: no-repeat;
        background-position: right 8px center;
        background-size: 16px;
        padding-right: 32px;
        background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='%23888' d='M7 10l5 5 5-5z'/%3E%3C/svg%3E");
      }
      select.fz-select:disabled {
        cursor: not-allowed;
        opacity: 0.65;
      }
    `;
  },

  compactSettingsHostCss() {
    return `
      .fz-compact-settings h2 {
        margin: 0 0 4px;
        font-size: 1.2rem;
      }
      .fz-compact-section {
        margin-top: 8px;
        border-top: 1px solid var(--divider-color, rgba(255, 255, 255, 0.08));
        padding-top: 8px;
      }
      .fz-compact-section:first-child {
        border-top: none;
        padding-top: 0;
        margin-top: 0;
      }
      .fz-compact-section summary {
        cursor: pointer;
        font-weight: 600;
        padding: 8px 0;
        list-style: none;
        display: flex;
        align-items: center;
        gap: 8px;
      }
      .fz-compact-section summary::-webkit-details-marker {
        display: none !important;
      }
      .fz-compact-section summary .chev {
        opacity: 0.55;
        transition: transform 0.15s ease;
        flex: 0 0 auto;
        line-height: 1;
      }
      .fz-compact-section[open] summary .chev {
        transform: rotate(90deg);
      }
      .fz-advanced-section-hint {
        font-size: 0.82rem;
        line-height: 1.45;
        opacity: 0.75;
        margin: 0 0 10px;
      }
      .fz-zone-advanced-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 12px;
        margin: 0 0 12px;
      }
      .fz-zone-field {
        display: flex;
        flex-direction: column;
        gap: 6px;
        font-size: 0.85rem;
      }
      .fz-zone-field-title {
        font-weight: 500;
        opacity: 0.95;
      }
      .fz-zone-inherit {
        display: flex;
        align-items: flex-start;
        gap: 8px;
        font-size: 0.8rem;
        line-height: 1.35;
        opacity: 0.88;
      }
      .fz-zone-input {
        width: 100%;
        box-sizing: border-box;
        padding: 6px 10px;
        border-radius: 8px;
        border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.12));
        background: var(--primary-background-color, transparent);
        color: inherit;
        font: inherit;
      }
      .fz-zone-input:disabled {
        cursor: not-allowed;
        opacity: 0.6;
      }
      ${this.selectFieldCss()}
    `;
  },

  ensureCompactSettingsHostStyles(host) {
    if (!host || host.querySelector("style[data-fz-compact-host-styles]")) return;
    const style = document.createElement("style");
    style.setAttribute("data-fz-compact-host-styles", "1");
    style.textContent = this.compactSettingsHostCss();
    host.prepend(style);
  },

  formatSelectOptionLabel(option, entityId) {
    const raw = String(option || "");
    if (raw.startsWith("Inherit from")) return raw;
    const id = String(entityId || "");
    if (id.includes("sensor_fallback")) {
      if (raw === "enabled") return "Open vents";
      if (raw === "disabled") return "Half-open vents";
    }
    if (id.includes("vent_fallback")) {
      if (raw === "enabled") return "Open remaining vents";
      if (raw === "disabled") return "Half-open remaining vents";
    }
    const labels = {
      none: "None",
      suspend_zone: "Suspend zone",
      suspend_room: "Suspend room",
      fan_only: "Fan only",
      enabled: "Enabled",
      disabled: "Disabled",
    };
    return labels[raw] || raw;
  },

  defaultSelectOptions(entityId) {
    const id = String(entityId || "");
    if (id.includes("sensor_fallback") || id.includes("vent_fallback")) {
      return ["enabled", "disabled"];
    }
    if (id.includes("open_response")) {
      return ["none", "suspend_zone", "suspend_room", "fan_only"];
    }
    if (id.includes("_hvac_mode")) {
      return ["Heat", "Cool", "Heat/Cool", "Fan", "Off", "Eco"];
    }
    if (id.includes("obstruct")) return ["Clear", "Obstructed"];
    if (id.includes("position_override")) return ["Auto", "Open", "Half", "Closed"];
    if (id.includes("_vent_") && id.includes("_position")) {
      return ["Open", "Half", "Closed"];
    }
    return [];
  },

  fillSelectElement(select, options, currentValue) {
    if (!select) return;
    select.innerHTML = "";
    for (const option of options) {
      const opt = document.createElement("option");
      if (typeof option === "object" && option != null) {
        opt.value = option.value;
        opt.textContent = option.label;
      } else {
        opt.value = option;
        opt.textContent = option;
      }
      select.appendChild(opt);
    }
    if (currentValue != null && currentValue !== "") select.value = currentValue;
  },

  entitiesByDomain(hass, domain) {
    if (!hass || !hass.states || !domain) return [];
    const prefix = `${domain}.`;
    return Object.keys(hass.states)
      .filter((entityId) => entityId.startsWith(prefix))
      .filter((entityId) => {
        const state = hass.states[entityId]?.state;
        return state !== "unavailable";
      })
      .map((entityId) => ({
        value: entityId,
        label: this.entityOptionLabel(hass, entityId),
      }))
      .sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: "base" }));
  },

  entityOptionLabel(hass, entityId) {
    const state = hass?.states?.[entityId];
    const friendly = state?.attributes?.friendly_name;
    if (friendly && friendly !== entityId) {
      return `${friendly} (${entityId})`;
    }
    return entityId;
  },

  entitySelectOptions(hass, domain, currentValue) {
    const options = [{ value: "", label: "None" }];
    const seen = new Set([""]);
    for (const entry of this.entitiesByDomain(hass, domain)) {
      if (seen.has(entry.value)) continue;
      seen.add(entry.value);
      options.push(entry);
    }
    if (currentValue && !seen.has(currentValue)) {
      options.push({
        value: currentValue,
        label: this.entityOptionLabel(hass, currentValue),
      });
    }
    return options;
  },

  entityMatchesDeviceClasses(hass, entityId, deviceClasses) {
    if (!entityId || !Array.isArray(deviceClasses) || !deviceClasses.length) {
      return true;
    }
    const state = hass?.states?.[entityId];
    const deviceClass = state?.attributes?.device_class;
    return deviceClasses.includes(deviceClass);
  },

  async ensureHaSelector() {
    if (customElements.get("ha-selector")) return;
    if (!this._haSelectorLoadPromise) {
      this._haSelectorLoadPromise = this._loadHaSelectorComponents();
    }
    await this._haSelectorLoadPromise;
  },

  async _loadHaSelectorComponents() {
    const timeoutMs = 15000;
    const waitFor = (tag) =>
      Promise.race([
        customElements.whenDefined(tag),
        new Promise((_, reject) => {
          window.setTimeout(() => reject(new Error(`Timed out loading ${tag}`)), timeoutMs);
        }),
      ]);

    if (customElements.get("ha-selector")) return;

    await waitFor("partial-panel-resolver");
    const resolver = document.createElement("partial-panel-resolver");
    const panels = {
      tmp: { url_path: "tmp", component_name: "config" },
    };
    let routerOptions;
    if (typeof resolver._getRoutes === "function") {
      routerOptions = resolver._getRoutes(panels);
    } else if (typeof resolver._updateRoutes === "function") {
      resolver.hass = { panels };
      resolver._updateRoutes();
      routerOptions = resolver.routerOptions;
    } else {
      throw new Error("partial-panel-resolver unavailable");
    }
    const loadConfig = routerOptions?.routes?.tmp?.load;
    if (typeof loadConfig !== "function") {
      throw new Error("config panel route unavailable");
    }
    await loadConfig.call(routerOptions.routes.tmp);

    await waitFor("ha-panel-config");
    const configPanel = document.createElement("ha-panel-config");
    const configRoutes = configPanel.routerOptions;
    const loadAutomation = configRoutes?.routes?.automation?.load;
    if (typeof loadAutomation !== "function") {
      throw new Error("automation route unavailable");
    }
    await loadAutomation.call(configRoutes.routes.automation);
    await waitFor("ha-selector");
  },

  roomEntitySelectorConfig(field) {
    const domain = field?.domain || "binary_sensor";
    const deviceClasses = field?.device_classes || [];
    const filter = deviceClasses.length
      ? deviceClasses.map((deviceClass) => ({ domain, device_class: deviceClass }))
      : [{ domain }];
    return {
      entity: {
        multiple: true,
        filter,
      },
    };
  },

  isEntitySelectorField(field) {
    return (
      field &&
      (field.type === "entity_selector" || field.type === "entity_multi_select")
    );
  },

  mountHaEntitySelectorField(hass, field, options = {}) {
    const { room, zone, entryId, refs } = options;
    if (!field?.key) return null;
    const wrap = document.createElement("div");
    wrap.className = "fz-zone-field fz-ha-entity-selector";

    const title = document.createElement("div");
    title.className = "fz-zone-field-title";
    title.textContent = field.label || field.key;
    wrap.appendChild(title);

    if (field.sourceEntityId) {
      const inheritRow = document.createElement("label");
      inheritRow.className = "fz-zone-inherit";
      const inheritInput = document.createElement("input");
      inheritInput.type = "checkbox";
      inheritInput.checked = this.isInheritingSelect(hass, field.sourceEntityId);
      inheritInput.addEventListener("change", () => {
        void this.setInherit(hass, field.sourceEntityId, inheritInput.checked).then(
          () => {
            this._syncHaEntitySelectorInherit(hass, ref);
          }
        );
      });
      const inheritText = document.createElement("span");
      inheritText.textContent = this.inheritOptionLabel(hass, field.sourceEntityId);
      inheritRow.appendChild(inheritInput);
      inheritRow.appendChild(inheritText);
      wrap.appendChild(inheritRow);
    }

    const host = document.createElement("div");
    host.className = "fz-ha-entity-selector-host";
    wrap.appendChild(host);

    const ref = {
      kind: "ha-entity-selector",
      field,
      room,
      zone,
      entryId,
      wrap,
      host,
      picker: null,
      titleEl: title,
      sourceEntityId: field.sourceEntityId || null,
      inheritInput: field.sourceEntityId ? wrap.querySelector("input") : null,
      inheritText: field.sourceEntityId
        ? wrap.querySelector(".fz-zone-inherit span")
        : null,
    };
    if (refs) refs[`field:${field.key}`] = ref;
    void this._populateHaEntitySelector(hass, ref);
    this._syncHaEntitySelectorInherit(hass, ref);
    return wrap;
  },

  _syncHaEntitySelectorInherit(hass, ref) {
    if (!ref?.field) return;
    const inheriting = ref.sourceEntityId
      ? this.isInheritingSelect(hass, ref.sourceEntityId)
      : false;
    if (ref.inheritInput && document.activeElement !== ref.inheritInput) {
      ref.inheritInput.checked = inheriting;
    }
    if (ref.inheritText && ref.sourceEntityId) {
      ref.inheritText.textContent = this.inheritOptionLabel(hass, ref.sourceEntityId);
    }
    const displayValue = inheriting
      ? [...(ref.field.effectiveValue || [])]
      : [...(ref.field.value || [])];
    ref.wrap.classList.toggle("disabled", inheriting);
    if (ref.picker) {
      ref.picker.disabled = inheriting;
      const current = Array.isArray(ref.picker.value)
        ? ref.picker.value
        : ref.picker.value
          ? [ref.picker.value]
          : [];
      if (JSON.stringify(current) !== JSON.stringify(displayValue)) {
        ref.picker.value = displayValue;
      }
    }
  },

  async _populateHaEntitySelector(hass, ref) {
    if (!ref?.host || !ref.field) return;
    try {
      await this.ensureHaSelector();
      if (!customElements.get("ha-selector")) {
        throw new Error("ha-selector unavailable");
      }
      let picker = ref.picker;
      if (!picker) {
        picker = document.createElement("ha-selector");
        picker.addEventListener("value-changed", (ev) => {
          const value = Array.isArray(ev.detail?.value)
            ? ev.detail.value
            : ev.detail?.value
              ? [ev.detail.value]
              : [];
          ref.field.value = value;
          void (async () => {
            if (ref.sourceEntityId) {
              await this.ensureSourceOverride(hass, ref.sourceEntityId);
            }
            await this.saveSensorAssignment(hass, ref, {
              [ref.field.key]: value,
            });
          })();
        });
        ref.host.replaceChildren(picker);
        ref.picker = picker;
      }
      picker.hass = hass;
      picker.selector = this.roomEntitySelectorConfig(ref.field);
      picker.required = false;
      picker.disabled = false;
      picker.value = [...(ref.field.value || [])];
    } catch (_err) {
      ref.host.innerHTML =
        '<div class="fz-advanced-section-hint">Entity picker unavailable — refresh the page.</div>';
    }
  },

  syncHaEntitySelectorRef(hass, ref) {
    if (!ref?.picker || !ref.field) return;
    ref.picker.hass = hass;
    this._syncHaEntitySelectorInherit(hass, ref);
  },

  async saveSensorAssignment(hass, ref, payload) {
    if (ref?.zone && !ref?.room) {
      return this.saveZoneSensors(hass, ref.zone, ref.entryId, payload);
    }
    return this.saveRoomSensors(hass, ref.room, ref.entryId, payload);
  },

  async saveRoomSensors(hass, room, entryId, payload) {
    if (!hass?.callWS || !room?.room_id) return;
    const msg = {
      type: "flair_zoning/room/save_sensors",
      room_id: room.room_id,
    };
    const entry_id = entryId || room?.entry_id || null;
    if (entry_id) msg.entry_id = entry_id;
    if (payload && Object.prototype.hasOwnProperty.call(payload, "motion_entity_ids")) {
      msg.motion_entity_ids = payload.motion_entity_ids || [];
    }
    if (
      payload &&
      Object.prototype.hasOwnProperty.call(payload, "window_door_entity_ids")
    ) {
      msg.window_door_entity_ids = payload.window_door_entity_ids || [];
    }
    return hass.callWS(msg);
  },

  async saveZoneSensors(hass, zone, entryId, payload) {
    if (!hass?.callWS || !zone?.zone_id) return;
    const msg = {
      type: "flair_zoning/zone/save_sensors",
      zone_id: zone.zone_id,
    };
    const entry_id = entryId || zone?.entry_id || null;
    if (entry_id) msg.entry_id = entry_id;
    if (payload && Object.prototype.hasOwnProperty.call(payload, "motion_entity_ids")) {
      msg.motion_entity_ids = payload.motion_entity_ids || [];
    }
    if (
      payload &&
      Object.prototype.hasOwnProperty.call(payload, "window_door_entity_ids")
    ) {
      msg.window_door_entity_ids = payload.window_door_entity_ids || [];
    }
    return hass.callWS(msg);
  },

  registerCard(tag, CardClass, buildId) {
    const refresh = (el) => {
      el._rendered = false;
      el._mountSignature = null;
      if (typeof el._renderShell === "function") el._renderShell();
      if (typeof el._load === "function") {
        void el._load();
      } else if (typeof el._mountSections === "function") {
        void el._mountSections();
      } else if (el._inner && typeof el._inner.setConfig === "function") {
        el._inner._rendered = false;
        el._inner._mountSignature = null;
        if (el._innerConfig) el._inner.setConfig(el._innerConfig);
        if (el._hass) el._inner.hass = el._hass;
      }
    };

    if (customElements.get(tag)) {
      const Existing = customElements.get(tag);
      const nextProto = CardClass.prototype;
      for (const name of Object.getOwnPropertyNames(nextProto)) {
        if (name !== "constructor") {
          Existing.prototype[name] = nextProto[name];
        }
      }
      Existing.prototype._cardBuild = buildId;
      document.querySelectorAll(tag).forEach(refresh);
      return;
    }

    CardClass.prototype._cardBuild = buildId;
    customElements.define(tag, CardClass);
  },

  entitySlug(name) {
    const slug = String(name || "unnamed")
      .trim()
      .toLowerCase()
      .replace(/[^\w\s-]/g, "")
      .replace(/[\s_-]+/g, "_")
      .replace(/^-+|-+$/g, "");
    return slug || "unnamed";
  },

  zoneSlug(zone) {
    if (!zone) return "unnamed";
    return zone.slug || this.entitySlug(zone.name);
  },

  roomSlug(room) {
    if (!room) return "unnamed";
    return room.slug || this.entitySlug(room.name);
  },

  zoneEntityId(zone, field, platform = "number") {
    const slug = this.zoneSlug(zone);
    return `${platform}.${this.ENTITY_PREFIX}zone_${slug}_${field}`;
  },

  roomEntityId(room, field, platform = "number") {
    const slug = this.roomSlug(room);
    return `${platform}.${this.ENTITY_PREFIX}room_${slug}_${field}`;
  },

  USER_OVERRIDE_REASONS: new Set([
    "manual_override",
    "user_set_point_change",
    "user",
    "user_hvac_mode_change",
    "automation",
  ]),

  numericInheritFallback(hass, entityId) {
    const id = String(entityId || "");
    if (
      !hass ||
      (!id.includes("max_restriction_ratio") &&
        !id.includes("eco_adjustment_period_minutes"))
    ) {
      return "";
    }
    const sourceId = this.pairedSourceEntity(entityId);
    if (!sourceId) return "";
    const label = this.inheritOptionLabel(hass, sourceId);
    const match = String(label).match(/\(([0-9.]+(?:e-?[0-9]+)?)/i);
    return match ? match[1] : "";
  },

  expectedZoneAdvancedEntityIds(zone) {
    const slug = this.zoneSlug(zone);
    const prefix = `${this.ENTITY_PREFIX}zone_${slug}_`;
    return [
      `number.${prefix}set_point_threshold`,
      `number.${prefix}inactive_set_point_threshold`,
      `select.${prefix}set_point_threshold_source`,
      `select.${prefix}inactive_set_point_threshold_source`,
      `select.${prefix}max_restriction_ratio_source`,
      `number.${prefix}max_restriction_ratio`,
      `number.${prefix}eco_adjustment_period_minutes`,
      `select.${prefix}eco_adjustment_period_minutes_source`,
      `select.${prefix}sensor_fallback`,
      `select.${prefix}vent_fallback`,
      `select.${prefix}open_response`,
      `select.${prefix}suspend_zone_mode`,
      `switch.${prefix}restriction_ratio_risk_acked`,
    ];
  },

  expectedRoomOverrideEntityIds(room) {
    const slug = this.roomSlug(room);
    const prefix = `${this.ENTITY_PREFIX}room_${slug}_`;
    return [
      `number.${prefix}set_point`,
      `number.${prefix}min`,
      `number.${prefix}max`,
      `number.${prefix}set_point_threshold_custom`,
      `number.${prefix}inactive_set_point_threshold_custom`,
      `select.${prefix}set_point_threshold`,
      `select.${prefix}inactive_set_point_threshold`,
      `select.${prefix}set_point_source`,
      `select.${prefix}min_source`,
      `select.${prefix}max_source`,
      `select.${prefix}sensor_fallback`,
      `select.${prefix}vent_fallback`,
      `select.${prefix}open_response`,
      `select.${prefix}motion_timeout`,
    ];
  },

  roomComfortTargetEntityIds(room) {
    const ids = this.roomEntityIds(room);
    return [ids.setPoint, ids.min, ids.max].filter(Boolean);
  },

  roomAdvancedEntityIds(room) {
    const entities = room?.entities || {};
    const skip = new Set(
      [
        entities.climate,
        (entities.status || []).find(
          (id) => id && id.startsWith("switch.") && id.includes("_active")
        ),
      ].filter(Boolean)
    );
    const ids = this.roomEntityIds(room);
    const hideSelects = new Set(
      [
        ids.thresholdSelect,
        ids.inactiveThresholdSelect,
        ids.setPointSource,
        ids.minSource,
        ids.maxSource,
      ].filter(Boolean)
    );
    const primary = [
      ...this.roomComfortTargetEntityIds(room),
      ids.threshold,
      ids.inactiveThreshold,
    ].filter(Boolean);
    const primarySet = new Set(primary);
    const comfortIds = new Set(entities.comfort || []);
    const ventIds = new Set(
      []
        .concat(entities.vents || [])
        .concat(entities.vent_covers || [])
        .concat(
          (room.vent_items || []).flatMap((item) => [
            item.cover_entity_id,
            ...(item.controls || []),
          ])
        )
        .filter(Boolean)
    );
    const candidates = this.mergeEntityIds(
      [].concat(entities.controls || []).concat(entities.fallbacks || []),
      this.expectedRoomOverrideEntityIds(room)
    );
    const rest = candidates.filter(
      (entityId) =>
        entityId &&
        !skip.has(entityId) &&
        !comfortIds.has(entityId) &&
        !ventIds.has(entityId) &&
        !primarySet.has(entityId) &&
        !hideSelects.has(entityId) &&
        !entityId.includes("_active") &&
        !entityId.includes("_temperature") &&
        (entityId.startsWith("number.") || entityId.startsWith("select."))
    );
    return primary.concat(rest);
  },

  mergeEntityIds(primary, fallback) {
    const seen = new Set();
    const result = [];
    const add = (entityId) => {
      if (!entityId || seen.has(entityId)) return;
      seen.add(entityId);
      result.push(entityId);
    };
    for (const entityId of primary || []) add(entityId);
    for (const entityId of fallback || []) add(entityId);
    return result;
  },
  ventControlLabel(entityId, ventItems, state) {
    const id = String(entityId || "");
    let control = "";
    if (id.includes("obstruct")) control = "Obstruction";
    else if (id.includes("position_override")) control = "Position override";
    else if (id.includes("_vent_") && id.includes("_position")) control = "Position";
    else return null;

    for (const [index, vent] of (ventItems || []).entries()) {
      if ((vent.controls || []).includes(id)) {
        const name = this.prettyVentName(vent.name, index + 1);
        return `${name} · ${control}`;
      }
    }

    const friendly = state?.attributes?.friendly_name;
    if (friendly) {
      const stripped = String(friendly)
        .replace(/^.*\)\s*/, "")
        .replace(/ obstruction state$/i, "")
        .replace(/ position override$/i, "")
        .replace(/ position$/i, "")
        .trim();
      const name = this.prettyVentName(stripped, 1);
      return `${name} · ${control}`;
    }
    return control;
  },

  prettyVentName(name, index) {
    const raw = String(name || "").trim();
    const numbered = raw.match(/^vent[_\s-]*([0-9]+)$/i);
    if (numbered) return `Vent ${numbered[1]}`;
    if (!raw || /^vent$/i.test(raw)) return `Vent ${index}`;
    return raw;
  },

  async createCardElement(config) {
    if (typeof window.loadCardHelpers !== "function") {
      throw new Error("loadCardHelpers unavailable");
    }
    const helpers = await window.loadCardHelpers();
    return helpers.createCardElement(config);
  },

  state(hass, entityId) {
    if (!hass || !entityId) return null;
    return hass.states[entityId] || null;
  },

  findEntity(list, fragment) {
    return (list || []).find((id) => id && id.includes(fragment)) || null;
  },

  numericState(stateObj) {
    if (!stateObj) return null;
    if (stateObj.state === "unavailable" || stateObj.state === "unknown") return null;
    const num = Number(stateObj.state);
    return Number.isNaN(num) ? null : num;
  },

  roomHasTemperature(hass, room) {
    if (!room) return false;
    if (typeof room.has_temperature === "boolean") return room.has_temperature;
    if (room.temperature_entity_id) return true;
    const entities = room.entities || {};
    const statusId = (entities.status || []).find(
      (id) => id && id.startsWith("sensor.") && id.includes("_status")
    );
    const status = this.state(hass, statusId);
    if (status?.attributes && typeof status.attributes.has_temperature === "boolean") {
      return status.attributes.has_temperature;
    }
    const role = String(
      status?.attributes?.role || room.role || ""
    ).toLowerCase();
    if (role === "actuator" || role === "manual_only") return false;
    return true;
  },

  roomEntityIds(room) {
    const entities = room.entities || {};
    const fallback = this.expectedRoomOverrideEntityIds(room);
    const findComfort = (marker, excludeInactive = false) =>
      (entities.comfort || []).find(
        (id) =>
          id &&
          id.includes(marker) &&
          (!excludeInactive || !id.includes("inactive_set_point_threshold"))
      ) ||
      fallback.find(
        (id) =>
          id.startsWith("number.") &&
          id.includes(marker) &&
          (!excludeInactive || !id.includes("inactive_set_point_threshold"))
      );
    const findControl = (marker, excludeInactive = false) =>
      (entities.controls || []).find(
        (id) =>
          id &&
          id.includes(marker) &&
          (!excludeInactive || !id.includes("inactive_set_point_threshold"))
      ) ||
      fallback.find(
        (id) =>
          id.startsWith("select.") &&
          id.includes(marker) &&
          (!excludeInactive || !id.includes("inactive_set_point_threshold"))
      );
    return {
      climate: entities.climate || null,
      setPoint: (entities.comfort || []).find(
        (id) => id && id.includes("_set_point") && !id.includes("threshold")
      ),
      min: (entities.comfort || []).find((id) => id && id.endsWith("_min")),
      max: (entities.comfort || []).find((id) => id && id.endsWith("_max")),
      threshold: findComfort("set_point_threshold", true),
      inactiveThreshold: findComfort("inactive_set_point_threshold"),
      thresholdSelect: findControl("set_point_threshold", true),
      inactiveThresholdSelect: findControl("inactive_set_point_threshold"),
      setPointSource: (entities.controls || []).find((id) =>
        id.includes("set_point_source")
      ),
      minSource: (entities.controls || []).find((id) => id.includes("min_source")),
      maxSource: (entities.controls || []).find((id) => id.includes("max_source")),
      temperature: (entities.status || []).find((id) => id.includes("_temperature")),
      active: (entities.status || []).find(
        (id) => id.startsWith("switch.") && id.includes("_active")
      ),
      userOverride: (entities.status || []).find((id) =>
        id.includes("_user_override")
      ),
      returnToAuto: (entities.status || []).find((id) =>
        id.includes("_return_to_auto")
      ),
      status: (entities.status || []).find(
        (id) => id && id.includes("_status") && !id.includes("_hvac")
      ),
    };
  },

  roomUserOverrideActive(hass, room) {
    const ids = this.roomEntityIds(room);
    const overrideState = this.state(hass, ids.userOverride);
    if (overrideState?.state === "on") return true;

    const status = this.state(hass, ids.status);
    if (status?.attributes?.user_override_active === true) return true;
    if (status?.attributes?.schedule_override_active === true) return true;
    if (status?.attributes?.override_eco_mode_active === true) return true;

    const entities = room?.entities || {};
    const reasonEntity = (entities.status || []).find(
      (id) => id && id.includes("_active_reason")
    );
    const reason = String(this.state(hass, reasonEntity)?.state || "").toLowerCase();
    const activeState = this.state(hass, ids.active);
    const isActive = String(activeState?.state || "").toLowerCase() === "on";
    if (isActive && this.USER_OVERRIDE_REASONS.has(reason)) return true;

    const holdingEntity = (entities.status || []).find(
      (id) => id && id.includes("_holding_until")
    );
    const holding = this.state(hass, holdingEntity)?.state;
    if (
      holding &&
      holding !== "unknown" &&
      holding !== "unavailable" &&
      holding !== "None" &&
      holding !== "none"
    ) {
      return true;
    }

    const bypassEntity = (entities.status || []).find(
      (id) => id && id.includes("_override_eco_mode")
    );
    if (String(this.state(hass, bypassEntity)?.state || "").toLowerCase() === "on") {
      return true;
    }

    const vents = status?.attributes?.vents;
    if (
      Array.isArray(vents) &&
      vents.some((vent) => vent && vent.position_override)
    ) {
      return true;
    }

    return false;
  },

  roomUserOverrideReasons(hass, room) {
    const ids = this.roomEntityIds(room);
    const overrideState = this.state(hass, ids.userOverride);
    const fromBinary = overrideState?.attributes?.reasons;
    if (Array.isArray(fromBinary) && fromBinary.length) return fromBinary;

    const status = this.state(hass, ids.status);
    const fromStatus = status?.attributes?.user_override_reasons;
    if (Array.isArray(fromStatus) && fromStatus.length) return fromStatus;

    const reasons = [];
    const entities = room?.entities || {};
    const reasonEntity = (entities.status || []).find(
      (id) => id && id.includes("_active_reason")
    );
    const reason = String(this.state(hass, reasonEntity)?.state || "").toLowerCase();
    const activeState = this.state(hass, ids.active);
    const isActive = String(activeState?.state || "").toLowerCase() === "on";
    if (isActive && this.USER_OVERRIDE_REASONS.has(reason)) reasons.push(reason);
    if (status?.attributes?.schedule_override_active) reasons.push("schedule_set_point");
    if (status?.attributes?.override_eco_mode_active) reasons.push("bypass_eco");
    const vents = status?.attributes?.vents;
    if (
      Array.isArray(vents) &&
      vents.some((vent) => vent && vent.position_override)
    ) {
      reasons.push("vent_position");
    }
    return reasons;
  },

  formatUserOverrideReason(reason) {
    const map = {
      manual_override: "Manual active",
      user_set_point_change: "Set-point change",
      schedule_set_point: "Schedule set-point",
      bypass_eco: "Bypass eco",
      user_thermostat: "Thermostat dial",
      vent_position: "Vent lock",
      automation: "Automation",
      user: "User",
      user_hvac_mode_change: "HVAC mode change",
    };
    const key = String(reason || "").toLowerCase();
    return map[key] || key.replace(/_/g, " ");
  },

  roomUserOverrideSummary(hass, room) {
    const reasons = this.roomUserOverrideReasons(hass, room);
    if (!reasons.length) return "Override";
    return reasons.map((reason) => this.formatUserOverrideReason(reason)).join(", ");
  },

  async returnRoomToAuto(hass, room, entryId) {
    const entry_id = entryId || room?.entry_id || null;
    if (entry_id) {
      try {
        await hass.callWS({
          type: "flair_zoning/room/return_to_auto",
          entry_id,
          room_id: room.room_id,
        });
        return;
      } catch (_err) {
        // Fall back to entity/service paths below.
      }
    }
    const ids = this.roomEntityIds(room);
    const buttonCandidates = [
      ids.returnToAuto,
      this.roomEntityId(room, "return_to_auto", "button"),
    ].filter(Boolean);
    for (const entityId of buttonCandidates) {
      const st = this.state(hass, entityId);
      if (st && st.state !== "unavailable") {
        await this.callService(hass, "button", "press", { entity_id: entityId });
        return;
      }
    }
    await this.callService(hass, "flair_zoning", "return_room_to_auto", {
      room_id: room.room_id,
    });
  },

  roomSetPoint(hass, room) {
    const ids = this.roomEntityIds(room);
    const fromNumber = this.numericState(this.state(hass, ids.setPoint));
    if (fromNumber !== null) return fromNumber;
    const entities = room.entities || {};
    const statusEntity = (entities.status || []).find(
      (id) => id && id.includes("_status")
    );
    const status = this.state(hass, statusEntity);
    if (status?.attributes?.set_point != null) {
      const num = Number(status.attributes.set_point);
      if (!Number.isNaN(num)) return num;
    }
    const climate = this.state(hass, ids.climate);
    if (climate?.attributes?.temperature != null) {
      const num = Number(climate.attributes.temperature);
      if (!Number.isNaN(num)) return num;
    }
    return null;
  },

  roomThreshold(hass, room) {
    const ids = this.roomEntityIds(room);
    const activeState = this.state(hass, ids.active);
    const isActive = String(activeState?.state || "").toLowerCase() === "on";
    const entity = isActive ? ids.threshold : ids.inactiveThreshold || ids.threshold;
    return this.numericState(this.state(hass, entity));
  },

  roomMinMax(hass, room) {
    const ids = this.roomEntityIds(room);
    const minState = this.state(hass, ids.min);
    const maxState = this.state(hass, ids.max);
    return {
      min: this.numericState(minState) ?? 65,
      max: this.numericState(maxState) ?? 80,
      step: minState?.attributes?.step ?? maxState?.attributes?.step ?? 0.5,
    };
  },

  roomTemperature(hass, room) {
    const ids = this.roomEntityIds(room);
    const fromMirror = this.numericState(this.state(hass, ids.temperature));
    if (fromMirror !== null) return fromMirror;

    const sourceId = room?.temperature_entity_id;
    if (sourceId) {
      const fromSource = this.numericState(this.state(hass, sourceId));
      if (fromSource !== null) return fromSource;
    }

    const climate = this.state(hass, ids.climate);
    if (climate?.attributes?.current_temperature != null) {
      const num = Number(climate.attributes.current_temperature);
      if (!Number.isNaN(num)) return num;
    }

    return null;
  },

  roomHumidity(hass, room) {
    const ids = this.roomEntityIds(room);
    const st = this.state(hass, ids.temperature);
    let humidity = st?.attributes?.humidity;
    if (humidity == null && room?.temperature_entity_id) {
      const source = this.state(hass, room.temperature_entity_id);
      humidity = source?.attributes?.humidity;
    }
    if (humidity == null || Number.isNaN(Number(humidity))) return null;
    return Number(humidity);
  },

  tempUnit(hass, room) {
    const ids = this.roomEntityIds(room);
    const st =
      this.state(hass, ids.temperature) ||
      this.state(hass, ids.setPoint) ||
      (room?.temperature_entity_id
        ? this.state(hass, room.temperature_entity_id)
        : null);
    return st?.attributes?.unit_of_measurement || "°F";
  },

  ventItems(room) {
    const build = window.FlairZoningRoomCards;
    if (build && typeof build.ventItems === "function") {
      return build.ventItems(room);
    }
    if (Array.isArray(room.vent_items) && room.vent_items.length) {
      return room.vent_items;
    }
    const entities = room.entities || {};
    return (entities.vent_covers || []).map((coverId, index) => ({
      name: `Vent ${index + 1}`,
      cover_entity_id: coverId,
      controls: (entities.vents || []).filter(Boolean),
    }));
  },

  coverPositionValue(hass, entityId) {
    const st = this.state(hass, entityId);
    if (!st) return 50;
    const pos = st.attributes.current_tilt_position ?? st.attributes.current_position;
    if (pos != null && !Number.isNaN(Number(pos))) return Number(pos);
    if (st.state === "open") return 100;
    if (st.state === "closed") return 0;
    return 50;
  },

  coverPositionLabel(hass, entityId) {
    const pct = this.coverPositionValue(hass, entityId);
    if (pct >= 75) return "Open";
    if (pct <= 25) return "Closed";
    return "Half";
  },

  ventStatuses(hass, room) {
    return this.ventItems(room).map((vent) => ({
      ...vent,
      position: this.coverPositionLabel(hass, vent.cover_entity_id),
      positionValue: this.coverPositionValue(hass, vent.cover_entity_id),
    }));
  },

  mountVentSettingsFields(host, entityIds, hass, ventItems) {
    if (!host || !hass) return;
    const filtered = (entityIds || []).filter((entityId) =>
      this.shouldDisplayZoneSetting(entityId)
    );
    const signature = filtered.join(",");
    if (host._fzVentSettingsSig === signature && host._fzAdvancedRefs) {
      this.syncAdvancedPanel(host, hass);
      return;
    }
    host.replaceChildren();
    if (!filtered.length) {
      host._fzVentSettingsSig = "";
      host._fzAdvancedRefs = null;
      return;
    }
    const refs = {};
    const grid = document.createElement("div");
    grid.className = "fz-vent-settings-grid";
    this._appendAdvancedEntities(grid, filtered, hass, refs, ventItems || []);
    if (!grid.children.length) {
      host._fzVentSettingsSig = "";
      host._fzAdvancedRefs = null;
      return;
    }
    host.appendChild(grid);
    host._fzVentSettingsSig = signature;
    host._fzAdvancedRefs = refs;
    this.syncAdvancedPanel(host, hass);
  },

  shortControlLabel(hass, entityId) {
    const st = this.state(hass, entityId);
    if (!st) return "Control";
    const name = String(st.attributes.friendly_name || "").toLowerCase();
    if (name.includes("obstruct")) return "Obstruction";
    if (name.includes("override")) return "Override";
    if (name.includes("position")) return "Position";
    return "Control";
  },

  formatTemp(value, unit) {
    if (value === null || value === undefined) return null;
    const num = Number(value);
    if (Number.isNaN(num)) return null;
    const suffix = unit === "°C" ? "°C" : "°F";
    return `${Math.round(num * 10) / 10}${suffix}`;
  },

  withTimeout(promise, ms, label) {
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = window.setTimeout(
        () => reject(new Error(`${label} timed out`)),
        ms
      );
    });
    return Promise.race([Promise.resolve(promise), timeout]).finally(() => {
      window.clearTimeout(timer);
    });
  },

  errorMessage(err, fallback = "Unknown error") {
    if (!err) return fallback;
    if (typeof err === "string") return err;
    if (err.message && String(err.message).trim()) return String(err.message);
    if (err.error?.message) return String(err.error.message);
    if (err.body?.message) return String(err.body.message);
    if (err.code && err.message) return `${err.code}: ${err.message}`;
    return fallback;
  },

  async callService(hass, domain, service, data) {
    return this.withTimeout(
      hass.callService(domain, service, data),
      5000,
      `${domain}.${service}`
    );
  },

  async setNumber(hass, entityId, value) {
    if (!entityId) return;
    await this.callService(hass, "number", "set_value", {
      entity_id: entityId,
      value: Number(value),
    });
  },

  async setClimateTemperature(hass, entityId, temperature) {
    if (!entityId) return;
    await this.callService(hass, "climate", "set_temperature", {
      entity_id: entityId,
      temperature: Number(temperature),
    });
  },

  async setSelectOption(hass, entityId, option) {
    if (!entityId || option == null) return;
    await this.callService(hass, "select", "select_option", {
      entity_id: entityId,
      option: String(option),
    });
  },

  async setCoverTilt(hass, entityId, position) {
    if (!entityId) return;
    await this.callService(hass, "cover", "set_cover_tilt_position", {
      entity_id: entityId,
      tilt_position: Math.round(Number(position)),
    });
  },

  selectOptions(hass, entityId) {
    const st = this.state(hass, entityId);
    return st?.attributes?.options || [];
  },

  inheritOptionLabel(hass, entityId) {
    const options = this.selectOptions(hass, entityId);
    return (
      options.find((opt) => String(opt).startsWith("Inherit from")) ||
      "Inherit from parent"
    );
  },

  isInheritingSelect(hass, entityId) {
    const st = this.state(hass, entityId);
    return String(st?.state || "").startsWith("Inherit from");
  },

  overrideSelectOptions(hass, entityId) {
    return this.selectOptions(hass, entityId).filter(
      (opt) => !String(opt).startsWith("Inherit from")
    );
  },

  async setInherit(hass, entityId, inherit) {
    if (!entityId) return;
    const options = this.selectOptions(hass, entityId);
    const inheritOpt = options.find((opt) =>
      String(opt).startsWith("Inherit from")
    );
    const overrideOpt =
      options.find((opt) => String(opt) === "Override") ||
      options.find((opt) => !String(opt).startsWith("Inherit from"));
    const option = inherit ? inheritOpt : overrideOpt;
    if (option) await this.setSelectOption(hass, entityId, option);
  },

  pairedSourceEntity(numberEntityId) {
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
  },

  resolveInheritGroup(entityId) {
    const id = String(entityId || "");
    const sourceFromNumber = this.pairedSourceEntity(entityId);
    if (sourceFromNumber) {
      return {
        valueEntityId: entityId,
        sourceEntityId: sourceFromNumber,
        valueKind: "number",
      };
    }
    if (
      id.startsWith("select.") &&
      id.includes("flair_zoning") &&
      (id.includes("sensor_fallback") ||
        id.includes("vent_fallback") ||
        id.includes("open_response") ||
        id.includes("motion_timeout") ||
        id.includes("motion_entity_source") ||
        id.includes("entry_entity_source"))
    ) {
      return {
        valueEntityId: entityId,
        sourceEntityId: entityId,
        valueKind: "select",
      };
    }
    return null;
  },

  async ensureSourceOverride(hass, entityId) {
    if (!entityId) return;
    const st = this.state(hass, entityId);
    const current = st?.state || "";
    if (String(current).toLowerCase().includes("override")) return;
    const overrideOpt = this.selectOptions(hass, entityId).find((opt) =>
      String(opt).toLowerCase().includes("override")
    );
    if (overrideOpt) {
      await this.setSelectOption(hass, entityId, overrideOpt);
    }
  },

  async ensureThresholdOverride(hass, room) {
    const ids = this.roomEntityIds(room);
    const activeState = this.state(hass, ids.active);
    const isActive = String(activeState?.state || "").toLowerCase() === "on";
    const selectEntity = isActive
      ? ids.thresholdSelect
      : ids.inactiveThresholdSelect || ids.thresholdSelect;
    await this.ensureSourceOverride(hass, selectEntity);
  },

  async ensureSetPointOverride(hass, room) {
    const ids = this.roomEntityIds(room);
    await this.ensureSourceOverride(hass, ids.setPointSource);
  },

  zoneEntityIds(zone) {
    const entities = zone.entities || {};
    return {
      hvacMode: (entities.controls || []).find((id) => id.includes("_hvac_mode")),
      fanMode: (entities.controls || []).find((id) => id.includes("_fan_mode")),
      hvacAction: (entities.status || []).find((id) => id.includes("_hvac_action")),
      linkedClimate:
        zone.climate_entity_id || entities.linked_climate || null,
    };
  },

  zoneFanMode(hass, zone) {
    const ids = this.zoneEntityIds(zone);
    const fromSelect = this.state(hass, ids.fanMode);
    if (
      fromSelect?.state &&
      fromSelect.state !== "unknown" &&
      fromSelect.state !== "unavailable"
    ) {
      return fromSelect.state;
    }
    const climate = this.state(hass, ids.linkedClimate);
    const fromClimate = climate?.attributes?.fan_mode;
    if (
      fromClimate &&
      fromClimate !== "unknown" &&
      fromClimate !== "unavailable"
    ) {
      return fromClimate;
    }
    return null;
  },

  zoneFanModeOptions(hass, zone) {
    const ids = this.zoneEntityIds(zone);
    const fromSelect = this.selectOptions(hass, ids.fanMode);
    if (fromSelect.length) return fromSelect;
    const climate = this.state(hass, ids.linkedClimate);
    return climate?.attributes?.fan_modes || [];
  },

  async setFanMode(hass, zone, fanMode) {
    const ids = this.zoneEntityIds(zone);
    const selectState = this.state(hass, ids.fanMode);
    if (
      ids.fanMode &&
      selectState?.state !== "unavailable" &&
      selectState?.state !== "unknown"
    ) {
      await this.setSelectOption(hass, ids.fanMode, fanMode);
      return;
    }
    if (ids.linkedClimate) {
      await this.callService(hass, "climate", "set_fan_mode", {
        entity_id: ids.linkedClimate,
        fan_mode: String(fanMode),
      });
    }
  },

  async setZoneFanHold(hass, zone, minutes, entryId) {
    if (!hass?.callWS || !zone?.zone_id) {
      throw new Error("Fan hold unavailable.");
    }
    const payload = {
      type: "flair_zoning/zone/fan_hold",
      zone_id: zone.zone_id,
      minutes: Number(minutes),
    };
    if (entryId) payload.entry_id = entryId;
    if (!Number.isFinite(payload.minutes) || payload.minutes <= 0) {
      throw new Error("Invalid fan hold duration.");
    }
    try {
      await this.withTimeout(hass.callWS(payload), 6000, "fan hold");
    } catch (err) {
      throw new Error(this.errorMessage(err, "Fan hold failed"));
    }
  },

  zoneHvacAction(hass, zone) {
    const ids = this.zoneEntityIds(zone);
    const sensor = this.state(hass, ids.hvacAction);
    const fromSensor = sensor && sensor.state;
    if (
      fromSensor &&
      fromSensor !== "unknown" &&
      fromSensor !== "unavailable"
    ) {
      return fromSensor;
    }
    const climate = this.state(hass, ids.linkedClimate);
    const fromClimate = climate && climate.attributes && climate.attributes.hvac_action;
    if (fromClimate) return fromClimate;
    if (climate && climate.state === "off") return "off";
    return null;
  },

  zoneHvacMode(hass, zone) {
    const ids = this.zoneEntityIds(zone);
    const fromSelect = this.state(hass, ids.hvacMode);
    if (
      fromSelect?.state &&
      fromSelect.state !== "unknown" &&
      fromSelect.state !== "unavailable"
    ) {
      return fromSelect.state;
    }
    const climate = this.state(hass, ids.linkedClimate);
    if (
      climate?.state &&
      climate.state !== "unknown" &&
      climate.state !== "unavailable"
    ) {
      return climate.state;
    }
    const stored = zone?.hvac_mode;
    if (stored && stored !== "unknown" && stored !== "unavailable") {
      return stored;
    }
    return null;
  },

  zoneRooms(zone, rooms) {
    const zoneId = zone && zone.zone_id;
    return (rooms || []).filter((room) => room && room.zone_id === zoneId);
  },

  zoneSetPointInfo(hass, zone, rooms) {
    const zoneRooms = this.zoneRooms(zone, rooms).filter((room) =>
      this.roomHasTemperature(hass, room)
    );
    const entities = [];
    const values = [];
    let unit = "°F";
    for (const room of zoneRooms) {
      const ids = this.roomEntityIds(room);
      if (ids.setPoint) entities.push(ids.setPoint);
      const value = this.roomSetPoint(hass, room);
      if (value != null) values.push(value);
      unit = this.tempUnit(hass, room) || unit;
    }
    if (!values.length) {
      return { display: null, editValue: "", entities, unit };
    }
    const min = Math.min(...values);
    const max = Math.max(...values);
    const display =
      min === max
        ? this.formatTemp(min, unit)
        : `${this.formatTemp(min, unit)}–${this.formatTemp(max, unit)}`;
    return {
      display,
      editValue: Math.round(((min + max) / 2) * 10) / 10,
      entities,
      unit,
    };
  },

  zoneComfortEditValues(hass, zone, rooms) {
    const zoneRooms = this.zoneRooms(zone, rooms).filter((room) =>
      this.roomHasTemperature(hass, room)
    );
    const midpoint = (values) => {
      if (!values.length) return "";
      const lo = Math.min(...values);
      const hi = Math.max(...values);
      return Math.round(((lo + hi) / 2) * 10) / 10;
    };
    const setPoints = [];
    const mins = [];
    const maxes = [];
    let unit = "°F";
    let step = 0.5;
    for (const room of zoneRooms) {
      const setPoint = this.roomSetPoint(hass, room);
      const bounds = this.roomMinMax(hass, room);
      if (setPoint != null) setPoints.push(setPoint);
      mins.push(bounds.min);
      maxes.push(bounds.max);
      unit = this.tempUnit(hass, room) || unit;
      step = bounds.step || step;
    }
    return {
      setPoint: midpoint(setPoints),
      min: midpoint(mins),
      max: midpoint(maxes),
      unit,
      step,
      hasRooms: zoneRooms.length > 0,
    };
  },

  roomComfortEntityIds(room) {
    const ids = this.roomEntityIds(room);
    const climate = ids.climate || (room.entities && room.entities.climate) || null;
    const prefix = String(climate || "").replace(/^climate\./, "").replace(/_climate$/, "");
    const guess = (suffix) => (prefix ? `number.${prefix}_${suffix}` : null);
    return {
      ...ids,
      climate,
      setPoint: ids.setPoint || guess("set_point"),
      min: ids.min || guess("min"),
      max: ids.max || guess("max"),
    };
  },

  mondayWeekday(date) {
    return (date.getDay() + 6) % 7;
  },

  scheduleTimeMinutes(value) {
    const parts = String(value || "00:00:00").split(":").map((part) => Number(part) || 0);
    return (parts[0] || 0) * 60 + (parts[1] || 0);
  },

  nowInHass(hass) {
    try {
      const tz = hass?.config?.time_zone;
      if (!tz) return new Date();
      const stamp = new Date().toLocaleString("en-US", { timeZone: tz });
      const parsed = new Date(stamp);
      return Number.isNaN(parsed.getTime()) ? new Date() : parsed;
    } catch (_err) {
      return new Date();
    }
  },

  blockCoversNow(block, now) {
    const days = (block.days || []).map((day) => Number(day));
    const weekday = this.mondayWeekday(now);
    const previous = (weekday + 6) % 7;
    const current = now.getHours() * 60 + now.getMinutes();
    const start = this.scheduleTimeMinutes(block.start_time);
    const end = this.scheduleTimeMinutes(block.end_time);
    if (start <= end) {
      return days.includes(weekday) && current >= start && current <= end;
    }
    if (days.includes(weekday) && current >= start) return true;
    if (days.includes(previous) && current <= end) return true;
    return false;
  },

  currentScheduleBlock(blocks, now) {
    const ordered = [...(blocks || [])].sort(
      (a, b) =>
        String(a.start_time || "").localeCompare(String(b.start_time || "")) ||
        String(a.block_id || "").localeCompare(String(b.block_id || ""))
    );
    return ordered.find((block) => this.blockCoversNow(block, now)) || null;
  },

  async applyRoomComfort(hass, room, values) {
    const ids = this.roomComfortEntityIds(room);
    const low = Number(values.min);
    const high = Number(values.max);
    const target = Number(values.setPoint);
    if ([low, high, target].some((num) => Number.isNaN(num))) {
      throw new Error("Min, set, and max must be numbers.");
    }
    if (!ids.min && !ids.max && !ids.setPoint) {
      throw new Error(`No comfort entities for ${room.name || room.room_id}`);
    }
    if (ids.min) await this.setNumber(hass, ids.min, low);
    if (ids.max) await this.setNumber(hass, ids.max, high);
    if (ids.setPoint) await this.setNumber(hass, ids.setPoint, target);
  },

  async applyCurrentScheduleComfort(hass, rooms, values, entryId) {
    const low = Number(values.min);
    const high = Number(values.max);
    const target = Number(values.setPoint);
    if (!hass?.callWS || [low, high, target].some((num) => Number.isNaN(num))) return;
    const msg = { type: "flair_zoning/schedule/list" };
    if (entryId) msg.entry_id = entryId;
    const result = await this.withTimeout(
      hass.callWS(msg),
      4000,
      "schedule list"
    );
    const listed = result?.rooms || [];
    const byId = new Map(listed.map((row) => [row.room_id, row]));
    const saved = new Set();
    const now = this.nowInHass(hass);
    for (const room of rooms) {
      const extra = byId.get(room.room_id) || {};
      const schedule = extra.schedule;
      const scheduleId = schedule?.schedule_id || extra.schedule_id;
      if (!schedule?.blocks?.length || !scheduleId || saved.has(scheduleId)) continue;
      const current = this.currentScheduleBlock(schedule.blocks, now);
      if (!current) continue;
      const blocks = schedule.blocks.map((block) =>
        block.block_id === current.block_id
          ? {
              ...block,
              set_point: target,
              set_point_heat: null,
              set_point_cool: null,
              min: low,
              max: high,
            }
          : block
      );
      const saveMsg = {
        type: "flair_zoning/schedule/save",
        room_id: room.room_id,
        schedule: {
          schedule_id: scheduleId,
          name: schedule.name || "Schedule",
          blocks,
        },
      };
      if (entryId) saveMsg.entry_id = entryId;
      await this.withTimeout(hass.callWS(saveMsg), 4000, "schedule save");
      saved.add(scheduleId);
    }
  },

  async applyZoneComfort(hass, zone, rooms, values) {
    const setPoint = Number(values.setPoint);
    const min = Number(values.min);
    const max = Number(values.max);
    if ([setPoint, min, max].some((num) => Number.isNaN(num))) {
      throw new Error("Min, set, and max must be numbers.");
    }
    const low = Math.min(min, max);
    const high = Math.max(min, max);
    const target = Math.min(high, Math.max(low, setPoint));
    const zoneRooms = this.zoneRooms(zone, rooms).filter((room) =>
      this.roomHasTemperature(hass, room)
    );
    if (!zoneRooms.length) {
      throw new Error("No rooms with a temperature sensor in this zone.");
    }
    const band = { setPoint: target, min: low, max: high };
    const errors = [];
    for (const room of zoneRooms) {
      try {
        await this.applyRoomComfort(hass, room, band);
      } catch (err) {
        errors.push(`${room.name || room.room_id}: ${err?.message || err}`);
      }
    }
    this.applyCurrentScheduleComfort(hass, zoneRooms, band, values.entryId).catch(
      () => {}
    );
    if (errors.length === zoneRooms.length) {
      throw new Error(errors.join(" "));
    }
  },

  async applyZoneSetPoint(hass, zone, rooms, value) {
    const numeric = Number(value);
    if (Number.isNaN(numeric)) return;
    const zoneRooms = this.zoneRooms(zone, rooms);
    for (const room of zoneRooms) {
      if (!this.roomHasTemperature(hass, room)) continue;
      const ids = this.roomEntityIds(room);
      if (!ids.setPoint) continue;
      await this.ensureSetPointOverride(hass, room);
      await this.setNumber(hass, ids.setPoint, numeric);
    }
  },

  openMoreInfo(host, entityId) {
    if (!host || !entityId) {
      return false;
    }
    host.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      })
    );
    return true;
  },

  shouldDisplayZoneSetting(entityId) {
    if (!entityId) return false;
    const domain = String(entityId).split(".")[0];
    if (!["number", "select", "switch"].includes(domain)) return false;
    const id = String(entityId);
    if (
      id.includes("_source") &&
      (id.includes("set_point_threshold") ||
        id.includes("inactive_set_point_threshold") ||
        id.includes("max_restriction_ratio") ||
        id.includes("eco_adjustment_period") ||
        id.includes("_set_point_source") ||
        id.includes("_min_source") ||
        id.includes("_max_source"))
    ) {
      return false;
    }
    if (id.includes("restriction_ratio_risk_acked")) return false;
    return true;
  },

  sortZoneSettings(entityIds) {
    const rank = (entityId) => {
      const id = String(entityId || "");
      if (id.includes("set_point_threshold") && !id.includes("inactive")) return 10;
      if (id.includes("inactive_set_point_threshold")) return 20;
      if (id.includes("max_restriction_ratio")) return 15;
      if (id.includes("eco_adjustment_period")) return 18;
      if (id.includes("sensor_fallback")) return 30;
      if (id.includes("vent_fallback")) return 31;
      if (id.includes("open_response")) return 32;
      return 100;
    };
    return (entityIds || [])
      .slice()
      .sort((a, b) => rank(a) - rank(b) || String(a).localeCompare(String(b)));
  },

  zoneAdvancedEntityIds(zone) {
    const entities = zone?.entities || {};
    const seen = new Set();
    const result = [];
    const add = (entityId) => {
      if (!this.shouldDisplayZoneSetting(entityId)) return;
      if (seen.has(entityId)) return;
      seen.add(entityId);
      result.push(entityId);
    };
    for (const entityId of entities.controls || []) {
      if (
        entityId &&
        !entityId.includes("_hvac_mode") &&
        !entityId.includes("_fan_mode")
      ) {
        add(entityId);
      }
    }
    for (const entityId of entities.fallbacks || []) add(entityId);
    for (const entityId of entities.safety || []) {
      if (entityId && !String(entityId).includes("structure_manual_ok")) add(entityId);
    }
    for (const entityId of this.expectedZoneAdvancedEntityIds(zone)) add(entityId);
    return this.sortZoneSettings(result);
  },

  zoneSettingLabel(entityId) {
    const id = String(entityId || "");
    if (id.includes("inactive_set_point_threshold")) return "Inactive set point threshold";
    if (id.includes("set_point_threshold")) return "Active set point threshold";
    if (id.includes("max_restriction_ratio")) return "Max restriction ratio";
    if (id.includes("eco_adjustment_period")) return "Eco adjustment period (minutes)";
    if (id.includes("sensor_fallback")) return "If temperature sensor goes offline";
    if (id.includes("vent_fallback")) return "If a smart vent goes offline";
    if (id.includes("open_response")) return "Open response";
    if (id.includes("motion_timeout")) return "Motion timeout";
    if (id.includes("motion_enabled")) return "Motion-based active mode";
    if (id.includes("suspend_zone_mode")) return "Suspend zone thermostat mode";
    return id.split(".").pop().replace(/_/g, " ");
  },

  pairedAckEntity(ratioEntityId) {
    const id = String(ratioEntityId || "");
    if (!id.includes("max_restriction_ratio")) return null;
    return id
      .replace("number.", "switch.")
      .replace("_max_restriction_ratio", "_restriction_ratio_risk_acked");
  },

  zoneSettingValue(state, entityId, hass) {
    if (
      state &&
      state.state !== "unavailable" &&
      state.state !== "unknown" &&
      state.state !== ""
    ) {
      return String(state.state);
    }
    return this.numericInheritFallback(hass, entityId);
  },

  settingLabel(entityId, ventItems, hass) {
    const ventLabel = this.ventControlLabel(entityId, ventItems || []);
    if (ventLabel) return ventLabel;
    const id = String(entityId || "");
    if (id.includes("_set_point") && !id.includes("threshold")) return "Set point";
    if (id.endsWith("_min") || id.match(/[_\.]min$/)) return "Min";
    if (id.endsWith("_max") || id.match(/[_\.]max$/)) return "Max";
    if (id.includes("position_override")) return "Position override";
    if (id.includes("obstruct")) return "Obstruction";
    return this.zoneSettingLabel(entityId);
  },

  roomVentAdvancedEntityIds(room) {
    const ids = [];
    const add = (entityId) => {
      if (entityId && !ids.includes(entityId)) ids.push(entityId);
    };
    for (const vent of room?.vent_items || []) {
      for (const controlId of vent.controls || []) add(controlId);
    }
    for (const entityId of room?.entities?.vents || []) add(entityId);
    return ids.filter((entityId) => this.shouldDisplayZoneSetting(entityId));
  },

  coverIdFromControl(entityId) {
    const id = String(entityId || "").trim();
    if (id.startsWith("cover.")) return id;
    const obstructed = id.match(/^select\.flair_zoning_vent_(.+)_obstruction_state$/);
    if (obstructed) return `cover.${obstructed[1]}`;
    const override = id.match(/^select\.flair_zoning_vent_(.+)_position_override$/);
    if (override) return `cover.${override[1]}`;
    return "";
  },

  isVentOverrideEntity(entityId) {
    const id = String(entityId || "");
    return id.includes("obstruct") || id.includes("position_override");
  },

  resolveVentControls(room, ventRow) {
    const cover = String(ventRow?.cover_entity_id || ventRow?.entity || "").trim();
    const pick = (controls) =>
      (controls || []).filter(
        (entityId) =>
          this.isVentOverrideEntity(entityId) &&
          this.shouldDisplayZoneSetting(entityId)
      );

    const direct = pick(ventRow?.controls);
    if (direct.length) return direct;

    for (const item of room?.vent_items || []) {
      const itemCover = String(item.cover_entity_id || item.entity || "").trim();
      if (itemCover && itemCover === cover) {
        const matched = pick(item.controls);
        if (matched.length) return matched;
      }
    }

    const fromEntities = [];
    for (const entityId of room?.entities?.vents || []) {
      if (
        this.coverIdFromControl(entityId) === cover &&
        this.isVentOverrideEntity(entityId) &&
        this.shouldDisplayZoneSetting(entityId)
      ) {
        fromEntities.push(entityId);
      }
    }
    return fromEntities;
  },

  ventOverrideHint() {
    return "Obstruction marks a vent as blocked for back-pressure calculations. Position override locks the vent to Open, Half, or Closed instead of automatic zoning — set back to Auto to release.";
  },

  ventOverrideEntityIds(ventItem, room) {
    if (room) return this.resolveVentControls(room, ventItem);
    return (ventItem?.controls || []).filter((entityId) => {
      const id = String(entityId || "");
      return (
        this.shouldDisplayZoneSetting(entityId) &&
        (id.includes("obstruct") || id.includes("position_override"))
      );
    });
  },

  ventOverrideFieldLabel(entityId) {
    const id = String(entityId || "");
    if (id.includes("position_override")) return "Position override";
    if (id.includes("obstruct")) return "Obstruction";
    return this.zoneSettingLabel(entityId);
  },

  mountVentOverrideColumn(host, ventItem, hass, room) {
    if (!host || !hass) return {};
    const entityIds = this.resolveVentControls(room, ventItem);
    host.replaceChildren();
    if (!entityIds.length) {
      host.hidden = true;
      return {};
    }
    host.hidden = false;
    host.className = "fz-vent-overrides-col";
    const refs = {};
    for (const entityId of entityIds) {
      const field = this._createVentOverrideField(hass, entityId, refs);
      if (field) host.appendChild(field);
    }
    if (!host.childElementCount) {
      host.hidden = true;
      return {};
    }
    this._syncZoneAdvancedRefs(hass, refs);
    return refs;
  },

  _createVentOverrideField(hass, entityId, refs) {
    const domain = String(entityId).split(".")[0];
    if (domain !== "select") return null;
    const wrap = document.createElement("div");
    wrap.className = "fz-zone-field";
    const title = document.createElement("div");
    title.className = "fz-zone-field-title";
    title.textContent = this.ventOverrideFieldLabel(entityId);
    wrap.appendChild(title);
    const select = document.createElement("select");
    select.className = "fz-zone-input fz-select";
    select.addEventListener("change", () => {
      void this.setSelectOption(hass, entityId, select.value);
    });
    wrap.appendChild(select);
    refs[entityId] = { kind: "select", input: select, titleEl: title };
    return wrap;
  },

  roomAdvancedSections(room) {
    const sections = [];
    const motionItems = room?.motion_items || {};
    const motionSource = motionItems.motion_entity_source_entity || null;
    const entrySource = motionItems.entry_entity_source_entity || null;
    const sensorFields = [
      {
        key: "motion_entity_ids",
        label: "Motion sensors",
        type: "entity_selector",
        domain: "binary_sensor",
        device_classes: ["motion", "occupancy"],
        ...(motionSource ? { sourceEntityId: motionSource } : {}),
        value: (room?.motion_entity_ids || []).filter(Boolean),
        effectiveValue: (room?.effective_motion_entity_ids || []).filter(Boolean),
      },
      {
        key: "window_door_entity_ids",
        label: "Entry sensors",
        type: "entity_selector",
        domain: "binary_sensor",
        device_classes: ["door", "window"],
        ...(entrySource ? { sourceEntityId: entrySource } : {}),
        value: (room?.window_door_entity_ids || []).filter(Boolean),
        effectiveValue: (room?.effective_window_door_entity_ids || []).filter(Boolean),
      },
    ];
    sections.push({
      title: "Sensor overrides",
      entities: [],
      fields: sensorFields,
    });

    const motionEntities = [
      motionItems.motion_enabled_entity,
      motionItems.motion_timeout_entity,
    ].filter((entityId) => entityId && this.shouldDisplayZoneSetting(entityId));
    sections.push({
      title: "Active mode & motion",
      entities: motionEntities,
      fields: [],
    });

    const roomEntities = (this.roomAdvancedEntityIds(room) || []).filter((entityId) =>
      this.shouldDisplayZoneSetting(entityId)
    );
    if (roomEntities.length) {
      sections.push({ title: "Room overrides", entities: roomEntities });
    }

    const sensorItems = room?.window_door_items || [];
    for (const item of sensorItems) {
      const controls = (item.controls || []).filter((entityId) =>
        this.shouldDisplayZoneSetting(entityId)
      );
      if (!controls.length) continue;
      const label = item.name || item.sensor_entity_id || "Window/door";
      sections.push({ title: `${label} — open response`, entities: controls });
    }
    return sections;
  },

  zoneAdvancedSections(zone) {
    const sensorItems = zone?.sensor_items || {};
    const sensorFields = [
      {
        key: "motion_entity_ids",
        label: "Motion sensors",
        type: "entity_selector",
        domain: "binary_sensor",
        device_classes: ["motion", "occupancy"],
        sourceEntityId: sensorItems.motion_entity_source_entity,
        value: (zone?.motion_entity_ids || []).filter(Boolean),
        effectiveValue: (zone?.effective_motion_entity_ids || []).filter(Boolean),
      },
      {
        key: "window_door_entity_ids",
        label: "Entry sensors",
        type: "entity_selector",
        domain: "binary_sensor",
        device_classes: ["door", "window"],
        sourceEntityId: sensorItems.entry_entity_source_entity,
        value: (zone?.window_door_entity_ids || []).filter(Boolean),
        effectiveValue: (zone?.effective_window_door_entity_ids || []).filter(Boolean),
      },
    ];
    const policyEntities = this.zoneAdvancedEntityIds(zone);
    const sections = [
      {
        title: "Sensor overrides",
        entities: [],
        fields: sensorFields,
      },
    ];
    if (policyEntities.length) {
      sections.push({ title: "Zone overrides", entities: policyEntities });
    }
    return sections;
  },

  mountZoneAdvancedPanel(host, zone, hass, options = {}) {
    const entityIds = this.zoneAdvancedEntityIds(zone);
    this.mountAdvancedPanel(
      host,
      {
        sections: entityIds.length ? [{ entities: entityIds }] : [],
        open: options.open,
        onToggle: options.onToggle,
      },
      hass
    );
  },

  mountRoomAdvancedPanel(host, room, hass, options = {}) {
    this.mountCompactSettingsSections(
      host,
      {
        bare: true,
        room,
        entry_id: options.entry_id || room?.entry_id || null,
        sections: this.roomAdvancedSections(room),
        open: options.open,
      },
      hass
    );
  },

  mountCompactSettingsCard(host, config, hass) {
    if (!host || !hass) return;
    const sections = (config?.sections || []).filter(
      (section) => Array.isArray(section.entities) && section.entities.length
    );
    if (!sections.length) return;

    host.replaceChildren();
    this.ensureCompactSettingsHostStyles(host);
    const card = document.createElement("div");
    card.className = "fz-compact-settings-card";
    host.appendChild(card);
    this.mountCompactSettingsSections(card, { ...(config || {}), sections }, hass);
    host._fzAdvancedRefs = card._fzAdvancedRefs || null;
    host._fzCompactSignature = card._fzCompactSignature || "";
    if (!card.querySelector(".fz-zone-field, .fz-zone-inherit")) {
      host.replaceChildren();
      host._fzAdvancedRefs = null;
      host._fzCompactSignature = "";
    }
  },

  mountCompactSettingsSections(host, config, hass) {
    if (!host || !hass) return;
    const sections = (config?.sections || []).filter(
      (section) =>
        (Array.isArray(section.entities) && section.entities.length) ||
        (Array.isArray(section.fields) && section.fields.length)
    );
    const signature = sections
      .map(
        (section) =>
          `${section.title || ""}:${(section.entities || []).join(",")}:${(section.fields || [])
            .map((field) => `${field.key}:${(field.value || []).join("|")}`)
            .join(";")}:${(section.ventItems || []).length}`
      )
      .join("|");

    if (
      host._fzCompactSignature === signature &&
      host._fzAdvancedRefs &&
      host.querySelector(".fz-compact-settings")
    ) {
      this.syncAdvancedPanel(host, hass);
      return;
    }

    host.replaceChildren();
    if (!sections.length) {
      host._fzCompactSignature = "";
      host._fzAdvancedRefs = null;
      return;
    }

    const wrap = document.createElement("div");
    wrap.className = "fz-compact-settings";
    if (config.title && !config.bare) {
      const heading = document.createElement("h2");
      heading.textContent = config.title;
      wrap.appendChild(heading);
    }

    const refs = {};
    for (const section of sections) {
      const details = document.createElement("details");
      details.className = "fz-compact-section";
      if (config.open === true) details.open = true;
      const summary = document.createElement("summary");
      summary.innerHTML =
        '<span class="chev" aria-hidden="true">›</span><span class="label"></span>';
      summary.querySelector(".label").textContent = section.title || "Settings";
      details.appendChild(summary);
      if (section.hint) {
        const hint = document.createElement("div");
        hint.className = "fz-advanced-section-hint";
        hint.textContent = section.hint;
        details.appendChild(hint);
      }
      const grid = document.createElement("div");
      grid.className = "fz-zone-advanced-grid";
      details.appendChild(grid);
      this._appendRoomSensorFields(
        grid,
        section.fields || [],
        hass,
        refs,
        config.room,
        config.zone,
        config.entry_id
      );
      this._appendAdvancedEntities(
        grid,
        section.entities,
        hass,
        refs,
        section.ventItems || []
      );
      wrap.appendChild(details);
    }

    if (
      !wrap.querySelector(
        ".fz-zone-field, .fz-zone-inherit, .fz-ha-entity-selector"
      )
    ) {
      host._fzCompactSignature = "";
      host._fzAdvancedRefs = null;
      return;
    }

    host.appendChild(wrap);
    host._fzCompactSignature = signature;
    host._fzAdvancedRefs = refs;
    this.syncAdvancedPanel(host, hass);
  },

  mountAdvancedPanel(host, config, hass) {
    if (!host || !hass) return;
    const sections = (config?.sections || []).filter(
      (section) => Array.isArray(section.entities) && section.entities.length
    );
    const signature = sections
      .map(
        (section) =>
          `${section.title || ""}:${(section.entities || []).join(",")}:${(section.ventItems || []).length}`
      )
      .join("|");

    if (
      host._fzAdvancedSignature === signature &&
      host.querySelector(".fz-zone-advanced") &&
      host._fzAdvancedRefs
    ) {
      this.syncAdvancedPanel(host, hass);
      return;
    }

    host.replaceChildren();
    if (!sections.length) {
      host._fzAdvancedSignature = "";
      host._fzAdvancedRefs = null;
      return;
    }

    const details = document.createElement("details");
    details.className = "fz-zone-advanced";
    details.open = config.open === true;
    details.addEventListener("toggle", () => {
      if (typeof config.onToggle === "function") {
        config.onToggle(details.open);
      }
    });
    const summary = document.createElement("summary");
    summary.innerHTML =
      '<span class="chev" aria-hidden="true">›</span><span>Advanced</span>';
    details.appendChild(summary);

    const refs = {};
    for (const section of sections) {
      if (section.title) {
        const heading = document.createElement("div");
        heading.className = "fz-advanced-section-title";
        heading.textContent = section.title;
        details.appendChild(heading);
      }
      if (section.hint) {
        const hint = document.createElement("div");
        hint.className = "fz-advanced-section-hint";
        hint.textContent = section.hint;
        details.appendChild(hint);
      }
      const grid = document.createElement("div");
      grid.className = "fz-zone-advanced-grid";
      details.appendChild(grid);
      this._appendAdvancedEntities(
        grid,
        section.entities,
        hass,
        refs,
        section.ventItems || []
      );
    }

    if (!details.querySelector(".fz-zone-field, .fz-zone-inherit")) {
      host.replaceChildren();
      return;
    }

    host.appendChild(details);
    host._fzAdvancedSignature = signature;
    host._fzAdvancedRefs = refs;
    this.syncAdvancedPanel(host, hass);
  },

  syncZoneAdvancedPanel(host, hass) {
    this.syncAdvancedPanel(host, hass);
  },

  syncAdvancedPanel(host, hass) {
    if (!host?._fzAdvancedRefs || !hass) return;
    this._syncZoneAdvancedRefs(hass, host._fzAdvancedRefs);
  },

  _appendRoomSensorFields(container, fields, hass, refs, room, zone, entryId) {
    for (const field of fields || []) {
      if (!this.isEntitySelectorField(field)) continue;
      const wrap = this.mountHaEntitySelectorField(hass, field, {
        room,
        zone,
        entryId,
        refs,
      });
      if (wrap) container.appendChild(wrap);
    }
  },

  _appendAdvancedEntities(container, entityIds, hass, refs, ventItems) {
    const seen = new Set();
    refs._currentVentItems = ventItems || [];
    for (const entityId of entityIds || []) {
      const group = this.resolveInheritGroup(entityId);
      if (group) {
        if (seen.has(group.valueEntityId)) continue;
        seen.add(group.valueEntityId);
        const field = this._createZoneInheritField(hass, group, refs);
        if (field) container.appendChild(field);
        continue;
      }
      if (seen.has(entityId)) continue;
      seen.add(entityId);
      const field = this._createZonePlainField(hass, entityId, refs);
      if (field) container.appendChild(field);
    }
    refs._currentVentItems = [];
  },

  _createZoneInheritField(hass, group, refs) {
    const { valueEntityId, sourceEntityId, valueKind } = group;
    const valueState = this.state(hass, valueEntityId);
    const inheriting = this.isInheritingSelect(hass, sourceEntityId);
    const isRatio = String(valueEntityId).includes("max_restriction_ratio");
    const ackEntityId = isRatio ? this.pairedAckEntity(valueEntityId) : null;

    const wrap = document.createElement("div");
    wrap.className = "fz-zone-field";

    const title = document.createElement("div");
    title.className = "fz-zone-field-title";
    title.textContent = this.settingLabel(
      valueEntityId,
      refs._currentVentItems,
      hass
    );
    wrap.appendChild(title);

    const inheritRow = document.createElement("label");
    inheritRow.className = "fz-zone-inherit";
    const inheritInput = document.createElement("input");
    inheritInput.type = "checkbox";
    inheritInput.checked = inheriting;
    inheritInput.addEventListener("change", () => {
      void this.setInherit(hass, sourceEntityId, inheritInput.checked).then(() => {
        this._syncZoneAdvancedRefs(hass, refs);
      });
    });
    inheritRow.appendChild(inheritInput);
    const inheritText = document.createElement("span");
    inheritText.textContent = this.inheritOptionLabel(hass, sourceEntityId);
    inheritRow.appendChild(inheritText);
    wrap.appendChild(inheritRow);

    let valueInput;
    if (valueKind === "number") {
      valueInput = document.createElement("input");
      valueInput.type = "number";
      valueInput.className = "fz-zone-input";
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
      const seedValue = this.zoneSettingValue(valueState, valueEntityId, hass);
      if (seedValue !== "") valueInput.value = seedValue;
      valueInput.addEventListener("change", () => {
        void this.setNumber(hass, valueEntityId, Number(valueInput.value)).then(() => {
          this._syncZoneAdvancedRefs(hass, refs);
        });
      });
    } else {
      valueInput = document.createElement("select");
      valueInput.className = "fz-zone-input fz-select";
      valueInput.addEventListener("change", () => {
        void this.setSelectOption(hass, valueEntityId, valueInput.value).then(() => {
          this._syncZoneAdvancedRefs(hass, refs);
        });
      });
    }
    wrap.appendChild(valueInput);

    let ackInput = null;
    if (ackEntityId) {
      const ackRow = document.createElement("label");
      ackRow.className = "fz-zone-inherit";
      ackInput = document.createElement("input");
      ackInput.type = "checkbox";
      ackInput.addEventListener("change", () => {
        void this.callService(hass, "switch", ackInput.checked ? "turn_on" : "turn_off", {
          entity_id: ackEntityId,
        }).then(() => {
          this._syncZoneAdvancedRefs(hass, refs);
        });
      });
      ackRow.appendChild(ackInput);
      ackRow.appendChild(
        document.createTextNode("Acknowledge restriction ratio risk")
      );
      wrap.appendChild(ackRow);
      refs[ackEntityId] = { kind: "switch", input: ackInput };
    }

    refs[valueEntityId] = {
      kind: "inherit-group",
      wrap,
      inheritInput,
      inheritText,
      valueInput,
      valueEntityId,
      sourceEntityId,
      valueKind,
      ackEntityId,
      ackInput,
    };
    return wrap;
  },

  _createZonePlainField(hass, entityId, refs) {
    const state = this.state(hass, entityId);
    const domain = String(entityId).split(".")[0];
    const labelText = this.settingLabel(entityId, refs._currentVentItems, hass);

    if (domain === "switch") {
      const label = document.createElement("label");
      label.className = "fz-zone-inherit";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = state?.state === "on";
      input.addEventListener("change", () => {
        void this.callService(hass, "switch", input.checked ? "turn_on" : "turn_off", {
          entity_id: entityId,
        });
      });
      label.appendChild(input);
      label.appendChild(document.createTextNode(labelText));
      refs[entityId] = { kind: "switch", input };
      return label;
    }

    if (domain === "select") {
      const wrap = document.createElement("div");
      wrap.className = "fz-zone-field";
      const title = document.createElement("div");
      title.className = "fz-zone-field-title";
      title.textContent = labelText;
      wrap.appendChild(title);
      const select = document.createElement("select");
      select.className = "fz-zone-input fz-select";
      select.addEventListener("change", () => {
        void this.setSelectOption(hass, entityId, select.value);
      });
      wrap.appendChild(select);
      refs[entityId] = { kind: "select", input: select, titleEl: title };
      return wrap;
    }

    return null;
  },

  _syncZoneAdvancedRefs(hass, refs) {
    for (const [entityId, ref] of Object.entries(refs || {})) {
      if (!ref || typeof ref !== "object" || !ref.kind) continue;
      if (ref.kind === "ha-entity-selector") {
        this.syncHaEntitySelectorRef(hass, ref);
        continue;
      }
      if (ref.kind === "switch") {
        if (document.activeElement === ref.input) continue;
        const state = this.state(hass, entityId);
        ref.input.checked = state?.state === "on";
        continue;
      }
      if (ref.kind === "select") {
        if (document.activeElement === ref.input) continue;
        const state = this.state(hass, entityId);
        let options = state?.attributes?.options || [];
        if (!options.length) options = this.defaultSelectOptions(entityId);
        this.fillSelectElement(
          ref.input,
          options.map((opt) => ({
            value: opt,
            label: this.formatSelectOptionLabel(opt, entityId),
          })),
          state?.state || ""
        );
        continue;
      }
      if (ref.kind === "inherit-group") {
        const inheriting = this.isInheritingSelect(hass, ref.sourceEntityId);
        if (document.activeElement !== ref.inheritInput) {
          ref.inheritInput.checked = inheriting;
        }
        if (ref.inheritText) {
          ref.inheritText.textContent = this.inheritOptionLabel(hass, ref.sourceEntityId);
        }

        const isRatio = String(ref.valueEntityId).includes("max_restriction_ratio");
        let valueEnabled = !inheriting;
        if (isRatio && !inheriting && ref.ackEntityId) {
          const ackState = this.state(hass, ref.ackEntityId);
          const acked = ackState?.state === "on" || (ref.ackInput && ref.ackInput.checked);
          valueEnabled = acked;
          if (ref.ackInput && document.activeElement !== ref.ackInput) {
            ref.ackInput.checked = ackState?.state === "on";
          }
        }

        ref.valueInput.disabled = !valueEnabled;
        ref.wrap.classList.toggle("disabled", inheriting);
        if (document.activeElement === ref.valueInput) continue;

        if (ref.valueKind === "number") {
          const valueState = this.state(hass, ref.valueEntityId);
          let displayValue = this.zoneSettingValue(
            valueState,
            ref.valueEntityId,
            hass
          );
          if (displayValue === "" && !inheriting) {
            displayValue = this.numericInheritFallback(hass, ref.valueEntityId);
          }
          ref.valueInput.value = displayValue;
        } else if (ref.valueKind === "select") {
          let options = this.overrideSelectOptions(hass, ref.sourceEntityId);
          if (!options.length) options = this.defaultSelectOptions(ref.sourceEntityId);
          const valueState = this.state(hass, ref.valueEntityId);
          const sourceState = this.state(hass, ref.sourceEntityId);
          const current =
            valueState?.state || sourceState?.state || options[0] || "";
          this.fillSelectElement(
            ref.valueInput,
            options.map((opt) => ({
              value: opt,
              label: this.formatSelectOptionLabel(opt, ref.sourceEntityId),
            })),
            current
          );
        }
      }
    }
  },
};

if (!customElements.get("flair-zoning-ui-helpers")) {
  customElements.define("flair-zoning-ui-helpers", class extends HTMLElement {});
}
