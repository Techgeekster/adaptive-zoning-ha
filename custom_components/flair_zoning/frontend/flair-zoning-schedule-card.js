/**
 * Flair Zoning schedule — Flair-style week timelines and event editor.
 */
class FlairZoningScheduleCard extends HTMLElement {
  static DAY_LABELS = ["M", "Tu", "W", "Th", "F", "Sa", "Su"];
  static DAY_FULL = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  static ZONE_MODES = [
    ["heat", "Heat"],
    ["cool", "Cool"],
    ["heat_cool", "Heat/Cool"],
    ["fan", "Fan"],
    ["off", "Off"],
    ["eco", "Eco"],
  ];

  setConfig(config) {
    this._config = config || {};
    this._rooms = Array.isArray(this._config.rooms) ? this._config.rooms : [];
    this._zones = Array.isArray(this._config.zones) ? this._config.zones : [];
    this._entryId = this._config.entry_id || this._entryId || "";
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._rendered = true;
      this._view = "list";
      this._selectedZoneId = null;
      this._defaultInactive = true;
      this._presets = [];
      this._allPresets = [];
      this._roomData = [];
      this._scheduleName = "Schedule";
      this._selectedPresetId = "";
      this._status = "";
      this._editor = null;
      this._renderShell();
      this._load();
    }
  }

  getCardSize() {
    return 10;
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host {
          display: block; width: 100%;
          font-family: var(--ha-font-family-body, Roboto, sans-serif);
        }
        .card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
          width: 100%; box-sizing: border-box; position: relative;
        }
        h2 { margin: 0 0 14px; font-size: 1.35rem; font-weight: 600; }
        h3 { margin: 18px 0 10px; font-size: 1rem; font-weight: 600; }
        .status { min-height: 1.1em; font-size: 0.85rem; opacity: 0.85; margin: 0 0 12px; }
        .zone-head {
          font-size: 0.78rem; font-weight: 700; letter-spacing: 0.04em;
          text-transform: uppercase; opacity: 0.62; margin: 0 0 6px;
        }
        .room-zones {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
          gap: 8px 28px;
          align-items: start;
        }
        .room-zone { min-width: 0; }
        .field { display: flex; flex-direction: column; gap: 4px; margin: 0 0 12px; }
        .field > span, .outline > span {
          font-size: 0.72rem; opacity: 0.7;
        }
        input[type="text"], select, input[type="time"] {
          font: inherit; padding: 10px 12px; border-radius: 8px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--primary-background-color, transparent);
          color: inherit; box-sizing: border-box; width: 100%;
        }
        .tz { margin: -4px 0 14px; font-size: 0.78rem; opacity: 0.65; }
        .default-row {
          display: flex; align-items: center; justify-content: space-between;
          gap: 16px; padding: 8px 0 16px;
        }
        .default-row h4 { margin: 0 0 4px; font-size: 1rem; font-weight: 600; }
        .default-row p { margin: 0; font-size: 0.8rem; opacity: 0.7; line-height: 1.35; }
        .switch {
          position: relative; width: 46px; height: 28px; flex: 0 0 auto;
        }
        .switch input { opacity: 0; width: 0; height: 0; }
        .switch span {
          position: absolute; inset: 0; border-radius: 999px; cursor: pointer;
          background: var(--disabled-color, #9e9e9e);
          transition: background 0.15s ease;
        }
        .switch span::after {
          content: ""; position: absolute; width: 22px; height: 22px; border-radius: 50%;
          background: #fff; top: 3px; left: 3px; transition: transform 0.15s ease;
        }
        .switch input:checked + span { background: var(--primary-color, #03a9f4); }
        .switch input:checked + span::after { transform: translateX(18px); }
        .preset-row {
          display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
          margin: 0 0 16px;
        }
        .preset-row button {
          font: inherit; padding: 8px 12px; border-radius: 8px; cursor: pointer;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--secondary-background-color, transparent); color: inherit;
        }
        .preset-row button.danger {
          color: var(--error-color, #f44336);
          border-color: color-mix(in srgb, var(--error-color, #f44336) 45%, transparent);
        }
        .preset-row button:disabled {
          opacity: 0.4;
          cursor: not-allowed;
        }
        .preset-overlay {
          position: absolute; inset: 0;
          background: color-mix(in srgb, #000 50%, transparent);
          display: flex; align-items: flex-start; justify-content: center;
          padding: 56px 16px 16px;
          z-index: 20;
        }
        .preset-sheet {
          width: min(380px, 100%);
          background: var(--ha-card-background, var(--card-background-color, #1c1c1c));
          border: 1px solid var(--divider-color, rgba(255,255,255,0.14));
          border-radius: 12px;
          overflow: hidden;
        }
        .preset-sheet h3 {
          margin: 0; padding: 14px 14px 10px; font-size: 1rem; font-weight: 600;
        }
        .preset-choice {
          display: block; width: 100%; text-align: left; font: inherit;
          padding: 12px 14px; border: none; cursor: pointer; color: inherit;
          background: transparent;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .preset-choice:hover {
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
        }
        .preset-choice.current { font-weight: 600; }
        .preset-empty {
          padding: 12px 14px 16px; font-size: 0.85rem; opacity: 0.7;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .zone-tabs {
          display: flex; gap: 6px; flex-wrap: wrap; margin: 0 0 14px;
        }
        .zone-tab {
          font: inherit; padding: 7px 12px; border-radius: 999px; cursor: pointer;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: transparent; color: inherit;
        }
        .zone-tab.active {
          background: var(--primary-color, #03a9f4); color: #fff; border-color: transparent;
        }
        .room-block { margin: 0 0 22px; }
        .room-title { font-size: 1.05rem; font-weight: 600; margin: 0 0 8px; }
        .day-row {
          display: grid; grid-template-columns: 28px minmax(0, 1fr);
          gap: 8px; align-items: center; margin: 0 0 5px;
        }
        .day-lab { font-size: 0.78rem; opacity: 0.7; }
        .track {
          position: relative; height: 22px; border-radius: 6px; overflow: hidden;
          background: color-mix(in srgb, var(--disabled-color, #9e9e9e) 28%, transparent);
        }
        .seg {
          position: absolute; top: 0; bottom: 0;
          display: flex; align-items: center; justify-content: center;
          font-size: 0.72rem; font-weight: 700; color: #fff;
          white-space: nowrap; overflow: hidden;
        }
        .seg.gap, .seg.inactive { background: color-mix(in srgb, var(--disabled-color, #9e9e9e) 55%, #000 10%); }
        .seg.active.heat { background: #c62828; }
        .seg.active.cool { background: #1565c0; }
        .seg.active.idle { background: #ef6c00; }
        .seg.event {
          cursor: pointer;
          top: 2px; bottom: 2px;
          border-radius: 4px;
          box-sizing: border-box;
        }
        .axis {
          display: grid; grid-template-columns: 28px minmax(0, 1fr);
          gap: 8px; margin-top: 2px;
        }
        .axis-line {
          display: grid; grid-template-columns: repeat(9, minmax(0, 1fr));
          font-size: 0.68rem; opacity: 0.55;
        }
        .axis-line span:last-child { text-align: right; }
        .fab {
          position: sticky; bottom: 16px; margin: 16px 0 0 auto;
          display: block;
          font: inherit; font-weight: 700; letter-spacing: 0.04em;
          padding: 12px 18px; border-radius: 10px; cursor: pointer;
          border: none; background: var(--primary-color, #03a9f4); color: #fff;
        }
        .editor-top {
          display: flex; align-items: center; gap: 8px; margin: 0 0 16px;
        }
        .back {
          font: inherit; font-size: 1.6rem; line-height: 1; width: 36px; height: 36px;
          border: none; background: transparent; color: inherit; cursor: pointer;
        }
        .editor-top h2 { margin: 0; flex: 1; }
        .time-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 0 0 14px; }
        .outline {
          position: relative; display: block;
        }
        .outline > span {
          position: absolute; top: -8px; left: 10px; padding: 0 4px;
          background: var(--ha-card-background, var(--card-background-color, #fff));
        }
        .days {
          display: grid; grid-template-columns: repeat(7, minmax(0, 1fr));
          gap: 8px; margin: 0 0 16px; text-align: center;
        }
        .day-check {
          display: flex; flex-direction: column; align-items: center; gap: 6px;
          font-size: 0.78rem; cursor: pointer;
        }
        .day-check input { display: none; }
        .box {
          width: 22px; height: 22px; border-radius: 4px;
          border: 2px solid var(--divider-color, #999);
          display: grid; place-items: center;
        }
        .day-check input:checked + .box {
          background: var(--primary-color, #03a9f4);
          border-color: var(--primary-color, #03a9f4);
          color: #fff;
        }
        .day-check input:checked + .box::after { content: "✓"; font-size: 0.8rem; }
        .setpoint { margin: 0 0 16px; }
        .setpoint label { display: block; font-size: 0.95rem; margin: 0 0 8px; }
        input[type="range"] { width: 100%; accent-color: var(--primary-color, #03a9f4); }
        .fan-row {
          display: flex; align-items: center; justify-content: space-between;
          gap: 16px; padding: 4px 0 16px;
        }
        .fan-row h4 { margin: 0 0 4px; font-size: 1rem; font-weight: 600; }
        .fan-row p { margin: 0; font-size: 0.8rem; opacity: 0.7; line-height: 1.35; }
        .room-check {
          display: flex; align-items: center; gap: 10px;
          padding: 8px 0; font-size: 0.95rem; cursor: pointer;
        }
        .room-check input { width: 18px; height: 18px; accent-color: var(--primary-color, #03a9f4); }
        .footer {
          display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px;
        }
        .footer button {
          font: inherit; font-weight: 700; letter-spacing: 0.03em;
          padding: 10px 16px; border-radius: 8px; cursor: pointer;
        }
        .text-btn {
          border: none; background: transparent;
          color: var(--primary-color, #03a9f4);
        }
        .done {
          border: none; background: var(--primary-color, #03a9f4); color: #fff;
        }
        .hidden { display: none !important; }
        .busy-overlay {
          position: absolute; inset: 0;
          background: color-mix(in srgb, #000 45%, transparent);
          display: flex; flex-direction: column;
          align-items: center; justify-content: center;
          gap: 12px; z-index: 30;
        }
        .busy-spinner {
          width: 36px; height: 36px;
          border: 3px solid color-mix(in srgb, var(--primary-color, #03a9f4) 25%, transparent);
          border-top-color: var(--primary-color, #03a9f4);
          border-radius: 50%;
          animation: fz-spin 0.8s linear infinite;
        }
        .busy-label { font-size: 0.9rem; opacity: 0.9; margin: 0; }
        @keyframes fz-spin { to { transform: rotate(360deg); } }
      </style>
      <div class="card">
        <div class="status" id="status"></div>
        <div id="listView"></div>
        <div id="editView" class="hidden"></div>
        <div id="presetOverlay" class="preset-overlay hidden"></div>
        <div id="busyOverlay" class="busy-overlay hidden"></div>
      </div>
    `;
    this._root = root;
  }

  _esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/"/g, "&quot;");
  }

  _setStatus(text) {
    this._status = text || "";
    const el = this._root?.getElementById("status");
    if (el) el.textContent = this._status;
  }

  _setBusy(message) {
    const overlay = this._root?.getElementById("busyOverlay");
    if (!overlay) return;
    overlay.innerHTML = `
      <div class="busy-spinner" role="status" aria-live="polite"></div>
      <p class="busy-label">${this._esc(message || "Working…")}</p>`;
    overlay.classList.remove("hidden");
  }

  _clearBusy() {
    const overlay = this._root?.getElementById("busyOverlay");
    if (!overlay) return;
    overlay.classList.add("hidden");
    overlay.innerHTML = "";
  }

  _errText(err) {
    if (!err) return "unknown error";
    if (typeof err === "string") return err;
    return err.message || err.error || err.code || String(err);
  }

  async _call(type, payload = {}) {
    if (!this._hass) throw new Error("hass not ready");
    const msg = { type, ...payload };
    if (this._entryId) msg.entry_id = this._entryId;
    return this._withTimeout(this._hass.callWS(msg), 8000, type);
  }

  _withTimeout(promise, ms, label) {
    const ui = window.FlairZoningUi;
    if (ui && typeof ui.withTimeout === "function") {
      return ui.withTimeout(promise, ms, label);
    }
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = window.setTimeout(() => reject(new Error(`${label} timed out`)), ms);
    });
    return Promise.race([promise, timeout]).finally(() => window.clearTimeout(timer));
  }

  _mergeRooms(listed) {
    const byId = new Map((listed || []).map((r) => [r.room_id, r]));
    const seen = new Set();
    const out = [];
    for (const room of this._rooms) {
      const extra = byId.get(room.room_id) || {};
      seen.add(room.room_id);
      out.push({
        ...room,
        ...extra,
        name: room.name || extra.name,
        zone_id: room.zone_id || extra.zone_id,
        sort_index: room.sort_index ?? extra.sort_index ?? 0,
      });
    }
    for (const extra of listed || []) {
      if (!seen.has(extra.room_id)) out.push(extra);
    }
    return out.sort(
      (a, b) =>
        (Number(a.sort_index) || 0) - (Number(b.sort_index) || 0) ||
        String(a.name || "").localeCompare(String(b.name || ""))
    );
  }

  _zonesList() {
    if (this._zones.length) return this._zones;
    const ids = [...new Set(this._roomData.map((r) => r.zone_id).filter(Boolean))];
    return ids.map((zone_id) => ({ zone_id, name: zone_id }));
  }

  _roomsForZone(zoneId) {
    if (zoneId === "orphan") {
      const known = new Set(this._zonesList().map((z) => z.zone_id));
      return this._roomData.filter((r) => !r.zone_id || !known.has(r.zone_id));
    }
    return this._roomData.filter((r) => r.zone_id === zoneId);
  }

  _roomsGroupedByZone() {
    const groups = [];
    for (const zone of this._zonesList()) {
      const rooms = this._roomsForZone(zone.zone_id);
      if (rooms.length) groups.push({ name: zone.name, rooms });
    }
    const orphan = this._roomsForZone("orphan");
    if (orphan.length) groups.push({ name: "Other", rooms: orphan });
    return groups;
  }

  _timezoneLabel() {
    try {
      const tz = this._hass?.config?.time_zone;
      const fmt = new Intl.DateTimeFormat("en-US", {
        timeZone: tz,
        timeZoneName: "long",
      });
      const part = fmt.formatToParts(new Date()).find((p) => p.type === "timeZoneName");
      return part?.value ? `All times shown in ${part.value}.` : "";
    } catch (_err) {
      return "";
    }
  }

  _tempUnit() {
    const unit = this._hass?.config?.unit_system?.temperature;
    if (unit === "°C" || unit === "C") return "°C";
    return "°F";
  }

  _comfortBounds(_roomIds) {
    const unit = this._tempUnit();
    return unit === "°C"
      ? { min: 10, max: 32, step: 0.5 }
      : { min: 50, max: 90, step: 0.5 };
  }

  _toMinutes(value) {
    const parts = String(value || "00:00:00").split(":");
    const h = Number(parts[0]) || 0;
    const m = Number(parts[1]) || 0;
    return Math.min(24 * 60, Math.max(0, h * 60 + m));
  }

  _fromMinutes(mins) {
    const clamped = Math.min(23 * 60 + 59, Math.max(0, Math.round(mins)));
    const h = String(Math.floor(clamped / 60)).padStart(2, "0");
    const m = String(clamped % 60).padStart(2, "0");
    return `${h}:${m}:00`;
  }

  _to12h(value) {
    const mins = this._toMinutes(value);
    const h24 = Math.floor(mins / 60);
    const m = mins % 60;
    const suffix = h24 >= 12 ? "PM" : "AM";
    const h = h24 % 12 || 12;
    return `${h}:${String(m).padStart(2, "0")} ${suffix}`;
  }

  _timeChoices() {
    const out = [];
    for (let mins = 0; mins < 24 * 60; mins += 15) {
      const value = this._fromMinutes(mins);
      out.push(`<option value="${value}">${this._to12h(value)}</option>`);
    }
    out.push(`<option value="23:59:59">11:59 PM</option>`);
    return out.join("");
  }

  _eventId() {
    return `evt_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
  }

  _fingerprint(block) {
    const days = [...(block.days || [])].sort((a, b) => a - b).join(",");
    return `${days}|${block.start_time}|${block.end_time}|${block.active}|${block.set_point ?? ""}|${block.fan_preference ? "1" : "0"}|${block.override_inactive_limits ? "1" : "0"}|${JSON.stringify(Object.entries(block.zone_modes || {}).sort())}`;
  }

  _roomBlocks(room) {
    return Array.isArray(room?.schedule?.blocks) ? room.schedule.blocks : [];
  }

  _roomsForEvent(eventId, fingerprint) {
    return this._roomData.filter((room) =>
      this._roomBlocks(room).some(
        (block) =>
          block.block_id === eventId ||
          (fingerprint && this._fingerprint(block) === fingerprint)
      )
    );
  }

  _zoneForRoom(room) {
    return this._zonesList().find((z) => z.zone_id === room.zone_id) || null;
  }

  _tone(room) {
    const ui = window.FlairZoningUi;
    const zone = this._zoneForRoom(room);
    const mode = String(
      (zone && ui?.zoneHvacMode
        ? ui.zoneHvacMode(this._hass, zone)
        : zone?.hvac_mode) || ""
    ).toLowerCase();
    if (mode.includes("cool")) return "cool";
    if (mode.includes("heat")) return "heat";
    return "idle";
  }

  _segmentsForDay(room, day) {
    const prevDay = (day + 6) % 7;
    const events = [];
    for (const block of this._roomBlocks(room)) {
      const days = block.days || [];
      const start = this._toMinutes(block.start_time);
      const end = this._toMinutes(block.end_time);
      if (end <= start) {
        if (days.includes(day)) {
          events.push({ block, start, end: 24 * 60 });
        }
        if (end > 0 && days.includes(prevDay)) {
          events.push({ block, start: 0, end });
        }
      } else if (days.includes(day)) {
        events.push({ block, start, end });
      }
    }
    events.sort((a, b) => a.start - b.start);
    const segs = [];
    let cursor = 0;
    for (const event of events) {
      if (event.start > cursor) {
        segs.push({ type: "gap", start: cursor, end: event.start });
      }
      segs.push({
        type: "event",
        start: event.start,
        end: event.end,
        block: event.block,
      });
      cursor = Math.max(cursor, event.end);
    }
    if (cursor < 24 * 60) segs.push({ type: "gap", start: cursor, end: 24 * 60 });
    return segs;
  }

  _segStyle(start, end, { gapPx = 0 } = {}) {
    const left = (start / (24 * 60)) * 100;
    const width = Math.max(0.8, ((end - start) / (24 * 60)) * 100);
    if (!gapPx) return `left:${left}%;width:${width}%;`;
    return `left:calc(${left}% + ${gapPx}px);width:calc(${width}% - ${gapPx}px);`;
  }

  _segLabel(seg, widthMins) {
    if (widthMins < 90) return "";
    if (seg.type === "gap") return this._defaultInactive ? "Inactive" : "";
    const fan = Boolean(seg.block.fan_preference);
    if (seg.block.active === "active") {
      const value = seg.block.set_point;
      const base =
        value == null || Number.isNaN(Number(value))
          ? "Active"
          : String(Math.round(Number(value)));
      return fan ? `${base} · Fan` : base;
    }
    return fan ? "Fan" : "Inactive";
  }

  _presetStorageKey() {
    return `flair_zoning.last_preset.${this._entryId || "default"}`;
  }

  _hiddenPresetKey() {
    return `flair_zoning.hidden_presets.${this._entryId || "default"}`;
  }

  _readHiddenPresetIds() {
    try {
      const raw = window.localStorage.getItem(this._hiddenPresetKey());
      const parsed = raw ? JSON.parse(raw) : [];
      return new Set(Array.isArray(parsed) ? parsed.map(String) : []);
    } catch (_err) {
      return new Set();
    }
  }

  _hidePresetId(presetId) {
    if (!presetId) return;
    const ids = this._readHiddenPresetIds();
    ids.add(String(presetId));
    try {
      window.localStorage.setItem(this._hiddenPresetKey(), JSON.stringify([...ids]));
    } catch (_err) {
      // ignore quota / private mode
    }
  }

  _isDeletedPreset(preset) {
    const name = String(preset?.name || "");
    const id = String(preset?.schedule_id || "");
    return (
      name.startsWith("__deleted__") ||
      name.startsWith("__room__") ||
      this._readHiddenPresetIds().has(id)
    );
  }

  _roomPresetName(parentId, roomId) {
    return `__room__${parentId}__${roomId}`;
  }

  _roomIdFromChildPreset(parentId, name) {
    const prefix = this._roomPresetName(parentId, "");
    const label = String(name || "");
    return label.startsWith(prefix) ? label.slice(prefix.length) : "";
  }

  _childPresets(parentId) {
    const prefix = `__room__${parentId}__`;
    return (this._allPresets || []).filter((p) => {
      const name = String(p.name || "");
      return name.startsWith(prefix) && !name.startsWith("__deleted__") &&
        !this._readHiddenPresetIds().has(String(p.schedule_id || ""));
    });
  }

  _visiblePresets(presets) {
    return (presets || []).filter((p) => !this._isDeletedPreset(p));
  }

  _readLastPreset() {
    try {
      return window.localStorage.getItem(this._presetStorageKey()) || "";
    } catch (_err) {
      return "";
    }
  }

  _writeLastPreset(presetId) {
    try {
      if (presetId) window.localStorage.setItem(this._presetStorageKey(), presetId);
      else window.localStorage.removeItem(this._presetStorageKey());
    } catch (_err) {
      // ignore quota / private mode
    }
  }

  _resolveSelectedPreset(listedId) {
    const valid = (id) =>
      Boolean(id) && this._presets.some((p) => p.schedule_id === id);
    if (valid(this._selectedPresetId)) return this._selectedPresetId;
    if (valid(listedId)) return listedId;
    if (valid(this._readLastPreset())) return this._readLastPreset();
    const names = this._roomData
      .map((room) => room.schedule?.name)
      .filter((name) => name && name !== "Schedule");
    if (!names.length) return "";
    const counts = new Map();
    for (const name of names) counts.set(name, (counts.get(name) || 0) + 1);
    let best = "";
    let bestCount = 0;
    counts.forEach((count, name) => {
      if (count > bestCount) {
        best = name;
        bestCount = count;
      }
    });
    return this._presets.find((p) => p.name === best)?.schedule_id || "";
  }

  async _load(status = "", keepName = false) {
    try {
      const listed = await this._call("flair_zoning/schedule/list");
      this._roomData = this._mergeRooms(listed.rooms);
      this._allPresets = listed.presets || [];
      this._presets = this._visiblePresets(this._allPresets);
      if (!this._zones.length && Array.isArray(listed.zones)) this._zones = listed.zones;
      if (typeof listed.schedule_default_inactive === "boolean") {
        this._defaultInactive = listed.schedule_default_inactive;
      }
      this._selectedPresetId = this._resolveSelectedPreset(
        listed.schedule_active_preset_id
      );
      if (this._selectedPresetId) this._writeLastPreset(this._selectedPresetId);
      if (!keepName) {
        const selected = this._presets.find(
          (p) => p.schedule_id === this._selectedPresetId
        );
        const named = this._roomData
          .map((r) => r.schedule?.name)
          .filter((name) => name && name !== "Schedule");
        this._scheduleName =
          selected?.name ||
          (this._scheduleName && this._scheduleName !== "Schedule"
            ? this._scheduleName
            : named[0] || this._presets[0]?.name || "Schedule");
      }
      if (!this._selectedZoneId) {
        this._selectedZoneId = this._zonesList()[0]?.zone_id || "orphan";
      }
      this._view = "list";
      this._paintList();
      this._setStatus(status);
    } catch (err) {
      this._setStatus(`Load failed: ${err}`);
    }
  }

  _paintList() {
    const view = this._root.getElementById("listView");
    const edit = this._root.getElementById("editView");
    edit.classList.add("hidden");
    view.classList.remove("hidden");
    const zones = this._zonesList();
    const orphan = this._roomsForZone("orphan");
    const tabs = [
      ...zones.map((z) => ({ id: z.zone_id, name: z.name })),
      ...(orphan.length ? [{ id: "orphan", name: "Other" }] : []),
    ];
    if (tabs.length && !tabs.some((t) => t.id === this._selectedZoneId)) {
      this._selectedZoneId = tabs[0].id;
    }
    const ticks = ["0", "3", "6", "9", "12", "3", "6", "9", "12"]
      .map((t) => `<span>${t}</span>`)
      .join("");
    const rooms = this._roomsForZone(this._selectedZoneId);
    const canDelete = this._presets.length > 0;
    view.innerHTML = `
      <h2>Schedule</h2>
      <label class="field"><span>Schedule Name</span>
        <input id="scheduleName" type="text" value="${this._esc(this._scheduleName)}" />
      </label>
      <p class="tz">${this._esc(this._timezoneLabel())}</p>
      <div class="default-row">
        <div>
          <h4>Default to Inactive</h4>
          <p>Rooms stay inactive unless a schedule event or hold says otherwise.</p>
        </div>
        <label class="switch">
          <input id="defaultInactive" type="checkbox" ${this._defaultInactive ? "checked" : ""} />
          <span></span>
        </label>
      </div>
      <div class="preset-row">
        <button type="button" id="applyPreset">Apply Preset</button>
        <button type="button" id="addPreset">Add Preset</button>
        <button type="button" class="danger" id="deletePreset" ${
          canDelete ? "" : "disabled"
        }>Delete Preset</button>
      </div>
      <div class="zone-tabs">
        ${tabs
          .map(
            (tab) =>
              `<button type="button" class="zone-tab ${
                tab.id === this._selectedZoneId ? "active" : ""
              }" data-zone="${this._esc(tab.id)}">${this._esc(tab.name)}</button>`
          )
          .join("")}
      </div>
      <div>
        ${
          rooms.length
            ? rooms.map((room) => this._renderRoomWeek(room, ticks)).join("")
            : `<p class="tz">No rooms in this zone.</p>`
        }
      </div>
      <button type="button" class="fab" id="addEvent">ADD EVENT</button>
    `;
    view.querySelector("#scheduleName").addEventListener("input", (e) => {
      this._scheduleName = e.target.value;
    });
    view.querySelector("#scheduleName").addEventListener("change", (e) => {
      this._scheduleName = e.target.value.trim() || this._scheduleName || "New Schedule";
      this._renameSchedules();
      void this._autosaveCurrentPreset();
    });
    view.querySelector("#defaultInactive").addEventListener("change", (e) => {
      this._defaultInactive = e.target.checked;
      this._paintList();
      this._saveDefaultInactive();
    });
    view.querySelector("#applyPreset").addEventListener("click", () =>
      this._openPresetPicker("apply")
    );
    view.querySelector("#addPreset").addEventListener("click", () => this._addPreset());
    view.querySelector("#deletePreset").addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      this._openPresetPicker("delete");
    });
    view.querySelectorAll(".zone-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._selectedZoneId = btn.getAttribute("data-zone");
        this._paintList();
      });
    });
    view.querySelectorAll(".seg.event").forEach((el) => {
      el.addEventListener("click", () =>
        this._openEditor({
          roomId: el.getAttribute("data-room"),
          blockId: el.getAttribute("data-id"),
        })
      );
    });
    view.querySelector("#addEvent").addEventListener("click", () => this._openEditor(null));
  }

  _renderRoomWeek(room, ticks) {
    const tone = this._tone(room);
    const days = FlairZoningScheduleCard.DAY_LABELS.map((label, day) => {
      const segs = this._segmentsForDay(room, day)
        .map((seg, index, all) => {
          const width = seg.end - seg.start;
          const labelText = this._segLabel(seg, width);
          const prevEvent = [...all.slice(0, index)]
            .reverse()
            .find((item) => item.type === "event");
          const abutsPrev =
            Boolean(prevEvent) &&
            seg.type === "event" &&
            seg.start - prevEvent.end <= 1;
          if (seg.type === "gap") {
            if (!this._defaultInactive) return "";
            return `<div class="seg gap" style="${this._segStyle(seg.start, seg.end)}">${this._esc(
              labelText
            )}</div>`;
          }
          const mode = seg.block.active === "active" ? `active ${tone}` : "inactive";
          return `<div class="seg event ${mode}" data-room="${this._esc(room.room_id)}"
            data-id="${this._esc(seg.block.block_id)}" style="${this._segStyle(
              seg.start,
              seg.end,
              { gapPx: abutsPrev ? 2 : 0 }
            )}">${this._esc(labelText)}</div>`;
        })
        .join("");
      return `<div class="day-row"><div class="day-lab">${label}</div><div class="track">${segs}</div></div>`;
    }).join("");
    return `
      <div class="room-block">
        <div class="room-title">${this._esc(room.name)}</div>
        ${days}
        <div class="axis"><div></div><div class="axis-line">${ticks}</div></div>
      </div>`;
  }

  _openEditor(target) {
    let eventId = this._eventId();
    let days = [0, 1, 2, 3, 4, 5, 6];
    let start = "08:00:00";
    let end = "19:00:00";
    let active = "active";
    let roomIds = [];
    let sourceIds = [];
    let setPoint = null;
    let fanPreference = false;
    let overrideInactive = false;
    let zoneModes = {};
    if (target) {
      const room = this._roomData.find((r) => r.room_id === target.roomId);
      const block = this._roomBlocks(room).find((b) => b.block_id === target.blockId);
      if (block) {
        eventId = String(block.block_id || eventId);
        days = [...(block.days || [])];
        start = block.start_time || start;
        end = block.end_time || end;
        active = block.active || "inactive";
        if (block.set_point != null) setPoint = Number(block.set_point);
        fanPreference = Boolean(block.fan_preference);
        overrideInactive = Boolean(block.override_inactive_limits);
        zoneModes = { ...(block.zone_modes || {}) };
        const matched = this._roomsForEvent(eventId, this._fingerprint(block));
        roomIds = matched.map((r) => r.room_id);
        sourceIds = [
          ...new Set(
            matched.flatMap((r) =>
              this._roomBlocks(r)
                .filter(
                  (b) =>
                    b.block_id === eventId || this._fingerprint(b) === this._fingerprint(block)
                )
                .map((b) => b.block_id)
            )
          ),
        ];
      }
    }
    const bounds = this._comfortBounds(roomIds);
    if (!Number.isFinite(setPoint)) {
      setPoint = bounds.min + (bounds.max - bounds.min) / 2;
    }
    this._editor = {
      isNew: !target,
      originalId: target?.blockId || null,
      sourceIds,
      eventId,
      days,
      start,
      end,
      active,
      setPoint,
      fanPreference,
      overrideInactive,
      zoneModes,
      roomIds,
    };
    this._view = "edit";
    this._paintEditor();
  }

  _paintEditor() {
    const view = this._root.getElementById("listView");
    const edit = this._root.getElementById("editView");
    view.classList.add("hidden");
    edit.classList.remove("hidden");
    const ed = this._editor;
    const unit = this._tempUnit();
    const bounds = this._comfortBounds(ed.roomIds);
    const dayChecks = FlairZoningScheduleCard.DAY_LABELS.map(
      (label, i) => `
        <label class="day-check">${label}
          <input type="checkbox" class="day-cb" value="${i}" ${
            ed.days.includes(i) ? "checked" : ""
          } />
          <span class="box"></span>
        </label>`
    ).join("");
    const roomChecks = this._roomsGroupedByZone()
      .map((group) => {
        const items = group.rooms
          .map(
            (room) => `
        <label class="room-check">
          <input type="checkbox" class="room-cb" value="${this._esc(room.room_id)}" ${
            ed.roomIds.includes(room.room_id) ? "checked" : ""
          } />
          ${this._esc(room.name)}
        </label>`
          )
          .join("");
        return `<div class="room-zone"><div class="zone-head">${this._esc(group.name)}</div>${items}</div>`;
      })
      .join("");
    const zoneModeRows = this._zonesList()
      .map(
        (zone) => `
      <label class="outline field"><span>${this._esc(zone.name)}</span>
        <select class="zone-mode" data-zone="${this._esc(zone.zone_id)}">
          <option value="">No change</option>
          ${FlairZoningScheduleCard.ZONE_MODES.map(
            ([value, label]) =>
              `<option value="${value}" ${
                ed.zoneModes?.[zone.zone_id] === value ? "selected" : ""
              }>${label}</option>`
          ).join("")}
        </select>
      </label>`
      )
      .join("");
    const setPoint = Number.isFinite(Number(ed.setPoint))
      ? Number(ed.setPoint)
      : bounds.min;
    edit.innerHTML = `
      <div class="editor-top">
        <button type="button" class="back" id="editorBack" title="Back">‹</button>
        <h2>${ed.isNew ? "Add Schedule Event" : "Edit Schedule Event"}</h2>
      </div>
      <div class="time-row">
        <label class="outline"><span>Start</span>
          <select id="start">${this._timeChoices()}</select>
        </label>
        <label class="outline"><span>End</span>
          <select id="end">${this._timeChoices()}</select>
        </label>
      </div>
      <div class="days">${dayChecks}</div>
      <label class="outline field"><span>Mode</span>
        <select id="mode">
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </select>
      </label>
      <div class="setpoint ${ed.active === "active" ? "" : "hidden"}" id="setPointRow">
        <label>Set Point: <span id="setPointLabel">${setPoint}${unit}</span></label>
        <input id="setPoint" type="range" min="${bounds.min}" max="${bounds.max}"
          step="${bounds.step}" value="${setPoint}" />
      </div>
      <div class="fan-row">
        <div>
          <h4>Fan</h4>
          <p>Turn the zone fan on for the length of this event.</p>
        </div>
        <label class="switch">
          <input id="fanOn" type="checkbox" ${ed.fanPreference ? "checked" : ""} />
          <span></span>
        </label>
      </div>
      <div class="fan-row">
        <div>
          <h4>Override min/max on inactive rooms</h4>
          <p>While this event is on, inactive rooms in the same zone as the selected rooms won't call for heat or cool, unless they go outside the safety floor/ceiling in global settings.</p>
        </div>
        <label class="switch">
          <input id="overrideInactive" type="checkbox" ${ed.overrideInactive ? "checked" : ""} />
          <span></span>
        </label>
      </div>
      <h4>Zone modes</h4>
      <p class="tz">Set a zone's HVAC mode while this event is on. The previous mode comes back when it ends.</p>
      ${zoneModeRows}
      <h3>Rooms</h3>
      <div class="room-zones">${roomChecks}</div>
      <div class="footer">
        <button type="button" class="text-btn ${ed.isNew ? "hidden" : ""}" id="deleteEvent">DELETE</button>
        <button type="button" class="done" id="doneEvent">DONE</button>
      </div>
    `;
    edit.querySelector("#start").value = this._nearestChoice(ed.start);
    edit.querySelector("#end").value = this._nearestChoice(ed.end);
    edit.querySelector("#mode").value = ed.active === "active" ? "active" : "inactive";
    edit.querySelector("#editorBack").addEventListener("click", () => this._closeEditor());
    edit.querySelector("#mode").addEventListener("change", (e) => {
      this._editor.active = e.target.value;
      edit.querySelector("#setPointRow").classList.toggle("hidden", e.target.value !== "active");
    });
    edit.querySelector("#setPoint").addEventListener("input", (e) => {
      const value = Number(e.target.value);
      this._editor.setPoint = value;
      edit.querySelector("#setPointLabel").textContent = `${value}${unit}`;
    });
    edit.querySelector("#fanOn").addEventListener("change", (e) => {
      this._editor.fanPreference = Boolean(e.target.checked);
    });
    edit.querySelector("#overrideInactive").addEventListener("change", (e) => {
      this._editor.overrideInactive = Boolean(e.target.checked);
    });
    edit.querySelectorAll(".zone-mode").forEach((sel) => {
      sel.addEventListener("change", () => {
        this._editor.zoneModes = this._readZoneModes(edit);
      });
    });
    edit.querySelectorAll(".room-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        this._editor.roomIds = [...edit.querySelectorAll(".room-cb")]
          .filter((box) => box.checked)
          .map((box) => box.value);
        const next = this._comfortBounds(this._editor.roomIds);
        const slider = edit.querySelector("#setPoint");
        if (!slider) return;
        slider.min = String(next.min);
        slider.max = String(next.max);
        const value = Math.min(next.max, Math.max(next.min, Number(slider.value)));
        slider.value = String(value);
        this._editor.setPoint = value;
        edit.querySelector("#setPointLabel").textContent = `${value}${unit}`;
      });
    });
    edit.querySelector("#doneEvent").addEventListener("click", () => this._saveEditor());
    edit.querySelector("#deleteEvent").addEventListener("click", () => this._deleteEditor());
    this._editorBaseline = this._formSnapshot(this._readEditor());
  }

  _formSnapshot(form) {
    return JSON.stringify({
      days: [...(form.days || [])].map(Number).sort((a, b) => a - b),
      roomIds: [...(form.roomIds || [])].map(String).sort(),
      start: form.start,
      end: form.end,
      active: form.active,
      setPoint: form.setPoint == null || Number.isNaN(Number(form.setPoint))
        ? null
        : Number(form.setPoint),
      fanPreference: Boolean(form.fanPreference),
      overrideInactive: Boolean(form.overrideInactive),
      zoneModes: Object.entries(form.zoneModes || {}).sort(),
    });
  }

  _readZoneModes(edit) {
    const modes = {};
    edit.querySelectorAll(".zone-mode").forEach((sel) => {
      if (sel.value) modes[sel.getAttribute("data-zone")] = sel.value;
    });
    return modes;
  }

  _closeEditor() {
    this._closePresetPicker();
    this._view = "list";
    this._editor = null;
    this._editorBaseline = null;
    this._paintList();
  }

  _nearestChoice(value) {
    const wanted = this._toMinutes(value);
    let best = "00:00:00";
    let bestDiff = 99 * 60;
    for (let mins = 0; mins < 24 * 60; mins += 15) {
      const diff = Math.abs(mins - wanted);
      if (diff < bestDiff) {
        bestDiff = diff;
        best = this._fromMinutes(mins);
      }
    }
    if (String(value).startsWith("23:59")) return "23:59:59";
    return best;
  }

  _readEditor() {
    const edit = this._root.getElementById("editView");
    const days = [...edit.querySelectorAll(".day-cb")]
      .filter((cb) => cb.checked)
      .map((cb) => Number(cb.value));
    const roomIds = [...edit.querySelectorAll(".room-cb")]
      .filter((cb) => cb.checked)
      .map((cb) => cb.value);
    const active = edit.querySelector("#mode").value || "inactive";
    return {
      days,
      roomIds,
      start: edit.querySelector("#start").value,
      end: edit.querySelector("#end").value,
      active,
      setPoint: active === "active" ? Number(edit.querySelector("#setPoint").value) : null,
      fanPreference: Boolean(edit.querySelector("#fanOn")?.checked),
      overrideInactive: Boolean(edit.querySelector("#overrideInactive")?.checked),
      zoneModes: this._readZoneModes(edit),
    };
  }

  _blockPayload(eventId, form) {
    return {
      block_id: eventId,
      days: form.days,
      start_time: form.start,
      end_time: form.end,
      active: form.active,
      set_point: form.setPoint,
      set_point_heat: null,
      set_point_cool: null,
      min: null,
      max: null,
      fan_preference: Boolean(form.fanPreference),
      zone_hvac_mode: null,
      override_inactive_limits: Boolean(form.overrideInactive),
      zone_modes: { ...(form.zoneModes || {}) },
    };
  }

  async _saveRoomSchedule(room, blocks) {
    const current = room.schedule || {};
    const result = await this._call("flair_zoning/schedule/save", {
      room_id: room.room_id,
      schedule: {
        schedule_id: current.schedule_id || "",
        name: this._scheduleName || current.name || "Schedule",
        blocks,
      },
    });
    room.schedule = result.schedule;
    room.schedule_id = result.schedule?.schedule_id || room.schedule_id;
  }

  async _saveEditor() {
    const form = this._readEditor();
    const unchanged = this._formSnapshot(form) === this._editorBaseline;
    const emptyNew = Boolean(this._editor?.isNew) && !form.roomIds.length;
    if (unchanged || emptyNew) {
      this._closeEditor();
      return;
    }
    if (!form.days.length) {
      this._setStatus("Pick at least one day");
      return;
    }
    if (!form.roomIds.length) {
      this._setStatus("Pick at least one room");
      return;
    }
    const eventId = this._editor.eventId;
    const dropIds = new Set(
      [eventId, this._editor.originalId, ...(this._editor.sourceIds || [])].filter(Boolean)
    );
    const block = this._blockPayload(eventId, form);
    const selected = new Set(form.roomIds);
    this._setBusy("Saving event…");
    try {
      if (Object.keys(block.zone_modes).length) {
        const check = await this._call("flair_zoning/schedule/validate_event", {
          block,
          ignore_block_ids: [...dropIds],
        });
        if (check.conflict) {
          this._setStatus(check.conflict);
          return;
        }
      }
      for (const room of this._roomData) {
        const had = this._roomBlocks(room).some((b) => dropIds.has(b.block_id));
        const existing = this._roomBlocks(room).filter((b) => !dropIds.has(b.block_id));
        if (selected.has(room.room_id)) existing.push(block);
        if (selected.has(room.room_id) || had) {
          await this._saveRoomSchedule(room, existing);
        }
      }
      this._view = "list";
      this._editor = null;
      this._editorBaseline = null;
      await this._autosaveCurrentPreset();
      await this._load("Event saved");
    } catch (err) {
      this._setStatus(`Save failed: ${this._errText(err)}`);
    } finally {
      this._clearBusy();
    }
  }

  async _deleteEditor() {
    const dropIds = new Set(
      [this._editor.eventId, this._editor.originalId, ...(this._editor.sourceIds || [])].filter(
        Boolean
      )
    );
    if (!dropIds.size) {
      this._view = "list";
      this._paintList();
      return;
    }
    this._setBusy("Deleting event…");
    try {
      for (const room of this._roomData) {
        const next = this._roomBlocks(room).filter((b) => !dropIds.has(b.block_id));
        if (next.length !== this._roomBlocks(room).length) {
          await this._saveRoomSchedule(room, next);
        }
      }
      this._view = "list";
      await this._autosaveCurrentPreset();
      await this._load("Event deleted");
    } catch (err) {
      this._setStatus(`Delete failed: ${err}`);
    } finally {
      this._clearBusy();
    }
  }

  async _renameSchedules() {
    try {
      for (const room of this._roomData) {
        if (!room.schedule) continue;
        await this._saveRoomSchedule(room, this._roomBlocks(room));
      }
      this._setStatus("Schedule name saved");
    } catch (err) {
      this._setStatus(`Rename failed: ${err}`);
    }
  }

  async _saveDefaultInactive() {
    try {
      await this._call("flair_zoning/global_options/save", {
        global_options: { schedule_default_inactive: this._defaultInactive },
      });
      this._setStatus(
        this._defaultInactive
          ? "Unscheduled time will keep rooms inactive"
          : "Unscheduled time will leave rooms as they are"
      );
    } catch (err) {
      this._setStatus(`Could not save default: ${err}`);
    }
  }

  _closePresetPicker() {
    const overlay = this._root?.getElementById("presetOverlay");
    if (!overlay) return;
    overlay.classList.add("hidden");
    overlay.innerHTML = "";
  }

  _openPresetPicker(mode) {
    const overlay = this._root?.getElementById("presetOverlay");
    if (!overlay) return;
    const deleting = mode === "delete";
    const items = deleting
      ? this._presets.map((p) => ({
          id: p.schedule_id,
          name: p.name || "Preset",
        }))
      : [
          { id: "", name: "No Schedule" },
          ...this._presets.map((p) => ({
            id: p.schedule_id,
            name: p.name || "Preset",
          })),
        ];
    overlay.innerHTML = `
      <div class="preset-sheet">
        <h3>${deleting ? "Delete preset" : "Apply preset"}</h3>
        ${
          items.length
            ? items
                .map(
                  (item) => `
          <button type="button" class="preset-choice ${
            item.id === this._selectedPresetId ? "current" : ""
          }" data-preset-id="${this._esc(item.id)}">${this._esc(item.name)}</button>`
                )
                .join("")
            : `<div class="preset-empty">No presets to ${deleting ? "delete" : "apply"}.</div>`
        }
      </div>`;
    overlay.classList.remove("hidden");
    overlay.onclick = (ev) => {
      if (ev.target === overlay) this._closePresetPicker();
    };
    overlay.querySelectorAll("[data-preset-id]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const presetId = btn.getAttribute("data-preset-id") || "";
        this._closePresetPicker();
        if (deleting) void this._deletePreset(presetId);
        else void this._applyPreset(presetId);
      });
    });
  }

  _uniquePresetName(base) {
    const used = new Set(
      this._presets.map((p) => String(p.name || "").trim().toLowerCase())
    );
    if (!used.has(base.toLowerCase())) return base;
    let n = 2;
    while (used.has(`${base} ${n}`.toLowerCase())) n += 1;
    return `${base} ${n}`;
  }

  _presetRoom() {
    return (
      this._roomsForZone(this._selectedZoneId).find((r) => r.schedule_id || r.schedule) ||
      this._roomData.find((r) => r.schedule_id || r.schedule) ||
      this._roomData[0] ||
      null
    );
  }

  async _autosaveCurrentPreset() {
    const presetId = this._selectedPresetId;
    if (!presetId) return;
    const name = this._readScheduleName();
    this._scheduleName = name;
    try {
      const room = this._presetRoom();
      if (room && !room.schedule_id && !room.schedule) {
        await this._saveRoomSchedule(room, this._roomBlocks(room));
      }
      const payload = { name, preset_id: presetId };
      if (room?.room_id) payload.room_id = room.room_id;
      await this._call("flair_zoning/schedule/save_preset", payload);
      await this._snapshotPresetRooms(presetId);
    } catch (err) {
      this._setStatus(`Preset auto-save failed: ${this._errText(err)}`);
    }
  }

  async _applyPreset(presetId) {
    if (!presetId) {
      this._setBusy("Clearing schedule…");
      try {
        await this._clearSchedule();
      } finally {
        this._clearBusy();
      }
      return;
    }
    const children = this._childPresets(presetId);
    if (!children.length) {
      this._setStatus(
        "This preset has no per-room snapshot. Add Preset again after the rooms look right."
      );
      return;
    }
    const preset = this._presets.find((p) => p.schedule_id === presetId);
    const label = preset?.name || "Schedule";
    this._setBusy(`Applying ${label}…`);
    try {
      this._scheduleName = label;
      for (const child of children) {
        const roomId = this._roomIdFromChildPreset(presetId, child.name);
        if (!roomId || !this._roomData.some((r) => r.room_id === roomId)) continue;
        await this._call("flair_zoning/schedule/save", {
          room_id: roomId,
          schedule: {
            schedule_id: "",
            name: label,
            blocks: child.blocks || [],
          },
        });
      }
      this._selectedPresetId = presetId;
      this._writeLastPreset(presetId);
      try {
        await this._call("flair_zoning/global_options/save", {
          global_options: { schedule_active_preset_id: presetId },
        });
      } catch (_err) {
        // apply still succeeded; local selection is enough
      }
      await this._load(`Applied ${label}`, true);
    } catch (err) {
      this._setStatus(`Apply failed: ${this._errText(err)}`);
    } finally {
      this._clearBusy();
    }
  }

  async _clearSchedule(status = "Schedule cleared") {
    this._scheduleName = "Schedule";
    this._selectedPresetId = "";
    this._writeLastPreset("");
    try {
      for (const room of this._roomData) {
        await this._saveRoomSchedule(room, []);
      }
      try {
        await this._call("flair_zoning/global_options/save", {
          global_options: { schedule_active_preset_id: null },
        });
      } catch (_err) {
        /* selection already cleared locally */
      }
      await this._load(status, true);
    } catch (err) {
      this._setStatus(`Clear failed: ${this._errText(err)}`);
    }
  }

  _readScheduleName() {
    const el = this._root?.querySelector("#scheduleName");
    const typed = el && typeof el.value === "string" ? el.value.trim() : "";
    return typed || (this._scheduleName || "").trim() || "Schedule";
  }

  async _snapshotPresetRooms(parentId) {
    if (!parentId) return;
    for (const room of this._roomData) {
      if (!room.room_id) continue;
      if (!room.schedule_id && !room.schedule) {
        await this._saveRoomSchedule(room, []);
      }
      const name = this._roomPresetName(parentId, room.room_id);
      const existing = (this._allPresets || []).find(
        (p) => String(p.name || "") === name
      );
      const payload = { name, room_id: room.room_id };
      if (existing?.schedule_id) payload.preset_id = existing.schedule_id;
      await this._call("flair_zoning/schedule/save_preset", payload);
    }
  }

  async _addPreset() {
    const name = this._uniquePresetName("New Schedule");
    this._scheduleName = name;
    this._setBusy("Adding preset…");
    try {
      let room = this._presetRoom();
      if (room && !room.schedule_id && !room.schedule) {
        await this._saveRoomSchedule(room, this._roomBlocks(room));
      }
      const payload = { name };
      if (room?.room_id) payload.room_id = room.room_id;
      const result = await this._call("flair_zoning/schedule/save_preset", payload);
      this._selectedPresetId = result?.preset?.schedule_id || "";
      await this._snapshotPresetRooms(this._selectedPresetId);
      await this._renameSchedules();
      try {
        await this._call("flair_zoning/global_options/save", {
          global_options: { schedule_active_preset_id: this._selectedPresetId || null },
        });
      } catch (_err) {
        /* local selection is enough */
      }
      this._writeLastPreset(this._selectedPresetId);
      await this._load(`Preset "${name}" added`, true);
    } catch (err) {
      this._setStatus(`Add preset failed: ${this._errText(err)}`);
    } finally {
      this._clearBusy();
    }
  }

  async _deletePreset(presetId) {
    if (!presetId) {
      this._setStatus("No Schedule cannot be deleted");
      return;
    }
    const preset = this._presets.find((p) => p.schedule_id === presetId);
    const label = preset?.name || "this preset";
    const wasCurrent = this._selectedPresetId === presetId;
    const children = this._childPresets(presetId);
    this._hidePresetId(presetId);
    for (const child of children) {
      this._hidePresetId(child.schedule_id);
    }
    this._presets = this._presets.filter((p) => p.schedule_id !== presetId);
    if (wasCurrent) this._selectedPresetId = "";
    this._setBusy(`Deleting ${label}…`);
    try {
      let room = this._presetRoom();
      if (room && !room.schedule_id && !room.schedule) {
        await this._saveRoomSchedule(room, []);
      }
      const payload = {
        name: `__deleted__${presetId}`,
        preset_id: presetId,
      };
      if (room?.room_id) payload.room_id = room.room_id;
      await this._call("flair_zoning/schedule/save_preset", payload);
      for (const child of children) {
        try {
          await this._call("flair_zoning/schedule/save_preset", {
            name: `__deleted__${child.schedule_id}`,
            preset_id: child.schedule_id,
            room_id: room?.room_id,
          });
        } catch (_childErr) {
          /* hidden locally */
        }
      }
    } catch (_err) {
      // Already hidden in this UI.
    }
    try {
      if (wasCurrent) {
        await this._clearSchedule(`Preset "${label}" deleted. No Schedule applied.`);
        return;
      }
      await this._load(`Preset "${label}" deleted`, true);
    } finally {
      this._clearBusy();
    }
  }
}

if (window.FlairZoningUi && window.FlairZoningUi.registerCard) {
  window.FlairZoningUi.registerCard(
    "flair-zoning-schedule-card",
    FlairZoningScheduleCard,
    "0.3.195"
  );
} else if (!customElements.get("flair-zoning-schedule-card")) {
  customElements.define("flair-zoning-schedule-card", FlairZoningScheduleCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "flair-zoning-schedule-card")) {
  window.customCards.push({
    type: "flair-zoning-schedule-card",
    name: "Flair Zoning Schedule Card",
    description: "Flair-style room schedules and event editor",
  });
}
