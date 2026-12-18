/**
 * Bluelab Edenic card for Home Assistant.
 * Bundled with the bluelab_edenic integration and loaded automatically.
 */
const DOMAIN = "bluelab_edenic";
const CARD_VERSION = "2.0.0";
const METRICS = [
  { key: "ph", label: "pH", icon: "mdi:ph" },
  { key: "electrical_conductivity", label: "EC", icon: "mdi:flash-triangle-outline" },
  { key: "temperature", label: "Temp", icon: "mdi:thermometer-water" },
];
const HISTORY_REFRESH_MS = 5 * 60 * 1000;
const SPARK_POINTS = 72;

const STATUS_COLOR = {
  ok: "var(--success-color, #43a047)",
  low: "var(--warning-color, #ffa600)",
  high: "var(--error-color, #db4437)",
  unknown: "var(--disabled-text-color, #9e9e9e)",
};

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function relativeTime(iso) {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return "";
  const secs = Math.max(0, Math.round((Date.now() - then) / 1000));
  if (secs < 60) return "just now";
  const mins = Math.round(secs / 60);
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} d ago`;
}

class BluelabEdenicCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._history = {};
    this._historyFetched = 0;
    this._renderKey = "";
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "device_id", required: true, selector: { device: { integration: DOMAIN } } },
        { name: "name", selector: { text: {} } },
        {
          type: "grid",
          name: "",
          schema: [
            { name: "hours", default: 24, selector: { number: { min: 1, max: 168, mode: "box", unit_of_measurement: "h" } } },
            { name: "show_alarms", default: true, selector: { boolean: {} } },
          ],
        },
      ],
      computeLabel: (schema) =>
        ({
          device_id: "Bluelab device",
          name: "Name (optional)",
          hours: "Trend window",
          show_alarms: "Show active alarms",
        })[schema.name],
    };
  }

  static getStubConfig(hass) {
    const entry = Object.values(hass.entities || {}).find((e) => e.platform === DOMAIN && e.device_id);
    return { device_id: entry ? entry.device_id : "", hours: 24, show_alarms: true };
  }

  setConfig(config) {
    if (!config || !config.device_id) {
      throw new Error("Pick a Bluelab device (device_id)");
    }
    this._config = { hours: 24, show_alarms: true, ...config };
    this._historyFetched = 0;
    this._renderKey = "";
  }

  set hass(hass) {
    this._hass = hass;
    this._entities = this._resolveEntities();
    const key = this._stateKey();
    if (key !== this._renderKey) {
      this._renderKey = key;
      this._render();
    }
    if (Date.now() - this._historyFetched > HISTORY_REFRESH_MS) {
      this._historyFetched = Date.now();
      this._loadHistory();
    }
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _resolveEntities() {
    const byKey = {};
    for (const entry of Object.values(this._hass.entities || {})) {
      if (entry.device_id === this._config.device_id && entry.platform === DOMAIN && entry.translation_key) {
        byKey[entry.translation_key] = entry.entity_id;
      }
    }
    return byKey;
  }

  _state(key) {
    const id = this._entities[key];
    return id ? this._hass.states[id] : undefined;
  }

  _stateKey() {
    return Object.values(this._entities)
      .map((id) => {
        const s = this._hass.states[id];
        return s ? `${id}=${s.state}` : id;
      })
      .join("|") + `|${this._hass.themes?.darkMode}`;
  }

  async _loadHistory() {
    const ids = METRICS.map((m) => this._entities[m.key]).filter(Boolean);
    if (!ids.length) return;
    const end = new Date();
    const start = new Date(end.getTime() - this._config.hours * 3600 * 1000);
    try {
      const result = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        entity_ids: ids,
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });
      const history = {};
      for (const [id, rows] of Object.entries(result || {})) {
        history[id] = rows
          .map((row) => ({ t: (row.lu ?? row.lc ?? 0) * 1000, v: parseFloat(row.s) }))
          .filter((p) => Number.isFinite(p.v));
      }
      this._history = history;
      this._render();
    } catch (err) {
      // History is a nice-to-have; the card still works without it.
      console.debug("bluelab-edenic-card: history unavailable", err);
    }
  }

  _spark(entityId, color) {
    let points = this._history[entityId] || [];
    if (points.length < 2) return "";
    if (points.length > SPARK_POINTS) {
      const step = points.length / SPARK_POINTS;
      points = Array.from({ length: SPARK_POINTS }, (_, i) => points[Math.floor(i * step)]);
    }
    const values = points.map((p) => p.v);
    let min = Math.min(...values);
    let max = Math.max(...values);
    if (max - min < 1e-6) {
      min -= 0.5;
      max += 0.5;
    }
    const t0 = points[0].t;
    const span = Math.max(1, points[points.length - 1].t - t0);
    const coords = points.map((p) => {
      const x = ((p.t - t0) / span) * 100;
      const y = 28 - ((p.v - min) / (max - min)) * 24;
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    });
    const line = `M${coords.join(" L")}`;
    const area = `${line} L100,32 L0,32 Z`;
    const gid = `g${Math.random().toString(36).slice(2, 8)}`;
    return `
      <svg class="spark" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="${color}" stop-opacity="0"/>
        </linearGradient></defs>
        <path d="${area}" fill="url(#${gid})"/>
        <path d="${line}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
      </svg>`;
  }

  _rangeBar(value, low, high, color) {
    if (!Number.isFinite(value) || !Number.isFinite(low) || !Number.isFinite(high) || high <= low) return "";
    const pad = (high - low) * 0.6;
    const min = low - pad;
    const max = high + pad;
    const pct = (v) => Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100));
    return `
      <div class="range" title="Target ${low} – ${high}">
        <div class="track"></div>
        <div class="band" style="left:${pct(low)}%;width:${pct(high) - pct(low)}%"></div>
        <div class="marker" style="left:${pct(value)}%;background:${color}"></div>
      </div>
      <div class="range-labels"><span>${esc(low)}</span><span>${esc(high)}</span></div>`;
  }

  _tile(metric) {
    const stateObj = this._state(metric.key);
    if (!stateObj) return "";
    const statusObj = this._state(`${metric.key}_status`);
    const probeObj = this._state(`${metric.key}_probe`);
    const status = statusObj && STATUS_COLOR[statusObj.state] ? statusObj.state : "unknown";
    const color = STATUS_COLOR[status];
    const value = parseFloat(stateObj.state);
    const low = parseFloat(this._state(`${metric.key}_target_low`)?.state);
    const high = parseFloat(this._state(`${metric.key}_target_high`)?.state);
    const formatted = this._hass.formatEntityState ? this._hass.formatEntityState(stateObj) : stateObj.state;
    const statusText = statusObj ? this._hass.formatEntityState?.(statusObj) ?? statusObj.state : "";
    const probe = probeObj && probeObj.state !== "ok" && probeObj.state !== "unavailable"
      ? `<span class="tag">${esc(this._hass.formatEntityState?.(probeObj) ?? probeObj.state)}</span>`
      : "";
    return `
      <button class="tile ${status}" data-entity="${esc(stateObj.entity_id)}" style="--accent:${color}">
        <div class="tile-head">
          <ha-icon icon="${metric.icon}"></ha-icon>
          <span class="label">${metric.label}</span>
          <span class="status" style="color:${color}">${esc(statusText)}</span>
        </div>
        <div class="value">${esc(formatted)}</div>
        ${probe}
        ${this._rangeBar(value, low, high, color)}
        ${this._spark(stateObj.entity_id, color)}
      </button>`;
  }

  _alarms() {
    if (!this._config.show_alarms) return "";
    const deviceName = this._deviceName();
    const active = Object.entries(this._entities)
      .filter(([key]) => key.startsWith("alarm_"))
      .map(([, id]) => this._hass.states[id])
      .filter((s) => s && s.state === "on");
    if (!active.length) return "";
    const chips = active
      .map((s) => {
        let name = s.attributes.friendly_name || s.entity_id;
        if (deviceName && name.startsWith(deviceName)) name = name.slice(deviceName.length).trim();
        return `<span class="chip" data-entity="${esc(s.entity_id)}"><ha-icon icon="mdi:alert"></ha-icon>${esc(name)}</span>`;
      })
      .join("");
    return `<div class="alarms">${chips}</div>`;
  }

  _deviceName() {
    const device = this._hass.devices?.[this._config.device_id];
    return this._config.name || device?.name_by_user || device?.name || "Bluelab";
  }

  _header() {
    const attention = this._state("needs_attention");
    const online = this._state("online");
    const last = this._state("last_reading");
    let pill = `<span class="pill ok"><ha-icon icon="mdi:check-circle"></ha-icon>All good</span>`;
    if (online && online.state === "off") {
      pill = `<span class="pill off"><ha-icon icon="mdi:wifi-off"></ha-icon>Offline</span>`;
    } else if (attention && attention.state === "on") {
      const count = (attention.attributes.reasons || []).length;
      pill = `<span class="pill bad"><ha-icon icon="mdi:alert-circle"></ha-icon>Needs attention${count > 1 ? ` (${count})` : ""}</span>`;
    }
    const updated = last && last.state && last.state !== "unavailable" ? relativeTime(last.state) : "";
    return `
      <div class="header">
        <div class="title">
          <div class="name">${esc(this._deviceName())}</div>
          ${updated ? `<div class="sub" data-entity="${esc(last.entity_id)}">Updated ${esc(updated)}</div>` : ""}
        </div>
        <div class="header-pill" data-entity="${esc(attention?.entity_id || "")}">${pill}</div>
      </div>`;
  }

  _render() {
    if (!this._hass || !this._config) return;
    const tiles = METRICS.map((m) => this._tile(m)).join("");
    const body = tiles
      ? `<div class="tiles">${tiles}</div>${this._alarms()}`
      : `<div class="empty">No Bluelab measurements found for this device.</div>`;
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        ${this._header()}
        ${body}
      </ha-card>`;
    this.shadowRoot.querySelectorAll("[data-entity]").forEach((el) => {
      const entityId = el.dataset.entity;
      if (!entityId) return;
      el.addEventListener("click", () => this._moreInfo(entityId));
    });
  }

  _moreInfo(entityId) {
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }
}

