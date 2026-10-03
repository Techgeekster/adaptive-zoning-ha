/**
 * Flair Zoning Lovelace strategies (Keymaster-style).
 *
 * Auto-registered as a Lovelace module resource — no manual Resources step
 * in storage mode.
 *
 * Dashboard strategy (full app or one template):
 *   strategy:
 *     type: flair_zoning
 *     template: app | home | scheduling | global_settings | settings | room | zone | charting
 *     room: Office          # friendly name (room / room_settings templates)
 *     zone: Main Floor      # friendly name (zone template)
 *
 * View strategy (single view on an existing dashboard):
 *   strategy:
 *     type: custom:flair_zoning
 *     template: home | scheduling | global_settings | settings | room | room_settings | zone | charting
 *     room: Office
 *     zone: Main Floor
 *
 * Section strategy (embed one block in any view):
 *   strategy:
 *     type: custom:flair_zoning
 *     template: home | scheduling | global_settings | settings | room | room_settings | zone
 *     room: Office
 */

(function () {
  const DOMAIN = "flair_zoning";
  const NOT_RUNNING = "NOT_RUNNING";
  const FILES_BASE = "/flair_zoning_files";
  const FILES_VERSION = "0.3.241";
  const LOADER_VERSION = "0.3.235";

  function filesVersion() {
    return window.__FLAIR_ZONING_CORE_VERSION || FILES_VERSION;
  }

  const SCRIPT_CLASS_FALLBACKS = {
    "flair-zoning-compact-settings-card": "FlairZoningCompactSettingsCard",
    "flair-zoning-global-settings-card": "FlairZoningGlobalSettingsCard",
    "flair-zoning-vent-control": "FlairZoningVentControl",
    "flair-zoning-app-card": "FlairZoningAppCard",
  };

  function defineScriptElement(tag) {
    if (customElements.get(tag)) return true;
    const className = SCRIPT_CLASS_FALLBACKS[tag];
    const CardClass = className ? window[className] : null;
    if (!CardClass) return false;
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.registerCard === "function") {
      ui.registerCard(tag, CardClass, filesVersion());
    } else {
      customElements.define(tag, CardClass);
    }
    return Boolean(customElements.get(tag));
  }

  function ensureScript(tag, src) {
    const url = src.includes("?") ? src : `${src}?v=${filesVersion()}`;
    const base = src.split("?")[0];
    const resolved = new URL(url, window.location.origin).href;
    const executed =
      window.__flairZoningScriptExecuted ||
      (window.__flairZoningScriptExecuted = {});

    document.querySelectorAll(`script[src^="${base}"]`).forEach((entry) => {
      if (entry.src !== resolved) entry.remove();
    });

    const state =
      window.__flairZoningScriptState ||
      (window.__flairZoningScriptState = {});

    if (executed[resolved] && customElements.get(tag)) {
      defineScriptElement(tag);
      state[tag] = url;
      return Promise.resolve();
    }

    if (state[tag] === url && customElements.get(tag)) {
      executed[resolved] = true;
      return Promise.resolve();
    }

    const finish = () => {
      defineScriptElement(tag);
      state[tag] = url;
      executed[resolved] = true;
    };

    const load = () => {
      const existing = document.querySelector(`script[src="${url}"]`);
      const defined = customElements.whenDefined(tag);
      const timeout = new Promise((resolve) => window.setTimeout(resolve, 2500));
      if (existing) {
        if (executed[resolved]) {
          return Promise.resolve().then(finish);
        }
        return Promise.race([defined, timeout]).then(finish);
      }
      return new Promise((resolve) => {
        const script = document.createElement("script");
        script.src = url;
        script.onload = () => {
          Promise.race([defined, timeout]).then(() => {
            finish();
            resolve();
          });
        };
        script.onerror = () => {
          finish();
          resolve();
        };
        document.head.appendChild(script);
      });
    };

    return Promise.race([
      load(),
      new Promise((resolve) => window.setTimeout(resolve, 8000)),
    ]).then(finish);
  }

  /** Use full viewport width — do not cap at a fixed pixel max. */
  function wideViewStyle() {
    return `
      :host {
        max-width: none !important;
        width: 100% !important;
      }
      #view,
      hui-view,
      hui-panel-view,
      hui-masonry-view,
      hui-sidebar-view,
      hui-view-container,
      hui-root,
      .layout,
      .container,
      .view,
      .cards,
      #main,
      .content,
      ha-app-layout {
        max-width: none !important;
        width: 100% !important;
      }
      #view {
        padding-left: 8px !important;
        padding-right: 8px !important;
      }
      hui-view > hui-view-container,
      hui-masonry-view > div,
      hui-panel-view > hui-view-container {
        max-width: none !important;
        width: 100% !important;
      }
    `;
  }

  function appShellCardMod(extraStyle) {
    return [
      wideViewStyle(),
      `:host, hui-card, ha-card {
        max-width: none !important;
        width: 100% !important;
      }`,
      `ha-card {
        margin: 0 !important;
        background: transparent !important;
        box-shadow: none !important;
        border: none !important;
        overflow: visible !important;
        box-sizing: border-box !important;
      }`,
      extraStyle || "",
    ]
      .filter(Boolean)
      .join("\n");
  }

  function markdownView(content, title) {
    return {
      title: title || "Flair Zoning",
      cards: [{ type: "markdown", content: content }],
    };
  }

  function errorCard(message) {
    return { type: "markdown", content: `## Flair Zoning\n\n${message}` };
  }

  function resolveByFriendlyName(items, name, kind) {
    const needle = String(name || "")
      .trim()
      .toLowerCase();
    if (!needle) {
      return { error: `${kind} name is required` };
    }
    const matches = (items || []).filter(
      (item) => String(item.name || "").toLowerCase() === needle
    );
    if (!matches.length) {
      return { error: `Unknown ${kind}: ${name}` };
    }
    if (matches.length > 1) {
      return { error: `Duplicate ${kind} name: ${name}` };
    }
    return { item: matches[0] };
  }

  function entitiesCard(title, entities) {
    const list = (entities || []).filter(Boolean);
    if (!list.length) return null;
    return { type: "entities", title: title, entities: list };
  }

  function span(card, column) {
    if (!card) return null;
    return Object.assign({}, card, {
      view_layout: {
        "grid-column": column,
        mediaquery: {
          "(max-width: 900px)": { "grid-column": "1 / -1" },
        },
      },
    });
  }

  function spanAll(card) {
    return span(card, "1 / -1");
  }

  function titleCard(text) {
    return spanAll({
      type: "markdown",
      content: `## ${text}`,
      card_mod: {
        style:
          "ha-card { background: none !important; box-shadow: none !important; border: none !important; padding: 4px 0 0 !important; }",
      },
    });
  }

  function pairIntoGrid(cards) {
    return (cards || []).filter(Boolean).map((card, index) =>
      span(card, index % 2 === 0 ? "1 / 2" : "2 / 3")
    );
  }

  function gridLayoutView(title, path, cards) {
    const list = (cards || []).filter(Boolean);
    return {
      title: title,
      path: path,
      type: "custom:grid-layout",
      layout: {
        "grid-template-columns": "1fr 1fr",
        "grid-gap": "12px 16px",
        padding: "4px 16px 24px",
        margin: "0",
        mediaquery: {
          "(max-width: 900px)": {
            "grid-template-columns": "1fr",
          },
        },
      },
      cards: list.length
        ? list
        : [spanAll(errorCard("Nothing to show yet. Add zones and rooms in **Configure**."))],
    };
  }

  function viewHasContent(view) {
    if (!view) return false;
    if (Array.isArray(view.sections) && view.sections.length) return true;
    if (Array.isArray(view.cards) && view.cards.length) return true;
    return false;
  }

  function roomHasTemperature(room) {
    if (!room) return false;
    if (typeof room.has_temperature === "boolean") return room.has_temperature;
    if (room.temperature_entity_id) return true;
    const role = String(room.role || "").toLowerCase();
    if (role === "actuator" || role === "manual_only") return false;
    return true;
  }

  function roomClimateEntity(room) {
    const entities = room.entities || {};
    if (entities.climate) {
      return entities.climate;
    }
    return (entities.status || []).find(
      (entityId) => entityId && String(entityId).startsWith("climate.")
    );
  }

  function cardMod(card, style) {
    if (!card) return null;
    const existing = card.card_mod || {};
    const mergedStyle = [existing.style, style].filter(Boolean).join(" ");
    return Object.assign({}, card, {
      card_mod: Object.assign({}, existing, { style: mergedStyle }),
    });
  }

  function noEllipsisStyle() {
    return [
      "ha-card { overflow: visible !important; }",
      ".primary, .secondary, .info, .state-content, .name, .state,",
      " mushroom-state-info, mushroom-shape-icon$, bubble-name, bubble-state {",
      "  white-space: normal !important;",
      "  text-overflow: clip !important;",
      "  overflow: visible !important;",
      "  max-width: none !important;",
      "}",
    ].join("\n");
  }

  function withNoEllipsis(card) {
    if (!card) return null;
    const existing = card.card_mod?.style || "";
    return Object.assign({}, card, {
      card_mod: Object.assign({}, card.card_mod || {}, {
        style: [existing, noEllipsisStyle()].filter(Boolean).join("\n"),
      }),
    });
  }

  function shortEntityName(entityId) {
    const id = String(entityId || "");
    if (!id) return "";
    if (id.includes("inactive_set_point_threshold_source")) {
      return "Inactive set point threshold source";
    }
    if (id.includes("inactive_set_point_threshold")) {
      return "Inactive set point threshold";
    }
    if (id.includes("set_point_threshold_source")) {
      return "Active set point threshold source";
    }
    if (id.includes("set_point_threshold")) return "Active set point threshold";
    if (id.includes("set_point_source")) return "Set point source";
    if (id.includes("_set_point") && !id.includes("threshold")) return "Set point";
    if (id.includes("min_source")) return "Min source";
    if (id.includes("max_source")) return "Max source";
    if (id.endsWith("_min") || id.includes("_min")) return "Min";
    if (id.endsWith("_max") || id.includes("_max")) return "Max";
    if (id.includes("sensor_fallback")) return "If temperature sensor goes offline";
    if (id.includes("vent_fallback")) return "If a smart vent goes offline";
    if (id.includes("open_response")) return "Open response";
    if (id.includes("active_reason")) return "Active reason";
    if (id.includes("comfort_state")) return "Comfort state";
    if (id.includes("_temperature")) return "Temperature";
    if (id.includes("position_override")) return "Position override";
    if (id.includes("obstruct")) return "Obstruction";
    if (id.includes("_position")) return "Position";
    if (id.startsWith("switch.") && id.includes("_active")) return "Active";
    if (id.includes("_status")) return "Status";
    return "";
  }

  function namedEntity(entityId) {
    const name = shortEntityName(entityId);
    if (!name) return entityId;
    return { entity: entityId, name: name };
  }

  function roomThresholdNumberCard(room, inactive = false) {
    const entities = room.entities || {};
    const marker = inactive ? "inactive_set_point_threshold" : "set_point_threshold";
    const threshold = (entities.comfort || []).find(
      (id) => id && id.includes(marker)
    );
    if (!threshold) return null;
    const source = (entities.controls || []).find(
      (id) => id && id.includes(marker) && id.startsWith("select.")
    );
    const status = (entities.status || []).find(
      (id) => id && id.startsWith("sensor.") && id.includes("_status")
    );
    return {
      type: "custom:flair-zoning-inherit-number",
      name: inactive ? "Inactive set point threshold" : "Active set point threshold",
      entity: threshold,
      source_entity: source || null,
      status_entity: status || null,
      room_id: room.room_id,
      inactive,
      min: 0.1,
      max: 10,
      step: 0.1,
    };
  }

  function roomActiveEntity(room) {
    return (room.entities?.status || []).find(
      (id) => id && id.startsWith("switch.") && id.includes("_active")
    );
  }

  function roomThresholdEntityIds(room) {
    const ui = window.FlairZoningUi;
    const entities = room.entities || {};
    const comfort = entities.comfort || [];
    const controls = entities.controls || [];
    const fallback = ui?.expectedRoomOverrideEntityIds
      ? ui.expectedRoomOverrideEntityIds(room)
      : [];
    const findComfort = (marker, excludeInactive = false) =>
      comfort.find(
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
      controls.find(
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
    const activeNumber = findComfort("set_point_threshold", true);
    const inactiveNumber = findComfort("inactive_set_point_threshold");
    const activeSource = findControl("set_point_threshold", true);
    const inactiveSource = findControl("inactive_set_point_threshold");
    return [activeNumber, inactiveNumber, activeSource, inactiveSource].filter(Boolean);
  }

  function roomAdvancedEntities(room) {
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.roomAdvancedEntityIds === "function") {
      return ui.roomAdvancedEntityIds(room);
    }
    return roomThresholdEntityIds(room);
  }

  function roomSettingsSections(room) {
    const overrides = roomAdvancedEntities(room);
    const sections = [];
    if (overrides.length) {
      sections.push({ title: "Room overrides", entities: overrides });
    }
    return sections;
  }

  function coverIdFromControl(entityId) {
    const id = String(entityId || "").trim();
    if (id.startsWith("cover.")) return id;
    const obstructed = id.match(
      /^select\.flair_zoning_vent_(.+)_obstruction_state$/
    );
    if (obstructed) return `cover.${obstructed[1]}`;
    const override = id.match(
      /^select\.flair_zoning_vent_(.+)_position_override$/
    );
    if (override) return `cover.${override[1]}`;
    return "";
  }

  function prettyVentName(name, index) {
    const raw = String(name || "").trim();
    const numbered = raw.match(/^vent[_\s-]*([0-9]+)$/i);
    if (numbered) return `Vent ${numbered[1]}`;
    if (!raw || /^vent$/i.test(raw)) return `Vent ${index}`;
    return raw;
  }

  function shouldShowVentSlider(vent) {
    if (!vent) return false;
    const type = String(vent.vent_zoning_type || "").toLowerCase();
    if (type === "manual" || vent.smart === false) return false;
    const cover = String(
      vent.cover_entity_id || vent.entity || coverIdFromControl((vent.controls || [])[0])
    ).trim();
    if (!cover) return false;
    if (cover.startsWith("cover.")) return true;
    return vent.smart === true || type === "smart";
  }

  function roomVentSliderItems(room) {
    const items = [];
    const seen = new Set();
    const skipped = new Set();
    const add = (raw, indexHint) => {
      if (!raw) return;
      const type = String(raw.vent_zoning_type || "").toLowerCase();
      if (type === "manual" || raw.smart === false) {
        const skipId = String(raw.cover_entity_id || raw.entity || "").trim();
        if (skipId) skipped.add(skipId);
        return;
      }
      const derived =
        coverIdFromControl(raw.cover_entity_id || raw.entity) ||
        coverIdFromControl((raw.controls || [])[0]) ||
        coverIdFromControl((raw.controls || [])[1]);
      const cover = String(derived || "").trim();
      if (!cover.startsWith("cover.") || seen.has(cover)) return;
      seen.add(cover);
      items.push({
        ...raw,
        cover_entity_id: cover,
        entity: cover,
        smart: true,
        vent_zoning_type: raw.vent_zoning_type || "smart",
        name: prettyVentName(raw.name, indexHint || items.length + 1),
      });
    };

    (room.vent_items || []).forEach((item, index) => add(item, index + 1));
    for (const coverId of room.entities?.vent_covers || []) {
      if (skipped.has(coverId)) continue;
      add({ cover_entity_id: coverId, smart: true, vent_zoning_type: "smart" });
    }
    for (const controlId of room.entities?.vents || []) {
      const cover = coverIdFromControl(controlId);
      if (cover) {
        add({
          cover_entity_id: cover,
          smart: true,
          vent_zoning_type: "smart",
        });
      }
    }
    return items.filter(shouldShowVentSlider);
  }

  function roomVentLovelaceCards(room) {
    const cards = [];
    for (const vent of roomVentSliderItems(room)) {
      if (!shouldShowVentSlider(vent)) continue;
      cards.push({
        type: "custom:flair-zoning-vent-slider-card",
        entity: vent.cover_entity_id,
        name: vent.name || "Vent",
      });
    }
    return cards;
  }

  function roomAdvancedVentEntities(room) {
    const items = room.vent_items || [];
    const ids = [];
    for (const vent of items) {
      for (const controlId of vent.controls || []) {
        if (controlId && !ids.includes(controlId)) ids.push(controlId);
      }
    }
    for (const id of room.entities?.vents || []) {
      if (id && !ids.includes(id)) ids.push(id);
    }
    return ids;
  }

  /** Native Lovelace cards for a room — thermostat entity, vents, comfort, advanced. */
  function roomHoldingUntilEntity(room) {
    const entities = room.entities || {};
    return (entities.status || []).find(
      (id) => id && String(id).includes("_holding_until")
    );
  }

  function roomUserOverrideEntity(room) {
    const entities = room.entities || {};
    return (entities.status || []).find(
      (id) => id && String(id).includes("_user_override")
    );
  }

  function roomReturnToAutoEntity(room) {
    const entities = room.entities || {};
    return (entities.status || []).find(
      (id) => id && String(id).includes("_return_to_auto")
    );
  }

  function roomHoldingCard(room) {
    const entity = roomHoldingUntilEntity(room);
    if (!entity) return null;
    return {
      type: "conditional",
      conditions: [{ entity: entity, state_not: "None" }, { entity: entity, state_not: "unknown" }, { entity: entity, state_not: "unavailable" }],
      card: {
        type: "markdown",
        content: `<center><ha-icon icon="mdi:timer-sand" style="--mdc-icon-size:16px;vertical-align:middle;margin-right:4px;"></ha-icon>Holding until {{ states('${entity}') }}</center>`,
        card_mod: {
          style: "ha-card { background: none !important; box-shadow: none !important; border: none !important; padding: 0 !important; margin: -8px 0 -12px !important; font-size: 0.9em; opacity: 0.8; }",
        },
      },
    };
  }

  function roomLovelaceCardConfigs(room, meta) {
    const entities = room.entities || {};
    const hasTemp = roomHasTemperature(room);
    const climate = hasTemp ? roomClimateEntity(room) : null;
    const cards = [];

    const holding = roomHoldingCard(room);
    if (holding) {
      cards.push(holding);
    }

    const returnAuto = roomReturnToAutoEntity(room);
    if (returnAuto) {
      cards.push(
        withNoEllipsis({
          type: "conditional",
          conditions: [
            {
              entity: roomUserOverrideEntity(room) || returnAuto,
              state: "on",
            },
          ],
          card: {
            type: "custom:bubble-card",
            card_type: "button",
            button_type: "name",
            entity: returnAuto,
            name: "Return to auto",
            icon: "mdi:restore",
            tap_action: { action: "call-service", service: "button.press", service_data: { entity_id: returnAuto } },
          },
        })
      );
    }

    const active = roomActiveEntity(room);
    if (active) {
      cards.push(
        withNoEllipsis({
          type: "custom:bubble-card",
          card_type: "button",
          button_type: "switch",
          entity: active,
          name: "Room active",
          icon: "mdi:power",
        })
      );
    }

    if (climate) {
      cards.push(withNoEllipsis(roomThermostatCard(room, meta)));
    }

    const ventCards = roomVentLovelaceCards(room);
    if (ventCards.length) {
      cards.push(...ventCards);
    }

    const sections = roomSettingsSections(room);
    const roomSection = sections.find((section) => section.title === "Room overrides");
    const advancedSections = [roomSection].filter(Boolean);
    if (advancedSections.length) {
      cards.push({
        type: "custom:flair-zoning-compact-settings-card",
        title: "Advanced settings",
        sections: advancedSections,
      });
    }

    if (!cards.length) {
      cards.push(
        errorCard(`No entities configured for **${room.name}** yet.`)
      );
    }

    return cards;
  }

  window.FlairZoningRoomCards = {
    configs: roomLovelaceCardConfigs,
    ventItems: roomVentSliderItems,
    coverIdFromControl: coverIdFromControl,
  };

  function roomThermostatCard(room, _meta) {
    const entity = roomClimateEntity(room);
    if (!entity) {
      return null;
    }
    return {
      type: "thermostat",
      entity: entity,
      name: " ",
      show_current_as_primary: false,
    };
  }

  function roomDetailCards(room, options) {
    const entities = room.entities || {};
    const includeSchedule = !options || options.schedule !== false;
    const cards = [
      entitiesCard(`${room.name} — status`, entities.status),
      entitiesCard(`${room.name} — comfort`, entities.comfort),
      entitiesCard(`${room.name} — controls`, entities.controls),
      entitiesCard(`${room.name} — vents`, entities.vents),
    ];
    const motionEntities = (entities.motion || []).filter(Boolean);
    if (motionEntities.length) {
      cards.push(entitiesCard(`${room.name} — active mode & motion`, motionEntities));
    }
    const openingEntities = []
      .concat(entities.openings || [])
      .concat(entities.opening_controls || []);
    if (openingEntities.length) {
      cards.push(entitiesCard(`${room.name} — openings`, openingEntities));
    }
    if (includeSchedule) {
      cards.push({
        type: "markdown",
        content:
          `### ${room.name} schedule\n\n` +
          (room.schedule_id
            ? `Linked schedule id: \`${room.schedule_id}\`. Edit blocks in the **Schedule** section.`
            : "No schedule linked yet. Use the **Schedule** section to create one."),
      });
    }
    return cards.filter(Boolean);
  }

  function roomCards(room, options, meta) {
    return roomLovelaceCardConfigs(room, meta);
  }

  function roomDashboardCards(room, options, meta) {
    const cards = [];
    const thermostat = roomHasTemperature(room)
      ? roomThermostatCard(room, meta)
      : null;
    if (thermostat) {
      cards.push(spanAll(thermostat));
    }
    cards.push(...pairIntoGrid(roomDetailCards(room, options)));
    return cards;
  }

  function roomSettingsCards(room) {
    const entities = room.entities || {};
    return [
      entitiesCard(
        `${room.name} — settings`,
        []
          .concat(entities.status || [])
          .concat(entities.comfort || [])
          .concat(entities.controls || [])
          .concat(entities.fallbacks || [])
      ),
    ].filter(Boolean);
  }

  function zoneCards(zone) {
    const entities = zone.entities || {};
    const safety = (entities.safety || []).filter(
      (eid) => eid && !String(eid).includes("structure_manual_ok")
    );
    return [
      entitiesCard(`${zone.name} — HVAC & overrides`, entities.controls),
      entitiesCard(`${zone.name} — status`, entities.status),
      entitiesCard(`${zone.name} — safety`, safety),
    ].filter(Boolean);
  }

  function zoneSettingsCards(zone) {
    const entities = zone.entities || {};
    return [
      entitiesCard(
        `${zone.name} — settings`,
        []
          .concat(entities.status || [])
          .concat(entities.controls || [])
          .concat(entities.fallbacks || [])
          .concat(entities.safety || [])
      ),
    ].filter(Boolean);
  }

  function overviewView(meta) {
    const zoneLines = (meta.zones || [])
      .map((z) => `- **${z.name}**`)
      .join("\n");
    const roomLines = (meta.rooms || [])
      .map((r) => `- **${r.name}**`)
      .join("\n");
    return {
      title: "Overview",
      path: "overview",
      cards: [
        {
          type: "markdown",
          content:
            "## Flair Zoning\n\nGenerated dashboard — edit zone/room structure in the integration Configure flow.\n\n### Zones\n" +
            (zoneLines || "_No zones yet_") +
            "\n\n### Rooms\n" +
            (roomLines || "_No rooms yet_"),
        },
        entitiesCard(
          "Structure",
          (meta.global_entities && meta.global_entities.safety) || [
            "binary_sensor.flair_zoning_structure_manual_ok",
          ]
        ),
      ].filter(Boolean),
    };
  }

  function globalSettingsCards(meta) {
    return [
      {
        type: "custom:flair-zoning-global-settings-card",
        title: "Global options",
        entry_id: meta.entry_id,
      },
      entitiesCard(
        "Structure",
        (meta.global_entities && meta.global_entities.safety) || [
          "binary_sensor.flair_zoning_structure_manual_ok",
        ]
      ),
    ].filter(Boolean);
  }

  function appView(meta) {
    return {
      title: "Flair Zoning",
      path: "flair-zoning",
      icon: "mdi:home-thermometer",
      panel: true,
      card_mod: { style: wideViewStyle() },
      cards: [
        cardMod(
          {
            type: "custom:flair-zoning-app-card",
            entry_id: meta.entry_id,
            zones: meta.zones || [],
            rooms: meta.rooms || [],
          },
          appShellCardMod()
        ),
      ],
    };
  }

  function homeView(meta) {
    return {
      title: "Home",
      path: "home",
      icon: "mdi:home",
      card_mod: { style: wideViewStyle() },
      cards: [
        cardMod(
          {
            type: "custom:flair-zoning-home-card",
            zones: meta.zones || [],
            rooms: meta.rooms || [],
            navigation_mode: "internal",
          },
          appShellCardMod()
        ),
      ],
    };
  }

  function roomSubview(meta, room) {
    return {
      title: room.name,
      path: `room-${room.slug || room.room_id}`,
      subview: true,
      icon: "mdi:home-thermometer",
      card_mod: { style: wideViewStyle() },
      cards: roomLovelaceCardConfigs(room, meta),
    };
  }

  function roomSubviews(meta) {
    return (meta.rooms || []).map((room) => roomSubview(meta, room));
  }

  function zonePrimaryControls(zone) {
    const entities = zone.entities || {};
    const controls = entities.controls || [];
    return controls.filter((id) => id && id.includes("_hvac_mode"));
  }

  function zoneAdvancedEntities(zone) {
    const entities = zone.entities || {};
    return []
      .concat(entities.status || [])
      .concat(
        (entities.controls || []).filter((id) => id && !id.includes("_hvac_mode"))
      )
      .concat(entities.fallbacks || [])
      .concat(
        (entities.safety || []).filter(
          (id) => id && !String(id).includes("structure_manual_ok")
        )
      );
  }

  function settingsView(meta) {
    const cards = [
      {
        type: "custom:flair-zoning-global-settings-card",
        title: "Global options",
        entry_id: meta.entry_id,
      },
    ];
    return {
      title: "Settings",
      path: "settings",
      icon: "mdi:cog",
      cards: cards.filter(Boolean),
    };
  }

  /**
   * Default dashboard: Home + Schedule + Charts + Settings as Lovelace tabs.
   */
  function defaultAppDashboardViews(meta) {
    return [
      appView(meta),
      schedulingView(meta),
      chartingView(meta),
      settingsView(meta),
    ];
  }

  /**
   * Primary dashboard: Flair-style home + room subviews + schedule + settings.
   */
  function combinedView(meta) {
    return appView(meta);
  }

  function flairDashboardViews(meta, config) {
    const cfg = config || {};
    const template = cfg.template || "app";
    if (
      template === "app" ||
      template === "combined" ||
      template === "full" ||
      template === "default"
    ) {
      return defaultAppDashboardViews(meta);
    }
    return [viewForTemplate(template, meta, cfg)];
  }

  /** @deprecated Legacy combined grid — kept for settings template only. */
  function legacyCombinedGridView(meta) {
    const cards = [titleCard("Global settings"), spanAll({
      type: "vertical-stack",
      cards: globalSettingsCards(meta),
    })];
    const zoneIds = new Set((meta.zones || []).map((zone) => zone.zone_id));
    for (const zone of meta.zones || []) {
      cards.push(titleCard(zone.name));
      cards.push(...pairIntoGrid(zoneCards(zone)));
      const zoneRooms = (meta.rooms || []).filter(
        (room) => room.zone_id === zone.zone_id
      );
      for (const room of zoneRooms) {
        cards.push(titleCard(room.name));
        cards.push(...roomDashboardCards(room, { schedule: false }, meta));
      }
    }
    for (const room of meta.rooms || []) {
      if (room.zone_id && zoneIds.has(room.zone_id)) {
        continue;
      }
      cards.push(titleCard(room.name));
      cards.push(...roomDashboardCards(room, { schedule: false }, meta));
    }
    cards.push(titleCard("Schedule"));
    cards.push(
      ...((schedulingView(meta).cards || []).map((card) => spanAll(card)))
    );
    return gridLayoutView("Flair Zoning", "flair-zoning", cards);
  }

  function legacySettingsGridView(meta) {
    const cards = [titleCard("Global settings"), spanAll({
      type: "vertical-stack",
      cards: globalSettingsCards(meta),
    })];
    for (const zone of meta.zones || []) {
      cards.push(titleCard(`${zone.name} settings`));
      cards.push(...pairIntoGrid(zoneSettingsCards(zone)));
    }
    for (const room of meta.rooms || []) {
      cards.push(titleCard(`${room.name} settings`));
      cards.push(...pairIntoGrid(roomSettingsCards(room)));
    }
    return gridLayoutView("Settings", "settings", cards);
  }

  function schedulingView(meta) {
    return {
      title: "Schedule",
      path: "scheduling",
      icon: "mdi:calendar-clock",
      cards: [
        {
          type: "custom:flair-zoning-schedule-card",
          title: "Schedule",
          rooms: meta.rooms || [],
          zones: meta.zones || [],
          entry_id: meta.entry_id,
        },
      ],
    };
  }

  function chartingView(meta) {
    const runtimeEntities = (meta.zones || []).flatMap((z) =>
      (z.entities && z.entities.status
        ? z.entities.status.filter((e) => e.includes("_runtime_"))
        : [])
    );
    const cards = [
      {
        type: "markdown",
        content:
          "## HVAC runtime\n\nCumulative runtime hours per zone (Recorder history).",
      },
    ];
    if (runtimeEntities.length) {
      cards.push({
        type: "history-graph",
        title: "Runtime totals (hours)",
        hours_to_show: 168,
        entities: runtimeEntities,
      });
    }
    return {
      title: "Charts",
      path: "charts",
      icon: "mdi:chart-line",
      cards,
    };
  }

  function roomView(meta, config) {
    const cfg = config || {};
    let room = null;
    if (cfg.room || cfg.room_name) {
      const resolved = resolveByFriendlyName(
        meta.rooms,
        cfg.room || cfg.room_name,
        "room"
      );
      if (resolved.error) {
        return markdownView(`## Room\n\n${resolved.error}`, "Room");
      }
      room = resolved.item;
    } else if (cfg.room_id) {
      room = (meta.rooms || []).find((item) => item.room_id === cfg.room_id);
      if (!room) {
        return markdownView(
          `## Room\n\nUnknown room id: \`${cfg.room_id}\``,
          "Room"
        );
      }
    } else {
      return markdownView(
        "## Room\n\nProvide `room: Friendly Name` (or `room_id`) for this view.",
        "Room"
      );
    }
    return {
      title: cfg.title || room.name,
      path: cfg.path || "room",
      card_mod: { style: wideViewStyle() },
      cards: roomLovelaceCardConfigs(room, meta),
    };
  }

  function zoneView(meta, config) {
    const resolved = resolveByFriendlyName(meta.zones, config.zone, "zone");
    if (resolved.error) {
      return markdownView(`## Zone\n\n${resolved.error}`, "Zone");
    }
    const zone = resolved.item;
    return {
      title: config.title || zone.name,
      path: config.path || "zone",
      cards: zoneCards(zone),
    };
  }

  function zonesView(meta) {
    const cards = (meta.zones || []).flatMap((z) => zoneCards(z));
    if (!cards.length) {
      return markdownView("## Zones\n\nNo thermostat zones configured yet.", "Zones");
    }
    return { title: "Zones", path: "zones", cards: cards };
  }

  function roomsView(meta) {
    const cards = (meta.rooms || []).flatMap((r) => roomCards(r, undefined, meta));
    if (!cards.length) {
      return markdownView("## Rooms\n\nNo zoning rooms configured yet.", "Rooms");
    }
    return { title: "Rooms", path: "rooms", cards: cards };
  }

  function roomSection(meta, config) {
    const name = config.room || config.room_name;
    if (name) {
      const resolved = resolveByFriendlyName(meta.rooms, name, "room");
      if (resolved.error) {
        return { type: "grid", cards: [errorCard(resolved.error)] };
      }
      return { type: "grid", cards: roomCards(resolved.item, undefined, meta) };
    }
    if (config.room_id) {
      const room = (meta.rooms || []).find((r) => r.room_id === config.room_id);
      if (!room) {
        return {
          type: "grid",
          cards: [errorCard(`Unknown room id: \`${config.room_id}\``)],
        };
      }
      return { type: "grid", cards: roomCards(room, undefined, meta) };
    }
    return {
      type: "grid",
      cards: [
        errorCard("Provide `room: Friendly Name` for this section strategy."),
      ],
    };
  }

  function zoneSection(meta, config) {
    const name = config.zone || config.zone_name;
    if (name) {
      const resolved = resolveByFriendlyName(meta.zones, name, "zone");
      if (resolved.error) {
        return { type: "grid", cards: [errorCard(resolved.error)] };
      }
      return { type: "grid", cards: zoneCards(resolved.item) };
    }
    if (config.zone_id) {
      const zone = (meta.zones || []).find((z) => z.zone_id === config.zone_id);
      if (!zone) {
        return {
          type: "grid",
          cards: [errorCard(`Unknown zone id: \`${config.zone_id}\``)],
        };
      }
      return { type: "grid", cards: zoneCards(zone) };
    }
    return {
      type: "grid",
      cards: [
        errorCard("Provide `zone: Friendly Name` for this section strategy."),
      ],
    };
  }

  function formatStrategyError(err) {
    if (err == null) {
      return "Flair Zoning API failed — reload the integration, then hard-refresh the browser";
    }
    if (typeof err === "string") return err;
    if (err.message) return String(err.message);
    if (err.code) return String(err.code);
    try {
      return JSON.stringify(err);
    } catch (_e) {
      return String(err);
    }
  }

  async function fetchMeta(hass) {
    if (!hass || typeof hass.callWS !== "function") {
      throw new Error("Home Assistant is not ready yet");
    }
    try {
      const result = await hass.callWS({ type: `${DOMAIN}/lovelace/config` });
      if (!result || typeof result !== "object") {
        throw new Error(
          "Flair Zoning returned no dashboard config — reload the integration"
        );
      }
      return result;
    } catch (err) {
      throw new Error(formatStrategyError(err));
    }
  }

  function globalSettingsView(meta, config) {
    const cfg = config || {};
    return {
      title: cfg.title || "Global Settings",
      path: cfg.path || "global-settings",
      icon: "mdi:tune",
      cards: globalSettingsCards(meta),
    };
  }

  function roomSettingsView(meta, config) {
    const cfg = config || {};
    let room = null;
    if (cfg.room || cfg.room_name) {
      const resolved = resolveByFriendlyName(
        meta.rooms,
        cfg.room || cfg.room_name,
        "room"
      );
      if (resolved.error) {
        return markdownView(
          `## Room settings\n\n${resolved.error}`,
          "Room settings"
        );
      }
      room = resolved.item;
    } else if (cfg.room_id) {
      room = (meta.rooms || []).find((item) => item.room_id === cfg.room_id);
      if (!room) {
        return markdownView(
          `## Room settings\n\nUnknown room id: \`${cfg.room_id}\``,
          "Room settings"
        );
      }
    } else {
      return markdownView(
        "## Room settings\n\nProvide `room: Friendly Name` (or `room_id`) for this view.",
        "Room settings"
      );
    }
    return {
      title: cfg.title || `${room.name} settings`,
      path: cfg.path || "room-settings",
      cards: roomSettingsCards(room),
    };
  }

  function viewForTemplate(template, meta, config) {
    switch (template) {
      case "scheduling":
        return schedulingView(meta);
      case "charting":
      case "charts":
        return chartingView(meta);
      case "global_settings":
        return globalSettingsView(meta, config);
      case "settings":
        return settingsView(meta);
      case "zones":
        return zonesView(meta);
      case "rooms":
        return roomsView(meta);
      case "overview":
        return overviewView(meta);
      case "combined":
      case "full":
      case "app":
        return appView(meta);
      case "home":
        return homeView(meta);
      case "room":
        return roomView(meta, config);
      case "room_settings":
        return roomSettingsView(meta, config);
      case "zone":
        return zoneView(meta, config);
      default:
        return appView(meta);
    }
  }

  class FlairZoningDashboardStrategy extends HTMLElement {
    static async generate(config, hass) {
      if (hass.config.state === NOT_RUNNING) {
        return {
          title: "Flair Zoning",
          views: [markdownView("Home Assistant is starting.")],
        };
      }
      try {
        const meta = await fetchMeta(hass);
        if (!(meta.zones || []).length && !(meta.rooms || []).length) {
          return {
            title: "Flair Zoning",
            views: [
              markdownView(
                "## Flair Zoning\n\nNo zones or rooms yet. Add them via **Settings → Devices & services → Flair Zoning → Configure**."
              ),
            ],
          };
        }
        return {
          title: (config && config.title) || "Flair Zoning",
          views: flairDashboardViews(meta, config),
        };
      } catch (err) {
        return {
          title: "Flair Zoning",
          views: [markdownView(`## Error loading dashboard\n\n\`${formatStrategyError(err)}\``)],
        };
      }
    }
  }

  class FlairZoningViewStrategy extends HTMLElement {
    static async generate(config, hass) {
      if (hass.config.state === NOT_RUNNING) {
        return markdownView("Home Assistant is starting.");
      }
      try {
        const meta = await fetchMeta(hass);
        // No template → combinedView (see viewForTemplate default).
        const template =
          config && config.template ? config.template : "combined";
        const view = viewForTemplate(template, meta, config || {});
        if (!viewHasContent(view)) {
          return markdownView(
            "## Flair Zoning\n\nStrategy returned no cards. Soft-refresh the browser after updating the integration."
          );
        }
        return view;
      } catch (err) {
        return markdownView(
          `## Error loading Flair Zoning view\n\n\`${formatStrategyError(err)}\`\n\n` +
            "Confirm the integration is loaded, then hard-refresh the browser so " +
            "`/flair_zoning_files/flair_zoning.js` is the current module."
        );
      }
    }
  }

  class FlairZoningSectionStrategy extends HTMLElement {
    static async generate(config, hass) {
      if (hass.config.state === NOT_RUNNING) {
        return {
          type: "grid",
          cards: [{ type: "markdown", content: "Starting." }],
        };
      }
      try {
        const meta = await fetchMeta(hass);
        const cfg = config || {};
        if (cfg.template === "home") {
          return { type: "grid", cards: homeView(meta).cards };
        }
        if (cfg.template === "scheduling") {
          return { type: "grid", cards: schedulingView(meta).cards };
        }
        if (cfg.template === "global_settings") {
          return { type: "grid", cards: globalSettingsCards(meta) };
        }
        if (cfg.template === "settings") {
          return { type: "grid", cards: settingsView(meta).cards };
        }
        if (
          cfg.template === "app" ||
          cfg.template === "combined" ||
          cfg.template === "full"
        ) {
          return { type: "grid", cards: appView(meta).cards };
        }
        if (cfg.template === "room_settings") {
          const resolved = resolveByFriendlyName(
            meta.rooms,
            cfg.room || cfg.room_name,
            "room"
          );
          if (resolved.error) {
            return { type: "grid", cards: [errorCard(resolved.error)] };
          }
          return {
            type: "grid",
            cards: roomSettingsCards(resolved.item),
          };
        }
        if (cfg.template === "room" || cfg.room || cfg.room_name || cfg.room_id) {
          return roomSection(meta, cfg);
        }
        if (cfg.template === "zone" || cfg.zone || cfg.zone_name || cfg.zone_id) {
          return zoneSection(meta, cfg);
        }
        return {
          type: "grid",
          cards: [
            errorCard(
              "Provide `template`: home | app | scheduling | global_settings | settings | room | room_settings | zone (and `room` / `zone` name when needed)."
            ),
          ],
        };
      } catch (err) {
        return {
          type: "grid",
          cards: [{ type: "markdown", content: `## Error\n\`${formatStrategyError(err)}\`` }],
        };
      }
    }
  }

  class FlairZoningInheritNumber extends HTMLElement {
    setConfig(config) {
      this._config = config || {};
    }

    set hass(hass) {
      this._hass = hass;
      this._ensure();
      this._sync();
    }

    connectedCallback() {
      this._ensure();
      this._sync();
    }

    getCardSize() {
      return 1;
    }

    _ensure() {
      if (this._root) return;
      const style = document.createElement("style");
      style.textContent = `
        :host { display: block; width: 100%; }
        .fz-inherit-row {
          display: flex; align-items: center; gap: 12px;
          padding: 8px 16px; min-height: 48px; box-sizing: border-box;
        }
        .fz-inherit-icon {
          width: 40px; height: 40px; border-radius: 50%;
          display: flex; align-items: center; justify-content: center;
          background: color-mix(in srgb, var(--primary-color, #03a9f4) 18%, transparent);
          color: var(--primary-color, #03a9f4); flex: 0 0 auto;
        }
        .fz-inherit-text { flex: 1 1 auto; min-width: 0; }
        .fz-inherit-name { font-size: 1rem; font-weight: 500; color: var(--primary-text-color, #fff); }
        .fz-inherit-source { font-size: 0.8rem; opacity: 0.7; margin-top: 2px; }
        .fz-inherit-input {
          width: 88px; text-align: right; font: inherit; font-size: 1rem;
          padding: 8px 10px; border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.18));
          background: var(--secondary-background-color, #2a2a2a);
          color: var(--primary-text-color, #fff);
        }
        .fz-inherit-unit { opacity: 0.7; margin-left: 4px; }
      `;
      const row = document.createElement("div");
      row.className = "fz-inherit-row";
      row.innerHTML = `
        <div class="fz-inherit-icon" aria-hidden="true">±</div>
        <div class="fz-inherit-text">
          <div class="fz-inherit-name"></div>
          <div class="fz-inherit-source"></div>
        </div>
        <input class="fz-inherit-input" type="number" inputmode="decimal" />
        <span class="fz-inherit-unit"></span>
      `;
      this.appendChild(style);
      this.appendChild(row);
      this._root = row;
      this._nameEl = row.querySelector(".fz-inherit-name");
      this._sourceEl = row.querySelector(".fz-inherit-source");
      this._input = row.querySelector(".fz-inherit-input");
      this._unitEl = row.querySelector(".fz-inherit-unit");
      this._input.addEventListener("change", () => {
        void this._commit(this._input.value);
      });
    }

    _numeric(stateObj) {
      if (!stateObj || stateObj.state === "unavailable" || stateObj.state === "unknown") {
        return null;
      }
      const num = Number(stateObj.state);
      return Number.isNaN(num) ? null : num;
    }

    _currentValue() {
      const hass = this._hass;
      const cfg = this._config || {};
      if (!hass) return 1;
      const fromNumber = this._numeric(hass.states[cfg.entity]);
      if (fromNumber != null) return fromNumber;
      const status = hass.states[cfg.status_entity];
      const fromStatus = Number(status?.attributes?.effective_threshold);
      if (status && !Number.isNaN(fromStatus)) return fromStatus;
      return 1;
    }

    _sourceLabel() {
      const hass = this._hass;
      const cfg = this._config || {};
      const selectState = String(hass?.states[cfg.source_entity]?.state || "");
      if (selectState.toLowerCase().includes("override")) return "Override";
      if (selectState.toLowerCase().includes("inherit")) return "Inherit";
      if (hass?.states[cfg.status_entity]?.attributes?.threshold_custom === true) {
        return "Override";
      }
      return "Inherit";
    }

    _sync() {
      if (!this._root || !this._hass) return;
      const cfg = this._config || {};
      this._nameEl.textContent = cfg.name || "Set point threshold";
      this._sourceEl.textContent = this._sourceLabel();
      this._unitEl.textContent =
        this._hass.states[cfg.entity]?.attributes?.unit_of_measurement || "°F";
      this._input.min = cfg.min ?? 0.1;
      this._input.max = cfg.max ?? 10;
      this._input.step = cfg.step ?? 0.1;
      this._input.disabled = false;
      if (document.activeElement !== this._input) {
        this._input.value = String(this._currentValue());
      }
    }

    async _commit(raw) {
      const hass = this._hass;
      const cfg = this._config || {};
      const value = Number(raw);
      if (!hass || Number.isNaN(value)) return;
      try {
        await hass.callWS({
          type: "flair_zoning/room/set_threshold",
          room_id: cfg.room_id,
          value,
        });
      } catch (_err) {
        const ui = window.FlairZoningUi;
        if (ui && cfg.source_entity) {
          await ui.ensureThresholdOverride(hass, {
            entities: { controls: [cfg.source_entity], comfort: [cfg.entity] },
          });
        }
        if (cfg.entity) {
          await hass.callService("number", "set_value", {
            entity_id: cfg.entity,
            value,
          });
        }
      }
    }
  }

  if (!customElements.get("flair-zoning-inherit-number")) {
    customElements.define("flair-zoning-inherit-number", FlairZoningInheritNumber);
  }
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "custom:flair-zoning-inherit-number")) {
    window.customCards.push({
      type: "custom:flair-zoning-inherit-number",
      name: "Flair Zoning Inherit Number",
      preview: false,
    });
  }

  window.__flairZoningEnsureScript = ensureScript;

  async function loadCardScripts() {
    await ensureScript(
      "flair-zoning-ui-helpers",
      `${FILES_BASE}/flair-zoning-ui-helpers.js`
    );
    await ensureScript(
      "flair-zoning-global-settings-card",
      `${FILES_BASE}/flair-zoning-global-settings-card.js`
    );
    await Promise.all([
      ensureScript(
        "flair-zoning-compact-settings-card",
        `${FILES_BASE}/flair-zoning-compact-settings-card.js`
      ),
      ensureScript(
        "flair-zoning-vent-control",
        `${FILES_BASE}/flair-zoning-vent-control.js`
      ),
      ensureScript(
        "flair-zoning-home-card",
        `${FILES_BASE}/flair-zoning-home-card.js`
      ),
      ensureScript(
        "flair-zoning-schedule-card",
        `${FILES_BASE}/flair-zoning-schedule-card.js`
      ),
      ensureScript(
        "flair-zoning-chart",
        `${FILES_BASE}/flair-zoning-chart.js`
      ),
      ensureScript(
        "flair-zoning-app-card",
        `${FILES_BASE}/flair-zoning-app-card.js`
      ),
      ensureScript(
        "flair-zoning-zone-settings-card",
        `${FILES_BASE}/flair-zoning-zone-settings-card.js`
      ),
      ensureScript(
        "flair-zoning-room-card",
        `${FILES_BASE}/flair-zoning-room-card.js`
      ),
      ensureScript(
        "flair-zoning-vent-slider-card",
        `${FILES_BASE}/flair-zoning-vent-slider-card.js`
      ),
    ]);
    for (const tag of Object.keys(SCRIPT_CLASS_FALLBACKS)) {
      defineScriptElement(tag);
    }
  }

  function bootStrategies() {
    if (typeof window.__flairZoningBoot === "function") {
      window.__flairZoningBoot({
        dashboard: FlairZoningDashboardStrategy.generate.bind(
          FlairZoningDashboardStrategy
        ),
        view: FlairZoningViewStrategy.generate.bind(FlairZoningViewStrategy),
        section: FlairZoningSectionStrategy.generate.bind(
          FlairZoningSectionStrategy
        ),
      });
      return;
    }
    const fallback = [
      ["ll-strategy-dashboard-flair_zoning", FlairZoningDashboardStrategy],
      ["ll-strategy-dashboard-flair-zoning", FlairZoningDashboardStrategy],
      ["ll-strategy-dashboard-custom-flair_zoning", FlairZoningDashboardStrategy],
      ["ll-strategy-dashboard-custom-flair-zoning", FlairZoningDashboardStrategy],
      ["ll-strategy-view-flair_zoning", FlairZoningViewStrategy],
      ["ll-strategy-view-flair-zoning", FlairZoningViewStrategy],
      ["ll-strategy-view-custom-flair_zoning", FlairZoningViewStrategy],
      ["ll-strategy-view-custom-flair-zoning", FlairZoningViewStrategy],
      ["ll-strategy-section-flair_zoning", FlairZoningSectionStrategy],
      ["ll-strategy-section-flair-zoning", FlairZoningSectionStrategy],
      ["ll-strategy-section-custom-flair_zoning", FlairZoningSectionStrategy],
      ["ll-strategy-section-custom-flair-zoning", FlairZoningSectionStrategy],
      ["ll-strategy-flair_zoning", FlairZoningViewStrategy],
      ["ll-strategy-flair-zoning", FlairZoningViewStrategy],
    ];
    for (const [tag, cls] of fallback) {
      if (!customElements.get(tag)) {
        try {
          customElements.define(tag, cls);
        } catch (_err) {
          // Already registered in another registry.
        }
      }
    }
  }

  bootStrategies();
  void loadCardScripts().catch((err) => {
    console.error("Flair Zoning card script load failed", err);
  });

  window.customStrategies = window.customStrategies || [];
  const strategyTemplates =
    "app (default), home, scheduling, global_settings, settings, room, room_settings, zone, charting, overview";
  if (!window.customStrategies.some((s) => s.type === "flair_zoning")) {
    window.customStrategies.push({
      type: "flair_zoning",
      strategyType: "dashboard",
      name: "Flair Zoning",
      description:
        "Home, Schedule, Charts, and Settings tabs. Set `template` to use one piece only (" +
        strategyTemplates +
        ").",
    });
  }
  if (!window.customStrategies.some((s) => s.type === "custom:flair_zoning" && s.strategyType === "dashboard")) {
    window.customStrategies.push({
      type: "custom:flair_zoning",
      strategyType: "dashboard",
      name: "Flair Zoning",
      description:
        "Home, Schedule, Charts, and Settings tabs. Set `template` to use one piece only (" +
        strategyTemplates +
        ").",
    });
  }
  if (!window.customStrategies.some((s) => s.type === "custom:flair_zoning" && s.strategyType === "view")) {
    window.customStrategies.push({
      type: "custom:flair_zoning",
      strategyType: "view",
      name: "Flair Zoning (view)",
      description:
        "One Flair Zoning view. Set `template`: " + strategyTemplates + ".",
    });
    window.customStrategies.push({
      type: "custom:flair_zoning",
      strategyType: "section",
      name: "Flair Zoning (section)",
      description:
        "Embed home, schedule, settings, room, or zone block. Set `template` and optional `room` / `zone`.",
    });
  }
})();
