/**
 * Flair Zoning comparison chart (calendar periods + overlay lines).
 */
class FlairZoningChart extends HTMLElement {
  static get REFRESH_MS() {
    return 30000;
  }

  static get LIVE_RELOAD_MS() {
    return 5000;
  }

  setConfig(config) {
    const next = config || {};
    const key = this._configKey(next);
    if (key === this._configKey(this._config) && this._payload) {
      this._config = next;
      return;
    }
    this._config = next;
    void this._reload({ reason: "config" });
  }

  set hass(hass) {
    const hadHass = Boolean(this._hass);
    this._hass = hass;
    if (!hadHass && this._config && !this._payload) {
      void this._reload({ reason: "hass" });
      return;
    }
    if (!hass || !this._config || !this._payload) return;
    const signature = this._liveStateSignature(hass);
    if (signature !== this._lastLiveSignature) {
      this._lastLiveSignature = signature;
      this._scheduleLiveReload();
    }
  }

  _watchEntityIds() {
    const watch = (this._config && this._config.watch_entities) || [];
    if (watch.length) {
      return watch.filter(Boolean);
    }
    return (this._config.entities || [])
      .map((item) => item.entity || item.entity_id)
      .filter(Boolean);
  }

  _liveStateSignature(hass) {
    return this._watchEntityIds()
      .map((entityId) => {
        const state = hass.states[entityId];
        if (!state) return `${entityId}:missing`;
        const action =
          (state.attributes && state.attributes.hvac_action) || state.state;
        return `${entityId}:${action}:${state.last_changed}`;
      })
      .join("|");
  }

  _scheduleLiveReload() {
    if (this._liveReloadTimer) return;
    this._liveReloadTimer = window.setTimeout(() => {
      this._liveReloadTimer = null;
      if (!this.isConnected) return;
      void this._reload({ reason: "live", silent: true });
    }, FlairZoningChart.LIVE_RELOAD_MS);
  }

  connectedCallback() {
    if (!this._root) this._renderShell();
    this._bindResizeObserver();
    this._schedulePeriodicRefresh();
    if (!this._payload) {
      void this._reload({ reason: "connect" });
    }
  }

