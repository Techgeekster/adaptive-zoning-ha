/**
 * Flair Zoning home — one column per zone (settings + rooms), structure status once at top.
 */
class FlairZoningHomeCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._zones = Array.isArray(this._config.zones) ? this._config.zones : [];
    this._entryId = this._config.entry_id || this._entryId || "";
    this._dashboardPath = this._config.dashboard_path || "flair-zoning";
    this._navigationMode = this._config.navigation_mode || "internal";
    this._editor = null;
    const incoming = Array.isArray(this._config.rooms) ? this._config.rooms.slice() : [];
    this._rooms = incoming;
    this._hydrateOrder();
    if (this._dragging) return;
    if (this._root && this._hass) this._update();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._renderShell();
    if (!this._dragging) this._update();
  }

  getCardSize() {
    return 6;
  }

  _ui() {
    return window.FlairZoningUi;
  }

  _roomsForZone(zoneId) {
    return this._rooms
      .filter((r) => r.zone_id === zoneId)
      .slice()
      .sort((a, b) => {
        const ai = Number(a.sort_index);
        const bi = Number(b.sort_index);
        const aHas = Number.isFinite(ai);
        const bHas = Number.isFinite(bi);
        if (aHas && bHas && ai !== bi) return ai - bi;
        return String(a.name || "").localeCompare(String(b.name || ""));
      });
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
          box-sizing: border-box;
          font-family: var(--ha-font-family-body, Roboto, sans-serif);
        }
        .card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          padding: 16px 20px 20px;
          box-shadow: var(--ha-card-box-shadow, none);
          border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, transparent);
          box-sizing: border-box;
          width: 100%;
          max-width: none;
        }
        .top-row {
          display: flex;
          flex-wrap: wrap;
          align-items: stretch;
          justify-content: space-between;
          gap: 12px;
          margin: 0 0 10px;
          width: 100%;
        }
        .title-stack {
          flex: 0 1 auto;
          min-width: 0;
          max-width: 520px;
          padding-bottom: 4px;
        }
        h2 { margin: 0 0 4px; font-size: 1.5rem; font-weight: 600; }
        .subtitle { margin: 0; font-size: 0.9rem; opacity: 0.72; }
        #structureBanner {
          flex: 1 1 220px;
          margin-left: auto;
          min-width: 180px;
          max-width: 100%;
        }
        .structure-banner {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 6px 10px;
          margin: 0 0 0 auto;
          min-height: 100%;
          width: 100%;
          max-width: 100%;
          border-radius: 12px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          box-sizing: border-box;
        }
        .structure-banner.ok {
          border-color: color-mix(in srgb, var(--success-color, #4caf50) 55%, transparent);
        }
        .structure-banner.warn {
          border-color: color-mix(in srgb, var(--warning-color, #ff9800) 70%, transparent);
        }
        .structure-dot {
          width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0;
          background: var(--warning-color, #ff9800);
        }
        .structure-banner.ok .structure-dot { background: var(--success-color, #4caf50); }
        .structure-label { font-size: 0.72rem; opacity: 0.65; }
        .structure-value { font-size: 0.85rem; font-weight: 600; }
        .structure-sub { font-size: 0.72rem; opacity: 0.72; }
        #zoneColumns {
          display: grid;
          grid-template-columns: repeat(var(--zone-count, 1), minmax(0, 1fr));
          gap: var(--zone-gap, 16px);
          width: 100%;
        }
        @media (max-width: 800px) {
          #zoneColumns { grid-template-columns: minmax(0, 1fr); }
          .card { padding: 14px; }
        }
        @media (max-width: 520px) {
          .top-row {
            flex-direction: column;
            align-items: stretch;
          }
          .title-stack {
            max-width: none;
            padding-bottom: 0;
          }
          #structureBanner {
            flex: 1 1 auto;
            margin-left: 0;
            min-width: 0;
          }
          .structure-banner {
            margin-left: 0;
          }
        }
        .zone-column {
          min-width: 0;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          border-radius: 12px;
          padding: 12px 14px 8px;
          box-sizing: border-box;
        }
        .zone-name {
          font-size: 0.85rem; font-weight: 600; margin: 0 0 10px;
        }
        .status-grid {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 8px;
          width: 100%;
          margin-bottom: 8px;
        }
        .zone-advanced-host {
          margin: 0 0 10px;
          min-height: 0;
        }
        .fz-zone-advanced {
          margin-top: 4px;
        }
        .fz-zone-advanced summary {
          cursor: pointer;
          font-weight: 600;
          font-size: 0.85rem;
          padding: 6px 0;
          list-style: none;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .fz-zone-advanced summary::-webkit-details-marker { display: none; }
        .fz-zone-advanced summary .chev {
          opacity: 0.55;
          transition: transform 0.15s ease;
        }
        .fz-zone-advanced[open] summary .chev { transform: rotate(90deg); }
        .fz-zone-advanced-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 10px;
          padding: 4px 0 8px;
        }
        .fz-advanced-section-title {
          font-size: 0.78rem;
          font-weight: 600;
          opacity: 0.8;
          margin: 8px 0 4px;
        }
        .fz-advanced-section-hint {
          font-size: 0.75rem;
          line-height: 1.4;
          opacity: 0.68;
          margin: 0 0 8px;
        }
        .fz-zone-field {
          display: flex;
          flex-direction: column;
          gap: 6px;
          font-size: 0.82rem;
        }
        .fz-zone-field.disabled { opacity: 0.72; }
        .fz-zone-field-title { font-weight: 500; opacity: 0.95; }
        .fz-zone-inherit {
          display: flex;
          align-items: flex-start;
          gap: 8px;
          line-height: 1.35;
          opacity: 0.88;
        }
        .fz-zone-input {
          width: 100%;
          box-sizing: border-box;
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: var(--card-background-color, transparent);
          color: inherit;
          font: inherit;
        }
        .fz-zone-input:disabled { opacity: 0.55; cursor: not-allowed; }
        select.fz-select {
          cursor: pointer;
          appearance: none;
          -webkit-appearance: none;
          padding-right: 32px;
          background-repeat: no-repeat;
          background-position: right 8px center;
          background-size: 16px;
          background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='%23888' d='M7 10l5 5 5-5z'/%3E%3C/svg%3E");
        }
        @media (max-width: 520px) {
          .status-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        .stat {
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          border-radius: 12px; padding: 10px 10px; min-height: 64px; box-sizing: border-box;
          text-align: left; cursor: pointer; background: transparent; color: inherit;
          font: inherit; width: 100%; min-width: 0;
        }
        .stat:hover { background: var(--secondary-background-color, rgba(255,255,255,0.04)); }
        .stat-label { font-size: 0.72rem; opacity: 0.65; margin-bottom: 4px; display: block; }
        .stat-value {
          font-size: 1rem; font-weight: 600; line-height: 1.25; display: block;
          white-space: normal; overflow: visible; word-break: break-word;
        }
        .stat-sub {
          font-size: 0.72rem; opacity: 0.7; margin-top: 2px; display: block; line-height: 1.25;
          white-space: normal; overflow: visible; word-break: break-word;
        }
        .room-zone-count { font-size: 0.75rem; opacity: 0.65; margin: 8px 0 4px; }
        .room-list { display: grid; gap: 0; }
        .room-row {
          display: grid; grid-template-columns: auto 1fr auto; gap: 8px; align-items: center;
          padding: 14px 4px; border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          cursor: pointer; touch-action: pan-y;
        }
        .room-row.dragging {
          opacity: 0.4;
          background: var(--secondary-background-color, rgba(255,255,255,0.08));
        }
        .drag-handle {
          cursor: grab; padding: 12px 10px; margin: -8px 0 -8px -4px; opacity: 0.55;
          font-size: 1.2rem; line-height: 1; letter-spacing: -2px;
          min-width: 40px; min-height: 44px; box-sizing: border-box;
          display: grid; place-items: center;
          touch-action: none; user-select: none;
        }
        .drag-handle:active { cursor: grabbing; }
        .room-row:hover { background: var(--secondary-background-color, rgba(255,255,255,0.03)); }
        .room-name-row {
          display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px;
          margin: 0 0 4px;
        }
        .room-name {
          font-size: 1rem; font-weight: 600; margin: 0;
          white-space: normal; overflow: visible;
        }
        .room-active-badge {
          display: inline-flex; align-items: center;
          font-size: 0.68rem; font-weight: 650; letter-spacing: 0.02em;
          line-height: 1; padding: 3px 7px; border-radius: 999px;
          color: var(--primary-text-color, #fff);
          background: color-mix(in srgb, var(--success-color, #4caf50) 78%, transparent);
          border: 1px solid color-mix(in srgb, var(--success-color, #4caf50) 55%, transparent);
        }
        .room-override-badge {
          display: inline-flex; align-items: center;
          font-size: 0.68rem; font-weight: 650; letter-spacing: 0.02em;
          line-height: 1; padding: 3px 7px; border-radius: 999px;
          color: var(--primary-text-color, #fff);
          background: color-mix(in srgb, var(--warning-color, #ff9800) 78%, transparent);
          border: 1px solid color-mix(in srgb, var(--warning-color, #ff9800) 55%, transparent);
        }
        .room-auto-btn {
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: inherit;
          border-radius: 999px;
          font-size: 0.72rem;
          font-weight: 600;
          padding: 4px 10px;
          cursor: pointer;
          white-space: nowrap;
        }
        .room-auto-btn:hover {
          background: var(--primary-color, #03a9f4);
          color: var(--text-primary-color, #fff);
          border-color: transparent;
        }
        .room-actions {
          display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
        }
        .room-meta {
          font-size: 0.85rem; opacity: 0.72; margin: 0;
          white-space: normal; overflow: visible;
        }
        .thermo {
          width: 54px; height: 54px; position: relative; pointer-events: none; flex: 0 0 auto;
        }
        .thermo svg { width: 54px; height: 54px; display: block; }
        .thermo-track { stroke: var(--divider-color, rgba(255,255,255,0.22)); fill: none; }
        .thermo-arc { fill: none; stroke-linecap: round; }
        .thermo.cool .thermo-arc { stroke: #42a5f5; }
        .thermo.heat .thermo-arc { stroke: #ef5350; }
        .thermo.idle .thermo-arc { stroke: #ffca28; }
        .thermo-tick { stroke: var(--divider-color, rgba(255,255,255,0.35)); stroke-width: 1.2; }
        .thermo-knob { fill: currentColor; stroke: var(--ha-card-background, var(--card-background-color, #1c1c1c)); stroke-width: 1.4; }
        .thermo.cool { color: #42a5f5; }
        .thermo.heat { color: #ef5350; }
        .thermo.idle { color: #ffca28; }
        .thermo-face {
          fill: var(--ha-card-background, var(--card-background-color, #1c1c1c));
          stroke: var(--divider-color, rgba(255,255,255,0.12));
          stroke-width: 1;
        }
        .thermo-num {
          position: absolute; inset: 0;
          display: grid; place-items: center;
          font-size: 0.82rem; font-weight: 700; line-height: 1;
          pointer-events: none; color: inherit;
        }
        .empty-msg { opacity: 0.7; font-size: 0.9rem; padding: 12px 0; }
        .editor {
          margin: 0 0 16px; padding: 16px; border-radius: 12px;
          border: 2px solid var(--primary-color, #03a9f4);
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
        }
        .editor h4 { margin: 0 0 10px; font-size: 0.85rem; }
        .editor-field { margin: 0 0 10px; }
        .editor-field label {
          display: block; font-size: 0.78rem; opacity: 0.75; margin: 0 0 4px;
        }
        .editor-row {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: 12px;
          margin: 0 0 12px;
          max-width: 420px;
        }
        .editor-row .editor-field { margin: 0; }
        .editor-row .editor input,
        .editor-row input { margin-bottom: 0; }
        .editor select, .editor input {
          width: 100%; font: inherit; padding: 8px 10px; border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15));
          background: var(--primary-background-color, transparent); color: inherit;
          margin-bottom: 8px; box-sizing: border-box;
        }
        .editor-actions { display: flex; gap: 8px; }
        .editor-actions button {
          font: inherit; padding: 8px 12px; border-radius: 8px; cursor: pointer;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15)); background: transparent; color: inherit;
        }
        .editor-actions button.primary {
          background: var(--primary-color, #03a9f4); color: #fff; border-color: transparent;
        }
        .duration-grid {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 8px;
          margin: 12px 0 6px;
        }
        .duration-btn {
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15));
          border-radius: 8px;
          padding: 8px 6px;
          background: transparent;
          color: inherit;
          cursor: pointer;
          font: inherit;
          font-size: 0.82rem;
        }
        .duration-btn:hover {
          background: var(--secondary-background-color, rgba(255,255,255,0.05));
        }
      </style>
      <div class="card">
        <div class="top-row">
          <div class="title-stack">
            <h2>Flair Zoning</h2>
            <p class="subtitle">Tap a room to open it. Drag the dots on the left to reorder.</p>
          </div>
          <div id="structureBanner"></div>
        </div>
        <div id="editor"></div>
        <div id="zoneColumns"></div>
      </div>
    `;
    this._root = root;
    this._boundPointerMove = (ev) => this._onPointerMove(ev);
    this._boundPointerUp = (ev) => this._onPointerUp(ev);
    root.getElementById("zoneColumns").addEventListener("click", (ev) => {
      if (this._suppressClick) {
        this._suppressClick = false;
        ev.preventDefault();
        ev.stopPropagation();
        return;
      }
      const roomRow = ev.target.closest("[data-room-id]");
      if (roomRow) {
        if (ev.target.closest("[data-drag-handle]")) return;
        if (ev.target.closest(".fz-zone-advanced")) return;
        this._onRoomClick(ev);
        return;
      }
      this._onZoneClick(ev);
    });
    root.getElementById("zoneColumns").addEventListener("pointerdown", (ev) => {
      this._onPointerDown(ev);
    });
    root.getElementById("editor").addEventListener("click", (ev) => this._onEditorClick(ev));
  }

  _orderStorageKey() {
    return `flair_zoning.room_order.${this._entryId || "default"}`;
  }

  _readStoredOrder() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(this._orderStorageKey()) || "[]");
      return Array.isArray(parsed)
        ? parsed.filter((id) => typeof id === "string")
        : [];
    } catch (_err) {
      return [];
    }
  }

  _writeStoredOrder(ids) {
    try {
      window.localStorage.setItem(this._orderStorageKey(), JSON.stringify(ids));
    } catch (_err) {
      // ignore quota / private mode
    }
  }

  _serverHasOrder() {
    const indexes = (this._rooms || []).map((room) => Number(room.sort_index) || 0);
    return indexes.some((value) => value !== 0) || new Set(indexes).size > 1;
  }

  _applyOrder(ids) {
    if (!ids || !ids.length) return;
    const byId = new Map((this._rooms || []).map((room) => [room.room_id, room]));
    const ordered = [];
    for (const id of ids) {
      const room = byId.get(id);
      if (room) {
        ordered.push(room);
        byId.delete(id);
      }
    }
    for (const room of this._rooms || []) {
      if (byId.has(room.room_id)) ordered.push(room);
    }
    ordered.forEach((room, index) => {
      room.sort_index = index;
    });
    this._rooms = ordered;
    this._roomsOrder = ordered.map((room) => room.room_id);
  }

  _hydrateOrder() {
    const stored = this._roomsOrder || this._readStoredOrder();
    if (this._serverHasOrder()) {
      this._roomsOrder = this._allRoomsSorted().map((room) => room.room_id);
      this._writeStoredOrder(this._roomsOrder);
      return;
    }
    if (stored.length) {
      this._applyOrder(stored);
      if (this._hass && !this._orderBackfilled) {
        this._orderBackfilled = true;
        void this._saveOrder();
      }
    }
  }

  _allRoomsSorted() {
    return (this._rooms || []).slice().sort((a, b) => {
      const ai = Number(a.sort_index);
      const bi = Number(b.sort_index);
      if (Number.isFinite(ai) && Number.isFinite(bi) && ai !== bi) return ai - bi;
      return String(a.name || "").localeCompare(String(b.name || ""));
    });
  }

  _onPointerDown(ev) {
    if (ev.button) return;
    const handle = ev.target.closest("[data-drag-handle]");
    if (!handle) return;
    const row = handle.closest(".room-row");
    if (!row) return;
    const list = row.closest(".room-list");
    if (!list) return;
    this._press = {
      row,
      list,
      pointerId: ev.pointerId,
      startY: ev.clientY,
      startX: ev.clientX,
      dragging: false,
    };
    try {
      handle.setPointerCapture(ev.pointerId);
    } catch (_err) {
      // capture is optional
    }
    window.addEventListener("pointermove", this._boundPointerMove, true);
    window.addEventListener("pointerup", this._boundPointerUp, true);
    window.addEventListener("pointercancel", this._boundPointerUp, true);
  }

  _onPointerMove(ev) {
    const press = this._press;
    if (!press || ev.pointerId !== press.pointerId) return;
    const dy = ev.clientY - press.startY;
    const dx = ev.clientX - press.startX;
    if (!press.dragging) {
      if (Math.abs(dy) < 8 && Math.abs(dx) < 8) return;
      press.dragging = true;
      this._dragging = true;
      press.row.classList.add("dragging");
      press.row.style.cursor = "grabbing";
    }
    ev.preventDefault();
    const rows = [...press.list.querySelectorAll(".room-row")];
    let placed = false;
    for (const other of rows) {
      if (other === press.row) continue;
      const rect = other.getBoundingClientRect();
      if (ev.clientY < rect.top + rect.height / 2) {
        press.list.insertBefore(press.row, other);
        placed = true;
        break;
      }
    }
    if (!placed) press.list.appendChild(press.row);
  }

  async _onPointerUp(ev) {
    const press = this._press;
    if (!press || ev.pointerId !== press.pointerId) return;
    window.removeEventListener("pointermove", this._boundPointerMove, true);
    window.removeEventListener("pointerup", this._boundPointerUp, true);
    window.removeEventListener("pointercancel", this._boundPointerUp, true);
    press.row.classList.remove("dragging");
    press.row.style.cursor = "";
    this._press = null;
    this._dragging = false;
    if (!press.dragging) return;
    this._suppressClick = true;
    const zoneId = press.list.closest("[data-zone-id]")?.getAttribute("data-zone-id");
    const zoneIds = [...press.list.querySelectorAll("[data-room-id]")].map((el) =>
      el.getAttribute("data-room-id")
    );
    this._mergeZoneOrder(zoneId, zoneIds);
    this._writeStoredOrder(this._rooms.map((room) => room.room_id));
    this._update();
    await this._saveOrder();
  }

  _mergeZoneOrder(zoneId, zoneIds) {
    const knownZoneIds = new Set((this._zones || []).map((zone) => zone.zone_id));
    const inList = (room) => {
      if (zoneId === "orphan") {
        return !room.zone_id || !knownZoneIds.has(room.zone_id);
      }
      return room.zone_id === zoneId;
    };
    const queue = zoneIds.slice();
    const merged = [];
    for (const room of this._allRoomsSorted()) {
      if (inList(room)) {
        const next = queue.shift();
        if (next) merged.push(next);
      } else if (room.room_id) {
        merged.push(room.room_id);
      }
    }
    this._applyOrder(merged.concat(queue).filter(Boolean));
  }

  async _saveOrder() {
    const ids = this._allRoomsSorted().map((room) => room.room_id);
    this._roomsOrder = ids;
    this.dispatchEvent(
      new CustomEvent("flair-rooms-reordered", {
        detail: { rooms: this._rooms, room_ids: ids },
        bubbles: true,
        composed: true,
      })
    );
    if (!this._hass) return;
    try {
      await this._hass.callWS({
        type: "flair_zoning/rooms/reorder",
        entry_id: this._entryId,
        room_ids: ids,
      });
    } catch (_err) {
      // localStorage already has the order for the next refresh
    }
  }

  _onRoomClick(ev) {
    if (ev.target.closest("[data-return-auto]")) return;
    const row = ev.target.closest("[data-room-id]");
    if (!row || !this._hass) return;
    ev.stopPropagation();
    const room = this._rooms.find((r) => r.room_id === row.getAttribute("data-room-id"));
    if (!room) return;
    this.dispatchEvent(
      new CustomEvent("flair-room-selected", {
        detail: { room },
        bubbles: true,
        composed: true,
      })
    );
  }

  _onZoneClick(ev) {
    const stat = ev.target.closest("[data-stat-action]");
    if (!stat || !this._hass) return;
    const action = stat.getAttribute("data-stat-action");
    const zoneId = stat.getAttribute("data-zone-id");
    const zone = this._zones.find((z) => z.zone_id === zoneId);
    if (!zone) return;

    const ui = this._ui();
    if (!ui) return;
    const editor = this._root.getElementById("editor");
    if (editor) editor.innerHTML = "";

    const ids = ui.zoneEntityIds(zone);
    if (action === "mode" && ids.hvacMode) {
      if (ui.openMoreInfo(this, ids.hvacMode)) return;
    }
    if (action === "action") {
      if (ids.linkedClimate && ui.openMoreInfo(this, ids.linkedClimate)) return;
      if (editor) {
        editor.innerHTML = `
          <div class="editor">
            <h4>${zone.name}</h4>
            <p style="margin:0;opacity:0.8;font-size:0.9rem;">
              No thermostat linked to this zone.
            </p>
            <div class="editor-actions" style="margin-top:12px">
              <button type="button" data-editor-cancel>Close</button>
            </div>
          </div>`;
      }
      return;
    }
    this._openEditor(action, zone);
  }

  _openEditor(action, zone) {
    const ui = this._ui();
    if (!ui) return;
    const editor = this._root.getElementById("editor");
    if (!editor) return;
    const ids = ui.zoneEntityIds(zone);

    if (action === "mode" && ids.hvacMode) {
      const st = ui.state(this._hass, ids.hvacMode);
      const options = (st?.attributes?.options || [])
        .map(
          (opt) =>
            `<option value="${String(opt).replace(/"/g, "&quot;")}" ${
              st.state === opt ? "selected" : ""
            }>${opt}</option>`
        )
        .join("");
      editor.innerHTML = `
        <div class="editor" data-editor="mode" data-entity="${ids.hvacMode}">
          <h4>${zone.name} — HVAC mode</h4>
          <select id="editorValue">${options}</select>
          <div class="editor-actions">
            <button type="button" data-editor-cancel>Cancel</button>
            <button type="button" class="primary" data-editor-save>Save</button>
          </div>
        </div>`;
      editor.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    if (action === "fan") {
      const options = ui.zoneFanModeOptions(this._hass, zone);
      if (!options.length) {
        editor.innerHTML = `
          <div class="editor">
            <h4>${zone.name}</h4>
            <p style="margin:0;opacity:0.8;font-size:0.9rem;">
              Cannot edit fan mode — this thermostat does not expose fan controls.
            </p>
            <div class="editor-actions" style="margin-top:12px">
              <button type="button" data-editor-cancel>Close</button>
            </div>
          </div>`;
        editor.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      const durations = [
        [15, "15 min"],
        [30, "30 min"],
        [45, "45 min"],
        [60, "1 hour"],
        [120, "2 hours"],
        [240, "4 hours"],
        [480, "8 hours"],
        [720, "12 hours"],
      ];
      const durationHtml = durations
        .map(
          ([minutes, label]) =>
            `<button type="button" class="duration-btn" data-fan-minutes="${minutes}" data-zone-id="${zone.zone_id}">${label}</button>`
        )
        .join("");
      editor.innerHTML = `
        <div class="editor" data-editor="fan_hold" data-zone-id="${zone.zone_id}">
          <h4>${zone.name} — fan hold</h4>
          <p style="margin:0;opacity:0.78;font-size:0.85rem;">
            Turn the thermostat fan on for a timed hold:
          </p>
          <div class="duration-grid">${durationHtml}</div>
          <div class="editor-actions" style="margin-top:8px">
            <button type="button" data-editor-cancel>Close</button>
          </div>
          <p data-editor-status style="margin:8px 0 0;font-size:0.82rem;opacity:0.8;"></p>
        </div>`;
      editor.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    if (action === "setpoint") {
      const info = ui.zoneSetPointInfo(this._hass, zone, this._rooms);
      const comfort = ui.zoneComfortEditValues
        ? ui.zoneComfortEditValues(this._hass, zone, this._rooms)
        : { setPoint: info.editValue, min: "", max: "", step: 0.5, unit: info.unit, hasRooms: info.entities.length };
      if (!comfort.hasRooms) {
        editor.innerHTML = `
          <div class="editor">
            <h4>${zone.name}</h4>
            <p style="margin:0;opacity:0.8;font-size:0.9rem;">
              Cannot edit zone set point — no rooms with a temperature sensor in this zone.
            </p>
            <div class="editor-actions" style="margin-top:12px">
              <button type="button" data-editor-cancel>Close</button>
            </div>
          </div>`;
        editor.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      const step = comfort.step || 0.5;
      const unit = comfort.unit || "°F";
      editor.innerHTML = `
        <div class="editor" data-editor="setpoint" data-zone-id="${zone.zone_id}">
          <h4>${zone.name} — zone set point</h4>
          <p style="margin:0 0 8px;opacity:0.75;font-size:0.82rem;">
            Applies to all rooms in this zone with a temperature sensor. Does not change the thermostat.
          </p>
          <div class="editor-row">
            <div class="editor-field">
              <label for="editorMin">Min (${unit})</label>
              <input id="editorMin" type="number" step="${step}" value="${comfort.min}" />
            </div>
            <div class="editor-field">
              <label for="editorSetPoint">Set (${unit})</label>
              <input id="editorSetPoint" type="number" step="${step}" value="${comfort.setPoint}" />
            </div>
            <div class="editor-field">
              <label for="editorMax">Max (${unit})</label>
              <input id="editorMax" type="number" step="${step}" value="${comfort.max}" />
            </div>
          </div>
          <div class="editor-actions">
            <button type="button" data-editor-cancel>Cancel</button>
            <button type="button" class="primary" data-editor-save>Save</button>
          </div>
          <p data-editor-status style="margin:8px 0 0;font-size:0.82rem;opacity:0.8;"></p>
        </div>`;
      editor.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    editor.innerHTML = `
      <div class="editor">
        <h4>${zone.name}</h4>
        <p style="margin:0;opacity:0.8;font-size:0.9rem;">
          Cannot edit HVAC mode — no entity linked for this zone.
        </p>
        <div class="editor-actions" style="margin-top:12px">
          <button type="button" data-editor-cancel>Close</button>
        </div>
      </div>`;
    editor.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async _onEditorClick(ev) {
    const ui = this._ui();
    if (ev.target.matches("[data-fan-minutes]")) {
      const zoneId = ev.target.getAttribute("data-zone-id");
      const zone = this._zones.find((z) => z.zone_id === zoneId);
      const minutes = Number(ev.target.getAttribute("data-fan-minutes"));
      const wrap = ev.target.closest(".editor");
      const status = wrap?.querySelector("[data-editor-status]");
      if (!zone || !Number.isFinite(minutes) || minutes <= 0) return;
      try {
        if (status) status.textContent = "Applying fan hold…";
        await ui.setZoneFanHold(this._hass, zone, minutes, this._entryId);
        this._root.getElementById("editor").innerHTML = "";
        this._update();
      } catch (err) {
        const message = (ui && typeof ui.errorMessage === "function")
          ? ui.errorMessage(err, "Fan hold failed")
          : (err?.message || String(err));
        if (status) status.textContent = message;
      }
      return;
    }
    if (ev.target.matches("[data-editor-cancel]")) {
      this._root.getElementById("editor").innerHTML = "";
      return;
    }
    if (!ev.target.matches("[data-editor-save]")) return;
    const wrap = ev.target.closest(".editor");
    if (!wrap) return;
    const kind = wrap.getAttribute("data-editor");
    if (kind === "mode") {
      const value = wrap.querySelector("#editorValue").value;
      await ui.setSelectOption(this._hass, wrap.getAttribute("data-entity"), value);
    } else if (kind === "setpoint") {
      const zoneId = wrap.getAttribute("data-zone-id");
      const zone = this._zones.find((z) => z.zone_id === zoneId);
      if (zone) {
        const values = {
          setPoint: wrap.querySelector("#editorSetPoint")?.value,
          min: wrap.querySelector("#editorMin")?.value,
          max: wrap.querySelector("#editorMax")?.value,
          entryId: this._entryId,
        };
        try {
          wrap.querySelector("[data-editor-save]")?.setAttribute("disabled", "disabled");
          const status = wrap.querySelector("[data-editor-status]");
          if (status) status.textContent = "Saving…";
          if (typeof ui.applyZoneComfort === "function") {
            const apply = ui.applyZoneComfort(this._hass, zone, this._rooms, values);
            await (ui.withTimeout
              ? ui.withTimeout(apply, 20000, "zone set point save")
              : apply);
          } else {
            await ui.applyZoneSetPoint(this._hass, zone, this._rooms, values.setPoint);
          }
        } catch (err) {
          wrap.querySelector("[data-editor-save]")?.removeAttribute("disabled");
          const status = wrap.querySelector("[data-editor-status]");
          const message = err?.message || String(err);
          if (status) status.textContent = message;
          else window.alert(message);
          return;
        }
      }
    }

    this._root.getElementById("editor").innerHTML = "";
    this._update();
  }

  _renderStructureBanner() {
    const ui = this._ui();
    const manualOk = ui.state(this._hass, "binary_sensor.flair_zoning_structure_manual_ok");
    const ready = manualOk?.state === "on";
    return `
      <div class="structure-banner ${ready ? "ok" : "warn"}">
        <div class="structure-dot"></div>
        <div>
          <div class="structure-label">Flair structure</div>
          <div class="structure-value">${ready ? "Manual mode" : "Not in Manual"}</div>
          <div class="structure-sub">${
            ready ? "Ready" : "Set Flair to Manual so zoning can control vents"
          }</div>
        </div>
      </div>`;
  }

  _renderZoneColumn(zone, zoneRooms) {
    const ui = this._ui();
    const ids = ui.zoneEntityIds(zone);
    const info = ui.zoneSetPointInfo(this._hass, zone, this._rooms);
    const mode = ui.zoneHvacMode(this._hass, zone) || zone.hvac_mode || "—";
    const action = ui.zoneHvacAction(this._hass, zone);
    const fan = ui.zoneFanMode(this._hass, zone);
    const countLabel = zoneRooms.length === 1 ? "1 room" : `${zoneRooms.length} rooms`;

    return `
      <div class="zone-column" data-zone-id="${zone.zone_id}">
        <div class="zone-name">${zone.name}</div>
        <div class="status-grid">
          <button class="stat" data-stat-action="mode" data-zone-id="${zone.zone_id}" type="button">
            <span class="stat-label">Mode</span>
            <span class="stat-value">${this._modeLabel(mode)}</span>
            <span class="stat-sub">Change mode</span>
          </button>
          <button class="stat" data-stat-action="setpoint" data-zone-id="${zone.zone_id}" type="button">
            <span class="stat-label">Set point</span>
            <span class="stat-value">${info.display || "—"}</span>
            <span class="stat-sub">Rooms in this zone</span>
          </button>
          <button class="stat" data-stat-action="fan" data-zone-id="${zone.zone_id}" type="button">
            <span class="stat-label">Fan</span>
            <span class="stat-value">${this._fanLabel(fan)}</span>
            <span class="stat-sub">Thermostat fan</span>
          </button>
          <button class="stat" data-stat-action="action" data-zone-id="${zone.zone_id}" type="button">
            <span class="stat-label">Action</span>
            <span class="stat-value">${this._actionLabel(action)}</span>
            <span class="stat-sub">Open thermostat</span>
          </button>
        </div>
        <div class="zone-advanced-host" data-zone-advanced="${zone.zone_id}"></div>
        <div class="room-zone-count">${countLabel}</div>
        <div class="room-list">
          ${
            zoneRooms.length
              ? zoneRooms.map((r, i) => this._renderRoomRow(r, i, zoneRooms.length, zone)).join("")
              : `<div class="empty-msg">No rooms in this zone.</div>`
          }
        </div>
      </div>`;
  }

  _renderOrphanColumn(rooms) {
    const countLabel = rooms.length === 1 ? "1 room" : `${rooms.length} rooms`;
    return `
      <div class="zone-column" data-zone-id="orphan">
        <div class="zone-name">Other rooms</div>
        <div class="room-zone-count">${countLabel}</div>
        <div class="room-list">
          ${rooms.map((r, i) => this._renderRoomRow(r, i, rooms.length, null)).join("")}
        </div>
      </div>`;
  }

  _thermoTone(action) {
    const key = String(action || "").toLowerCase();
    if (key.includes("cool")) return "cool";
    if (key.includes("heat") || key === "preheating" || key === "defrosting") return "heat";
    return "idle";
  }

  _roomThermostat(setPoint, min, max, action) {
    const lo = Number(min);
    const hi = Number(max);
    const value = Number(setPoint);
    const span = hi - lo;
    const pct =
      Number.isFinite(value) && Number.isFinite(span) && span > 0
        ? Math.min(1, Math.max(0, (value - lo) / span))
        : 0.5;
    const track = 75;
    const fill = Math.max(1.5, Math.round(pct * track * 10) / 10);
    const start = 135;
    const angle = (start + 270 * pct) * (Math.PI / 180);
    const cx = 24;
    const cy = 24;
    const r = 17;
    const kx = cx + Math.cos(angle) * r;
    const ky = cy + Math.sin(angle) * r;
    const ticks = [];
    for (let i = 0; i <= 8; i += 1) {
      const tickPct = i / 8;
      const tickAngle = (start + 270 * tickPct) * (Math.PI / 180);
      const inner = i % 2 === 0 ? 19.2 : 19.8;
      const outer = 21.4;
      const x1 = cx + Math.cos(tickAngle) * inner;
      const y1 = cy + Math.sin(tickAngle) * inner;
      const x2 = cx + Math.cos(tickAngle) * outer;
      const y2 = cy + Math.sin(tickAngle) * outer;
      ticks.push(
        `<line class="thermo-tick" x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}" />`
      );
    }
    const tone = this._thermoTone(action);
    const label = Number.isFinite(value) ? String(Math.round(value)) : "—";
    return `
      <div class="thermo ${tone}" title="Set point ${label}">
        <svg viewBox="0 0 48 48" aria-hidden="true">
          <circle class="thermo-face" cx="24" cy="24" r="13.5" />
          <circle class="thermo-track" cx="24" cy="24" r="${r}" stroke-width="3.4"
            pathLength="100" stroke-dasharray="${track} ${100 - track}"
            transform="rotate(135 24 24)" />
          <circle class="thermo-arc" cx="24" cy="24" r="${r}" stroke-width="3.4"
            pathLength="100" stroke-dasharray="${fill} ${100 - fill}"
            transform="rotate(135 24 24)" />
          ${ticks.join("")}
          <circle class="thermo-knob" cx="${kx.toFixed(2)}" cy="${ky.toFixed(2)}" r="3.1" />
        </svg>
        <span class="thermo-num">${label}</span>
      </div>`;
  }

  _bindReturnAutoButtons() {
    const ui = this._ui();
    if (!ui || !this._root) return;
    for (const btn of this._root.querySelectorAll("[data-return-auto]")) {
      if (btn._fzBound) continue;
      btn._fzBound = true;
      btn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const roomId = btn.getAttribute("data-return-auto");
        const room = this._rooms.find((r) => r.room_id === roomId);
        if (room && this._hass) void ui.returnRoomToAuto(this._hass, room, this._entryId);
      });
    }
  }

  _roomOverrideBadge(room) {
    const ui = this._ui();
    if (!ui || !this._hass || !ui.roomUserOverrideActive(this._hass, room)) return "";
    const summary = ui.roomUserOverrideSummary(this._hass, room);
    return `<span class="room-override-badge" title="${summary}">Override</span>`;
  }

  _roomAutoButton(room) {
    const ui = this._ui();
    if (!ui || !this._hass || !ui.roomUserOverrideActive(this._hass, room)) return "";
    return `<button type="button" class="room-auto-btn" data-return-auto="${room.room_id}" title="Clear overrides and follow schedule">Auto</button>`;
  }

  _roomActiveBadge(room) {
    const ui = this._ui();
    const ids = ui.roomEntityIds(room);
    const activeState = ui.state(this._hass, ids.active);
    const isActive = String(activeState?.state || "").toLowerCase() === "on";
    if (!isActive) return "";
    return `<span class="room-active-badge" title="Room is active">Active</span>`;
  }

  _renderRoomRow(room, index, total, zone) {
    const ui = this._ui();
    const activeBadge = this._roomActiveBadge(room);
    const overrideBadge = this._roomOverrideBadge(room);
    const autoButton = this._roomAutoButton(room);
    const hasTemp =
      typeof ui.roomHasTemperature === "function"
        ? ui.roomHasTemperature(this._hass, room)
        : true;
    if (!hasTemp) {
      return `
      <div class="room-row" data-room-id="${room.room_id}">
        <div class="drag-handle" data-drag-handle title="Drag to reorder">⋮⋮</div>
        <div>
          <div class="room-name-row">
            <div class="room-name">${room.name}</div>
            <div class="room-actions">${activeBadge}${overrideBadge}${autoButton}</div>
          </div>
          <p class="room-meta">No Temp Sensor</p>
        </div>
        <div></div>
      </div>`;
    }
    const unit = ui.tempUnit(this._hass, room);
    const temp = ui.roomTemperature(this._hass, room);
    const humidity = ui.roomHumidity(this._hass, room);
    const setNum = ui.roomSetPoint(this._hass, room);
    const bounds = ui.roomMinMax(this._hass, room);
    const action = zone ? ui.zoneHvacAction(this._hass, zone) : null;
    const tempText = ui.formatTemp(temp, unit);
    let meta = tempText ? `Currently ${tempText}` : "No temperature data";
    if (humidity != null) meta += ` / ${Math.round(humidity)}%H`;
    const hasSet = setNum != null && !Number.isNaN(setNum);
    const dial = hasSet
      ? this._roomThermostat(setNum, bounds.min, bounds.max, action)
      : `<div class="thermo idle"><span class="thermo-num">—</span></div>`;

    return `
      <div class="room-row" data-room-id="${room.room_id}">
        <div class="drag-handle" data-drag-handle title="Drag to reorder">⋮⋮</div>
        <div>
          <div class="room-name-row">
            <div class="room-name">${room.name}</div>
            <div class="room-actions">${activeBadge}${overrideBadge}${autoButton}</div>
          </div>
          <p class="room-meta">${meta}</p>
        </div>
        ${dial}
      </div>`;
  }

  _fanLabel(fan) {
    const map = {
      auto: "Auto",
      on: "On",
      off: "Off",
      circulate: "Circulate",
    };
    const key = String(fan || "").toLowerCase();
    if (!key || key === "unknown" || key === "unavailable") return "—";
    return map[key] || fan;
  }

  _modeLabel(mode) {
    const map = { cool: "Cool", heat: "Heat", heat_cool: "Auto", off: "Off", fan: "Fan", eco: "Eco" };
    const key = String(mode || "").toLowerCase();
    if (!key || key === "unknown" || key === "unavailable") return "—";
    return map[key] || mode || "—";
  }

  _actionLabel(action) {
    const map = {
      cooling: "Cooling",
      heating: "Heating",
      preheating: "Heating",
      defrosting: "Heating",
      idle: "Idle",
      off: "Off",
      fan: "Fan",
      fan_only: "Fan",
      dry: "Idle",
      drying: "Idle",
    };
    const key = String(action || "").toLowerCase();
    if (!key || key === "unknown" || key === "unavailable") return "Idle";
    return map[key] || action;
  }

  _update() {
    if (!this._root || !this._hass || this._dragging) return;
    if (!this._ui()) {
      if (!this._uiRetry) {
        this._uiRetry = window.setTimeout(() => {
          this._uiRetry = null;
          this._update();
        }, 200);
      }
      return;
    }

    const banner = this._root.getElementById("structureBanner");
    const columns = this._root.getElementById("zoneColumns");
    const knownZoneIds = new Set(this._zones.map((z) => z.zone_id));
    const orphanRooms = this._rooms.filter((r) => !r.zone_id || !knownZoneIds.has(r.zone_id));

    banner.innerHTML = this._renderStructureBanner();

    const parts = this._zones.map((zone) =>
      this._renderZoneColumn(zone, this._roomsForZone(zone.zone_id))
    );
    if (orphanRooms.length) parts.push(this._renderOrphanColumn(orphanRooms));

    const count = Math.max(parts.length, 1);
    columns.style.setProperty("--zone-count", String(count));
    columns.style.setProperty("--zone-gap", "16px");
    columns.innerHTML = parts.length
      ? parts.join("")
      : `<div class="empty-msg">No zones configured yet.</div>`;
    this._bindReturnAutoButtons();
    void this._mountZoneAdvancedSettings();
  }

  _mountZoneAdvancedSettings() {
    const columns = this._root && this._root.getElementById("zoneColumns");
    if (!columns || !this._hass) return;
    const ui = this._ui();
    if (!ui || typeof ui.mountZoneAdvancedPanel !== "function") return;
    if (!this._zoneAdvancedOpen) this._zoneAdvancedOpen = {};
    for (const zone of this._zones) {
      const host = columns.querySelector(
        `[data-zone-advanced="${zone.zone_id}"]`
      );
      if (!host) continue;
      ui.mountZoneAdvancedPanel(host, zone, this._hass, {
        open: this._zoneAdvancedOpen[zone.zone_id] === true,
        onToggle: (open) => {
          this._zoneAdvancedOpen[zone.zone_id] = open;
        },
      });
    }
  }
}

customElements.define("flair-zoning-home-card", FlairZoningHomeCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "custom:flair-zoning-home-card")) {
  window.customCards.push({
    type: "custom:flair-zoning-home-card",
    name: "Flair Zoning Home",
    description: "Flair-style home overview with room list",
    preview: false,
  });
}