const STYLE = `
  ha-card { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  .header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .name { font-size: 1.15rem; font-weight: 600; color: var(--primary-text-color); line-height: 1.3; }
  .sub { font-size: 0.8rem; color: var(--secondary-text-color); cursor: pointer; }
  .header-pill { cursor: pointer; flex-shrink: 0; }
  .pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 8px; border-radius: 999px;
    font-size: 0.8rem; font-weight: 500; --mdc-icon-size: 16px; }
  .pill.ok { color: var(--success-color, #43a047); background: color-mix(in srgb, var(--success-color, #43a047) 14%, transparent); }
  .pill.bad { color: var(--error-color, #db4437); background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); }
  .pill.off { color: var(--secondary-text-color); background: color-mix(in srgb, var(--secondary-text-color) 14%, transparent); }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
  .tile { all: unset; box-sizing: border-box; cursor: pointer; position: relative; overflow: hidden;
    display: flex; flex-direction: column; gap: 6px; padding: 12px 12px 0; min-height: 132px;
    border-radius: 12px; border: 1px solid var(--divider-color);
    background: color-mix(in srgb, var(--accent) 5%, var(--card-background-color, var(--ha-card-background, #fff)));
    transition: border-color 0.2s ease, transform 0.1s ease; }
  .tile:hover { border-color: var(--accent); }
  .tile:active { transform: scale(0.99); }
  .tile:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .tile-head { display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color);
    font-size: 0.8rem; --mdc-icon-size: 18px; }
  .tile-head ha-icon { color: var(--accent); }
  .label { font-weight: 500; }
  .status { margin-left: auto; font-weight: 600; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em; }
  .value { font-size: 1.75rem; font-weight: 600; color: var(--primary-text-color); line-height: 1.15;
    font-variant-numeric: tabular-nums; z-index: 1; }
  .tag { align-self: flex-start; font-size: 0.7rem; font-weight: 600; padding: 2px 6px; border-radius: 6px;
    color: var(--error-color, #db4437); background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); z-index: 1; }
  .range { position: relative; height: 6px; margin-top: 4px; z-index: 1; }
  .track { position: absolute; inset: 0; border-radius: 3px; background: var(--divider-color); }
  .band { position: absolute; top: 0; bottom: 0; border-radius: 3px;
    background: color-mix(in srgb, var(--success-color, #43a047) 45%, transparent); }
  .marker { position: absolute; top: -3px; width: 4px; height: 12px; margin-left: -2px; border-radius: 2px;
    box-shadow: 0 0 0 2px var(--card-background-color, #fff); }
  .range-labels { display: flex; justify-content: space-between; font-size: 0.68rem;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; z-index: 1; }
  .spark { display: block; width: calc(100% + 24px); height: 34px; margin: auto -12px 0; }
  .alarms { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px 4px 6px; border-radius: 999px;
    font-size: 0.78rem; font-weight: 500; cursor: pointer; --mdc-icon-size: 16px;
    color: var(--error-color, #db4437); background: color-mix(in srgb, var(--error-color, #db4437) 12%, transparent); }
  .empty { color: var(--secondary-text-color); font-size: 0.9rem; }
`;

if (!customElements.get("bluelab-edenic-card")) {
  customElements.define("bluelab-edenic-card", BluelabEdenicCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "bluelab-edenic-card",
    name: "Bluelab",
    description: "pH, EC and temperature with target ranges, trends and alarms for a Bluelab device.",
    preview: true,
    documentationURL: "https://github.com/JakeTheRabbit/ha-bluelab-edenic",
  });
  console.info(`%c BLUELAB-EDENIC-CARD %c ${CARD_VERSION} `, "color:#fff;background:#0b7fc1;font-weight:600", "color:#0b7fc1");
}