  disconnectedCallback() {
    this._reloadGeneration += 1;
    if (this._refreshTimer) {
      window.clearTimeout(this._refreshTimer);
      this._refreshTimer = null;
    }
    if (this._liveReloadTimer) {
      window.clearTimeout(this._liveReloadTimer);
      this._liveReloadTimer = null;
    }
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
      this._resizeObserver = null;
    }
  }

  _bindResizeObserver() {
    if (this._resizeObserver || typeof ResizeObserver === "undefined") return;
    this._resizeObserver = new ResizeObserver(() => {
      if (this._payload) this._draw();
    });
    this._resizeObserver.observe(this);
  }

  _layoutSize() {
    const rect = this.getBoundingClientRect();
    const width = Math.max(Math.floor(rect.width) || 0, 200);
    const height = 220;
    return { width, height };
  }

  _prepareCanvas() {
    const { width, height } = this._layoutSize();
    const dpr = window.devicePixelRatio || 1;
    this._canvas.width = Math.round(width * dpr);
    this._canvas.height = Math.round(height * dpr);
    this._canvas.style.width = `${width}px`;
    this._canvas.style.height = `${height}px`;
    const ctx = this._canvas.getContext("2d");
    if (!ctx) return null;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);
    return { ctx, width, height };
  }

  _configKey(config) {
    if (!config) return "";
    const entities = (config.entities || [])
      .map((item) => {
        const entityId = item.entity || item.entity_id || "";
        return `${entityId}:${item.name || ""}:${item.kind || ""}`;
      })
      .join("|");
    return [
      config.range || "day",
      config.compare || "off",
      config.entry_id || "",
      entities,
      (config.watch_entities || []).join("|"),
    ].join(";");
  }

  _schedulePeriodicRefresh() {
    if (this._refreshTimer) return;
    this._refreshTimer = window.setTimeout(() => {
      this._refreshTimer = null;
      if (!this.isConnected) return;
      void this._reload({ reason: "interval", silent: Boolean(this._payload) });
      this._schedulePeriodicRefresh();
    }, FlairZoningChart.REFRESH_MS);
  }

  _renderShell() {
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; width: 100%; }
        .wrap {
          background: var(--card-background-color, var(--secondary-background-color, #1c1c1c));
          border-radius: 10px;
          padding: 8px 8px 12px;
        }
        canvas {
          display: block;
          max-width: 100%;
        }
        .caption {
          font-size: 0.75rem;
          color: var(--secondary-text-color, rgba(255,255,255,0.72));
          margin: 0 0 8px;
          min-height: 1em;
        }
        .legend {
          display: flex;
          flex-direction: column;
          gap: 8px;
          margin-top: 8px;
        }
        .legend-section {
          display: flex;
          flex-wrap: wrap;
          align-items: baseline;
          gap: 6px 14px;
        }
        .legend-heading {
          flex: 0 0 100%;
          font-size: 0.72rem;
          font-weight: 600;
          letter-spacing: 0.02em;
          text-transform: uppercase;
          color: var(--secondary-text-color, rgba(255,255,255,0.72));
        }
        .legend-items {
          display: flex;
          flex-wrap: wrap;
          gap: 8px 14px;
        }
        .legend-item {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          font-size: 0.75rem;
          color: var(--primary-text-color, #fff);
        }
        .swatch {
          width: 18px;
          height: 0;
          border-top: 2px solid currentColor;
        }
        .swatch.compare {
          border-top-style: dashed;
          opacity: 0.75;
        }
        .empty, .error {
          font-size: 0.85rem;
          color: var(--secondary-text-color, rgba(255,255,255,0.72));
          padding: 24px 8px;
          text-align: center;
        }
        .hidden {
          display: none !important;
        }
      </style>
      <div class="wrap">
        <div class="caption" id="caption"></div>
        <canvas id="canvas" height="220"></canvas>
        <div class="legend" id="legend"></div>
        <div class="empty hidden" id="empty">Loading chart…</div>
        <div class="error hidden" id="error"></div>
      </div>
    `;
    this._root = root;
    this._canvas = root.getElementById("canvas");
    this._caption = root.getElementById("caption");
    this._legend = root.getElementById("legend");
    this._empty = root.getElementById("empty");
    this._error = root.getElementById("error");
    this._reloadGeneration = 0;
  }

  _entityPayload() {
    const entities = (this._config && this._config.entities) || [];
    return entities
      .map((item) => {
        const entityId = item.entity || item.entity_id;
        if (!entityId) return null;
        return {
          entity_id: entityId,
          name: item.name || entityId,
          kind: item.kind || (entityId.includes("_runtime_") ? "runtime" : "state"),
        };
      })
      .filter(Boolean);
  }

  async _reload(options = {}) {
    const { silent = false } = options;
    if (!this._root) this._renderShell();
    if (!this._hass || !this._config) return;
    const entities = this._entityPayload();
    if (!entities.length) {
      this._showEmpty("No chart entities configured.");
      return;
    }
    const generation = ++this._reloadGeneration;
    if (!silent || !this._payload) {
      this._showLoading();
    }
    const range = this._config.range || "day";
    const compare = this._config.compare || "off";
    try {
      const msg = {
        type: "flair_zoning/chart/series",
        range,
        compare,
        entities,
      };
      if (this._config.entry_id) msg.entry_id = this._config.entry_id;
      const payload = await this._hass.callWS(msg);
      if (generation !== this._reloadGeneration) return;
      this._payload = payload;
      this._draw();
    } catch (err) {
      if (generation !== this._reloadGeneration) return;
      const ui = window.FlairZoningUi;
      const message =
        (ui && typeof ui.errorMessage === "function"
          ? ui.errorMessage(err, "Chart data could not be loaded.")
          : null) ||
        (err && err.message) ||
        "Chart data could not be loaded.";
      this._showError(message);
    }
  }

  _showLoading() {
    if (this._canvas) this._canvas.style.display = "none";
    if (this._legend) this._legend.innerHTML = "";
    if (this._caption) this._caption.textContent = "";
    if (this._empty) {
      this._empty.classList.remove("hidden");
      this._empty.textContent = "Loading chart…";
    }
    if (this._error) this._error.classList.add("hidden");
  }

  _showEmpty(message) {
    if (this._canvas) this._canvas.style.display = "none";
    if (this._legend) this._legend.innerHTML = "";
    if (this._caption) this._caption.textContent = "";
    if (this._empty) {
      this._empty.classList.remove("hidden");
      this._empty.textContent = message;
    }
    if (this._error) this._error.classList.add("hidden");
  }

  _showError(message) {
    if (this._canvas) this._canvas.style.display = "none";
    if (this._legend) this._legend.innerHTML = "";
    if (this._caption) this._caption.textContent = "";
    if (this._empty) this._empty.classList.add("hidden");
    if (this._error) {
      this._error.classList.remove("hidden");
      this._error.textContent = message;
    }
  }

  _chartKind() {
    const entities = (this._config && this._config.entities) || [];
    if (
      entities.length &&
      entities.every((item) => {
        const kind = item.kind;
        const id = item.entity || item.entity_id || "";
        return kind === "state" || id.includes("_hvac_action");
      })
    ) {
      return "state";
    }
    const series = (this._payload && this._payload.series) || [];
    if (series.length && series.every((row) => row.kind === "state")) {
      return "state";
    }
    return "runtime";
  }

  _formatHours(value) {
    const num = Number(value) || 0;
    if (num >= 10) return `${Math.round(num)} h`;
    if (num >= 1) return `${num.toFixed(1)} h`;
    return `${num.toFixed(2)} h`;
  }

  _seriesTotal(values, limit) {
    const slice = (values || []).slice(0, limit);
    if (!slice.length) return 0;
    return Number(slice[slice.length - 1]) || 0;
  }

  _legendLabel(row, totalHours) {
    if (row.kind === "runtime") {
      return `${row.name} (${this._formatHours(totalHours)})`;
    }
    return row.name;
  }

  _runtimeAxis(maxVal) {
    const safeMax = Math.max(maxVal, 0.01);
    const targetSteps = 4;
    const rough = safeMax / targetSteps;
    const magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
    const step = Math.ceil(rough / magnitude) * magnitude;
    const axisMax = Math.max(step * targetSteps, step);
    const ticks = [];
    for (let value = 0; value <= axisMax + step * 0.001; value += step) {
      ticks.push({ value, label: this._formatHours(value) });
    }
    return { min: 0, max: axisMax, ticks, step: false, padLeft: 44 };
  }

  _stateAxis() {
    return {
      min: 0,
      max: 3,
      ticks: [
        { value: 0, label: "Idle" },
        { value: 1, label: "Heat" },
        { value: 2, label: "Cool" },
        { value: 3, label: "Fan" },
      ],
      step: true,
      padLeft: 52,
    };
  }

  _axisSpec(kind, maxVal) {
    if (kind === "state") {
      return this._stateAxis();
    }
    return this._runtimeAxis(maxVal);
  }

  _palette() {
    return [
      "#03a9f4",
      "#ff9800",
      "#ab47bc",
      "#26a69a",
      "#ec407a",
      "#8d6e63",
      "#29b6f6",
    ];
  }

  _modeColor(mode) {
    const runtimeColors = {
      heating: "#f44336",
      cooling: "#2196f3",
      idle: "#9e9e9e",
      fan: "#ffc107",
      eco: "#4caf50",
    };
    return runtimeColors[String(mode || "").toLowerCase()] || "#ffffff";
  }

  _seriesColor(row, seriesIndex) {
    const runtimeColors = {
      heating: "#f44336",
      cooling: "#2196f3",
      idle: "#9e9e9e",
      fan: "#ffc107",
      eco: "#4caf50",
    };
    if (row.kind === "runtime") {
      const name = String(row.name || "").toLowerCase();
      const entityId = String(row.entity_id || "").toLowerCase();
      for (const [mode, color] of Object.entries(runtimeColors)) {
        if (name.includes(mode) || entityId.includes(`_runtime_${mode}`)) {
          return color;
        }
      }
    }
    return this._palette()[seriesIndex % this._palette().length];
  }

  _draw() {
    const payload = this._payload;
    if (!payload || !this._canvas) return;
    if (this._empty) this._empty.classList.add("hidden");
    if (this._error) this._error.classList.add("hidden");
    this._canvas.style.display = "block";

    const labels = payload.bucket_labels || [];
    const series = payload.series || [];
    const active = Number(payload.primary_active_buckets) || labels.length;
    const compareOn = (this._config.compare || "off") !== "off";
    const captionParts = [payload.primary_label || "Current"];
    if (compareOn && payload.compare_label) {
      captionParts.push(`vs ${payload.compare_label}`);
    }
    if (this._caption) {
      this._caption.textContent = captionParts.join(" · ");
    }

    const layout = this._prepareCanvas();
    if (!layout) return;
    const { ctx, width, height } = layout;

    const kind = this._chartKind();
    let dataMax = 0;
    series.forEach((row) => {
      (row.primary || []).slice(0, active).forEach((value) => {
        dataMax = Math.max(dataMax, Number(value) || 0);
      });
      if (compareOn) {
        (row.compare || []).forEach((value) => {
          dataMax = Math.max(dataMax, Number(value) || 0);
        });
      }
    });
    const axis = this._axisSpec(kind, dataMax);
    const pad = { top: 12, right: 12, bottom: 28, left: axis.padLeft || 44 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const count = Math.max(labels.length, 1);
    const axisSpan = Math.max(axis.max - axis.min, 0.0001);

    const toX = (index) => pad.left + (index / Math.max(count - 1, 1)) * plotW;
    const toY = (value) =>
      pad.top + plotH - ((Number(value) - axis.min) / axisSpan) * plotH;

    ctx.strokeStyle = "rgba(255,255,255,0.12)";
    ctx.lineWidth = 1;
    ctx.fillStyle = "rgba(255,255,255,0.55)";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    axis.ticks.forEach((tick) => {
      const y = toY(tick.value);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(width - pad.right, y);
      ctx.stroke();
      ctx.fillText(tick.label, pad.left - 8, y);
    });
    ctx.textBaseline = "alphabetic";

    ctx.fillStyle = "rgba(255,255,255,0.55)";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "center";
    const labelEvery = count > 12 ? Math.ceil(count / 6) : 1;
    labels.forEach((label, index) => {
      if (index % labelEvery !== 0 && index !== count - 1) return;
      ctx.fillText(label, toX(index), height - 8);
    });

    series.forEach((row, seriesIndex) => {
      const color = this._seriesColor(row, seriesIndex);
      this._drawLine(
        ctx,
        row.primary || [],
        active,
        color,
        false,
        toX,
        toY,
        axis.step
      );
      if (compareOn) {
        this._drawLine(
          ctx,
          row.compare || [],
          count,
          color,
          true,
          toX,
          toY,
          axis.step
        );
      }
    });

    if (kind === "runtime" && payload.mode_transitions) {
      this._drawModeTransitions(
        ctx,
        payload,
        compareOn,
        pad,
        plotW,
        toY,
        axis,
        series
      );
    }

    if (this._legend) {
      this._renderLegend(series, {
        compareOn,
        active,
        count,
        primaryLabel: payload.primary_label,
        compareLabel: payload.compare_label,
        showModeMarkers: kind === "runtime" && Boolean(payload.mode_transitions),
      });
    }
  }

  _momentToX(iso, payload, padLeft, plotW) {
    const count = (payload.bucket_labels || []).length || 1;
    const item = typeof iso === "object" && iso !== null ? iso : null;
    const bucketIndex =
      item && Number.isFinite(item.bucket_index)
        ? Number(item.bucket_index)
        : this._momentToBucketIndex(iso, payload);
    if (bucketIndex == null) return null;
    const clamped = Math.min(count - 1, Math.max(0, bucketIndex));
    return padLeft + (clamped / Math.max(count - 1, 1)) * plotW;
  }

  _momentToBucketIndex(iso, payload) {
    if (!payload || !payload.primary_period || !payload.primary_period.start || !iso) {
      return null;
    }
    const range = payload.range || "day";
    const start = Date.parse(payload.primary_period.start);
    const moment = Date.parse(iso);
    if (!Number.isFinite(start) || !Number.isFinite(moment)) return null;
    const elapsed = moment - start;
    if (range === "day") {
      return elapsed / 3600000 - 1;
    }
    if (range === "week" || range === "month") {
      return elapsed / 86400000 - 1;
    }
    if (range === "quarter") {
      return elapsed / (7 * 86400000) - 1;
    }
    if (range === "year") {
      const s = new Date(start);
      const m = new Date(moment);
      const monthIndex =
        (m.getFullYear() - s.getFullYear()) * 12 + (m.getMonth() - s.getMonth());
      const daysInMonth = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate();
      const dayStart = new Date(m.getFullYear(), m.getMonth(), m.getDate()).getTime();
      const dayFraction = (moment - dayStart) / 86400000 / daysInMonth;
      return monthIndex + dayFraction - 1;
    }
    return null;
  }

  _runtimeSeriesForMode(series, mode) {
    const needle = String(mode || "").toLowerCase();
    return (series || []).find((row) => {
      if (row.kind !== "runtime") return false;
      const name = String(row.name || "").toLowerCase();
      const entityId = String(row.entity_id || "").toLowerCase();
      return name.includes(needle) || entityId.includes(`_runtime_${needle}`);
    });
  }

  _transitionPlotY(item, series, payload, toY) {
    const bucketIndex = Number(item.bucket_index);
    const backendValue = Number(item.value) || 0;
    if (payload.range === "day" || !Number.isFinite(bucketIndex)) {
      return toY(backendValue);
    }
    const row = this._runtimeSeriesForMode(series, item.mode);
    if (!row || !row.primary || !row.primary.length) {
      return toY(backendValue);
    }
    const lo = Math.max(0, Math.min(Math.floor(bucketIndex), row.primary.length - 1));
    const hi = Math.max(0, Math.min(Math.ceil(bucketIndex), row.primary.length - 1));
    if (lo === hi) {
      return toY(Number(row.primary[lo]) || 0);
    }
    const frac = bucketIndex - lo;
    const vLo = Number(row.primary[lo]) || 0;
    const vHi = Number(row.primary[hi]) || vLo;
    return toY(vLo + frac * (vHi - vLo));
  }

  _drawModeTransitions(ctx, payload, compareOn, pad, plotW, toY, axis, series) {
    const primary = (payload.mode_transitions && payload.mode_transitions.primary) || [];
    const compare =
      compareOn && payload.mode_transitions ? payload.mode_transitions.compare || [] : [];

    const drawSet = (items, period, { radius, compare }) => {
      items.forEach((item) => {
        const x = this._momentToX(item, payload, pad.left, plotW);
        if (x == null) return;
        const y = this._transitionPlotY(item, series, payload, toY);
        const color = this._modeColor(item.mode);
        ctx.save();
        ctx.fillStyle = color;
        ctx.strokeStyle = compare ? "rgba(255,255,255,0.55)" : "rgba(0,0,0,0.45)";
        ctx.lineWidth = compare ? 1 : 1.25;
        if (compare) ctx.setLineDash([3, 3]);
        ctx.globalAlpha = compare ? 0.8 : 1;
        ctx.beginPath();
        ctx.arc(x, y, radius, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      });
    };

    drawSet(primary, payload.primary_period, { radius: 4, compare: false });
    if (compare.length && payload.compare_period) {
      drawSet(compare, payload.compare_period, { radius: 3.5, compare: true });
    }
  }

  _legendSection(heading, items) {
    const section = document.createElement("div");
    section.className = "legend-section";
    const title = document.createElement("div");
    title.className = "legend-heading";
    title.textContent = heading;
    section.appendChild(title);
    const wrap = document.createElement("div");
    wrap.className = "legend-items";
    items.forEach((item) => wrap.appendChild(item));
    section.appendChild(wrap);
    return section;
  }

  _renderLegend(
    series,
    { compareOn, active, count, primaryLabel, compareLabel, showModeMarkers }
  ) {
    if (!this._legend) return;
    this._legend.innerHTML = "";

    const primaryItems = [];
    const compareItems = [];
    series.forEach((row, seriesIndex) => {
      const color = this._seriesColor(row, seriesIndex);
      const primaryTotal = this._seriesTotal(row.primary, active);
      primaryItems.push(
        this._legendItem(this._legendLabel(row, primaryTotal), color, false)
      );
      if (compareOn) {
        const compareTotal = this._seriesTotal(row.compare, count);
        compareItems.push(
          this._legendItem(this._legendLabel(row, compareTotal), color, true)
        );
      }
    });

    if (compareOn && compareItems.length) {
      this._legend.appendChild(
        this._legendSection(primaryLabel || "Current", primaryItems)
      );
      this._legend.appendChild(
        this._legendSection(compareLabel || "Compare", compareItems)
      );
    } else {
      const wrap = document.createElement("div");
      wrap.className = "legend-items";
      primaryItems.forEach((item) => wrap.appendChild(item));
      this._legend.appendChild(wrap);
    }

    if (showModeMarkers) {
      const hint = document.createElement("div");
      hint.className = "legend-heading";
      hint.textContent = "Dots mark when HVAC mode changed";
      this._legend.appendChild(hint);
    }
  }

  _legendItem(label, color, compare) {
    const item = document.createElement("div");
    item.className = "legend-item";
    const swatch = document.createElement("span");
    swatch.className = compare ? "swatch compare" : "swatch";
    swatch.style.color = color;
    const text = document.createElement("span");
    text.textContent = label;
    item.appendChild(swatch);
    item.appendChild(text);
    return item;
  }

  _drawLine(ctx, values, limit, color, dashed, toX, toY, step) {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = dashed ? 1.5 : 2;
    if (dashed) ctx.setLineDash([5, 4]);
    ctx.globalAlpha = dashed ? 0.75 : 1;
    ctx.beginPath();
    let started = false;
    let prevValue = 0;
    for (let index = 0; index < Math.min(values.length, limit); index += 1) {
      const value = Number(values[index]) || 0;
      const x = toX(index);
      const y = toY(value);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else if (step) {
        ctx.lineTo(x, toY(prevValue));
        ctx.lineTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
      prevValue = value;
    }
    if (started) ctx.stroke();
    ctx.restore();
  }
}

customElements.define("flair-zoning-chart", FlairZoningChart);
