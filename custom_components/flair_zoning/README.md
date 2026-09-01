# Flair Zoning

Local vent zoning for Home Assistant on top of the [Flair](https://www.flair.co/) integration.

Flair Zoning owns set-points, schedules, room **active** state, and vent positioning while the Flair structure is in **Manual** mode. It does **not** create Home Assistant automations or scripts for core zoning. Optional alert scripts are ones you create yourself.

| | |
|---|---|
| Domain | `flair_zoning` |
| Entity prefix | `flair_zoning_` (e.g. `switch.flair_zoning_room_office_active`) |
| Install folder | `custom_components/flair_zoning` |
| Frontend | `/flair_zoning_files/…` (auto-registered Lovelace resource) |

---

## Prerequisites

- Home Assistant **2024.8** or newer
- [Flair integration](https://github.com/flair-hvac/flair-homeassistant) installed and working
- Flair structure **system mode = Manual**
- Home Assistant **Areas** for each room you will zone
- Zone thermostats as `climate.*` entities; room temps as `sensor.*` / climate attributes; smart vents as Flair `cover.*` (optional duct-pressure sensors)

Pucks are **not** required.

---

## Installation

### Local copy / symlink (development)

1. Copy or symlink this folder to `<HA_CONFIG>/custom_components/flair_zoning`.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Flair Zoning**.

### HACS custom repository

1. Install the Flair integration first.
2. HACS → Integrations → ⋮ → Custom repositories → add this repo (category: Integration).
3. Install **Flair Zoning**, restart HA, then add the integration.

After any update: restart or reload the integration, then **hard-refresh** the browser (Ctrl+F5 / Cmd+Shift+R).

---

## Quick start

1. Add **Flair Zoning** and open **Configure**.
2. Create a **thermostat zone** and link its `climate.*` entity (e.g. downstairs Nest).
3. Create a **zoning room**: pick an Area, assign the zone, role, temperature sensor, and vents.
4. Open the **Flair Zoning** dashboard (or create one — see [Lovelace](#lovelace-dashboards--templates)).
5. Activate a room or change its set-point and confirm smart vents move.

Run **`flair_zoning.regenerate_lovelace`** (Developer Tools → Actions) after adding or renaming zones/rooms if you use the generated YAML fragments.

---

## Thermostat zones

A zone is one HVAC system segment tied to one `climate.*` thermostat.

**Configure:** integration **Configure** → add/edit zone.

- Link the climate entity and set default HVAC mode (heat / cool / heat-cool / fan / off / eco).
- Total vent count is **derived** from registered room vents (not typed by hand).
- Optional zone schedule can change HVAC mode per time block.
- Home UI can start a temporary **fan hold** (fan on for N minutes, then restore).

---

## Zoning rooms

A room maps to one Area and one zone.

**Roles**

| Role | Behavior |
|------|----------|
| **Demand** | Can call for heat/cool when Active and off target |
| **Balanced** | Participates in comfort + vent planning |
| **Actuator** | Vent-driven; follows zone demand |
| **Manual only** | Vents only; no automatic demand |

**Register:** smart and/or manual vents, temperature sensor, optional humidity, motion, window/door sensors, optional set-point source climate (bidirectional sync with Nest, etc.).

Each vent has `vent_zoning_type` **smart** or **manual**. **Obstructed** is a user-reported overlay (not a Flair hardware state).

---

## Comfort targets

Each room has **set-point**, **min**, and **max** (min ≤ set-point ≤ max).

- **Set-point threshold** (±°): how far from set-point before comfort state leaves “at target.”
- **Inactive set-point threshold**: wider band while the room is Inactive.
- Values persist until changed by **you** or a **schedule** block.
- Changing set-point from the thermostat (or linked set-point climate) activates the room and holds that set-point for the current schedule block until the block changes.

---

## Active mode

A room is **Active** or **Inactive**. Only Active rooms drive demand and normal vent logic (Inactive rooms still respect min/max safety).

**What can activate a room**

- Manual Active switch / hold
- User set-point change (UI, Nest linked as set-point source, etc.)
- Schedule block marked Active
- Motion (if enabled), until motion timeout
- Automation via services / bus events

Manual overrides expire after the global **manual override timeout** (default 6 hours) or when the schedule block changes. On expiry the room goes Inactive and its set-point resets to the **zone set-point**.

**Zone thermostat sync (not a user override):** In cool mode the linked zone thermostat is driven to the **lowest** room set-point; in heat mode to the **highest**; in heat/cool to the span of room set-points. Those writes are extension-owned and do **not** start user thermostat override or wipe room holds.

---

## Schedules

Per-room time blocks control Active/Inactive, set-point, optional **fan on for the block**, and (via zone schedule) HVAC mode.

**Where:** Flair Zoning dashboard → **Schedule** tab (`flair-zoning-schedule-card`).

- Day-of-week checkboxes, start/end times, mode Active/Inactive, set-point slider, **Fan** toggle, multi-room assignment
- **Presets** (Summer/Fall/…) and **Default to Inactive** for unscheduled time
- Fan preference turns the **zone thermostat fan on** while any room in that zone is in a fan-on block, then restores the previous fan mode
- A **manual fan change** (home fan hold, zone fan select, or thermostat fan mode) **overrides** schedule fan until the next schedule block change (or until a timed fan hold expires)

**Hold until next schedule event:** Schedule targets are applied when a block **starts** (and once on HA restart if no block id was tracked yet). They are **not** re-applied every control cycle. A user set-point or Active change during a block **holds** until the next block boundary (or the 6-hour manual override timeout).

When a room becomes **Inactive** (schedule, timeout, or manual off), its set-point resets to the **zone set-point** (zone override or global default).

HA `schedule.*` / Calendar entities are optional triggers only — Flair Zoning schedule storage is the source of truth.

---

## Global settings

**Where:** Dashboard → **Settings**, or template `global_settings`.

| Setting | Default | Notes |
|---------|---------|--------|
| Temperature unit | °F | Affects display / comfort numbers |
| Default set-point / min / max | 72 / 68 / 75 | New rooms inherit unless overridden |
| Set-point threshold | 1° | Active comfort band |
| Inactive set-point threshold | 3° | Wider band when Inactive |
| Connection alert grace | 5 min | Before fallbacks / connection-lost script |
| HVAC clash debounce | 2 min | Before clash script |
| Control interval | 30 s | Comfort + vent recompute |
| Runtime retention | 10 days* | Chart history kept by Flair Zoning |
| Motion timeout | 30 min | Default for motion-based Active |
| Open window/door default | None | none / suspend zone / suspend room / fan only |
| Sensor offline fallback | **Open vents** | After grace: open vs half-open |
| Vent offline fallback | **Open remaining vents** | After grace |
| Eco mode default | Disabled | Rooms/zones that inherit |
| Max restriction ratio | ~0.33 | Max closed-vent weight per zone (ack required to raise risk) |
| Manual override timeout | 6 h | Clears manual Active holds |
| HVAC clash script | optional | Your `script.*` |

\*Raise retention in Global settings and match Recorder `purge_keep_days` if you want longer charts.

**Inherit model:** Global → Zone → Room. Room **inherit** uses the zone effective value; zone **inherit** uses global. Changing global only affects rooms/zones still on inherit. Use **Re-apply global settings** (integration options, or service `flair_zoning.reapply_global_settings` with `confirm: true`) to reset policy overrides to inherit. That does **not** clear set-point/min/max or transient user overrides (set-point hold, Bypass eco, thermostat/fan holds, vent locks). Zone-scoped reset: `flair_zoning.reapply_zone_settings`.

---

## Eco-mode

Set the zone HVAC mode to **Eco** (zoning-only — not written as “eco” to the thermostat). Eco uses the blower + vents to even rooms and nudge toward set-points, and escalates to heat/cool when needed.

- **Equalization:** if a room’s temperature is far from other rooms in the zone, Eco turns the **fan** on to recirculate and mix
- **Adjustment period** (global default **120 minutes**, overridable per zone under Advanced): if that room’s temperature does not improve within the period, Eco escalates to **heat** or **cool**
- **Fan viability:** Eco skips fan and escalates immediately when recirculation cannot help—e.g. cooling while outdoor is much hotter than the room (eco cooling delta) and no cooler peer room exists to mix from. Re-evaluated as temps change.
- **Min/max violations** escalate immediately (no wait)
- **Bypass eco** (room switch): force heat/cool for that room until it reaches target, then Bypass turns off and Eco resumes
- Bypass also clears on the next schedule block change

Assign an **outdoor temperature** entity in Global settings so Eco can judge fan viability. Fan mode recirculates indoor air; it does not pull outdoor air on a typical residential system.

---

## Window & door sensors

Register binary sensors on a room. Responses:

| Response | Effect |
|----------|--------|
| **None** | No automatic action |
| **Suspend room** | Room stops demanding; vents safe |
| **Suspend zone** | Zone thermostat suspend (off or fan — zone setting) |
| **Fan only** | Prefer fan while open |

Per-sensor overrides are allowed. Status shows open/closed/unavailable and active response.

---

## Safety

- **Duct pressure:** if available, overrides bad vent-count assumptions when pressure is high
- **Max restriction ratio:** limits how “closed” a zone’s vents can be in aggregate
- **Obstructed weight:** how much an obstructed vent counts toward restriction
- Vent command priority: safety → open-response / fallback → comfort plan → manual overrides

---

## Fallbacks

After the **connection alert grace** period:

| Situation | Open vents | Half-open vents |
|-----------|------------|-----------------|
| Temperature sensor offline | That room’s smart vents **Open** | Smart vents **Half** |
| Smart vent offline | Remaining online vents **Open** | Remaining online vents **Half** |

Global defaults are **Open vents**. Rooms can inherit or override. Fallbacks do not apply to rooms with no smart vents.

---

## HVAC runtime & charts

Each zone exposes:

- `sensor.flair_zoning_zone_{slug}_hvac_action` — heating / cooling / fan / idle / off
- `sensor.flair_zoning_zone_{slug}_runtime_{heating|cooling|fan|eco|idle}` — cumulative hours

**Charts** tab: per-zone runtime hour charts (Recorder + Flair daily retention). Fan recirculation while the zone is in **Eco** counts as Eco (green); explicit Fan mode is yellow; Idle is grey. Use **Sync from Recorder** once to backfill. Align Recorder `purge_keep_days` with **Runtime retention** for long history.

---

## Lovelace dashboards & templates

### Recommended dashboard (default UI)

Create a dashboard (or use the one the integration registers) with this **entire** raw config:

```yaml
views:
  - title: Flair Zoning
    path: "0"
    strategy:
      type: custom:flair_zoning
```

**Important:** use underscore `custom:flair_zoning`, not hyphen `custom:flair-zoning`. A wrong type causes:

`Timeout waiting for strategy element ll-strategy-view-flair-zoning`

That opens the in-app tabs: **Home | Schedule | Charts | Settings**.

Top-level dashboard strategy also works:

```yaml
strategy:
  type: custom:flair_zoning
```

### Templates

| Template | Contents |
|----------|----------|
| `app` (default) | Home, Schedule, Charts, Settings |
| `home` | Zone columns + rooms |
| `scheduling` | Schedule editor |
| `global_settings` | Global options only |
| `settings` | Global + zones + rooms |
| `room` | One room (`room: Office` or `room_id: …`) |
| `room_settings` | One room’s entity settings |
| `zone` | One zone (`zone: Main Floor`) |
| `charting` | Runtime charts only |
| `overview` / `zones` / `rooms` | Markdown / entity stacks |

Example — Charts only:

```yaml
strategy:
  type: custom:flair_zoning
  template: charting
```

Example — room view on another dashboard:

```yaml
views:
  - title: Office
    strategy:
      type: custom:flair_zoning
      template: room
      room: Office
```

### Resources

Storage-mode HA: the integration auto-registers:

`/flair_zoning_files/flair_zoning_loader.js?v=<version>` as type **`js`**.

YAML-mode resources (keep `?v=` in sync with `manifest.json`):

```yaml
lovelace:
  resources:
    - url: /flair_zoning_files/flair_zoning_loader.js?v=0.3.195
      type: js
```

### Generated YAML

After **`flair_zoning.regenerate_lovelace`**, fragments live under `lovelace/` in this folder (`app.yaml`, `home.yaml`, `scheduling.yaml`, `charting.yaml`, per-room/zone files, etc.). Copy into Raw configuration as needed.

### After a power outage / “Storage corruption”

The integration **self-heals** `lovelace.flair_zoning` and `lovelace_resources` on every reload/restart (v0.3.197+). It recreates missing/empty/invalid JSON, normalizes `custom:flair-zoning` → `custom:flair_zoning`, and fixes broken resource entries (`res_type` → `type`).

If HA still shows a corruption repair after an outage:

1. **Reload the Flair Zoning integration** (or restart HA) so repair runs
2. **Submit** the repair notice
3. **Ctrl+F5** the dashboard

Do **not** edit `.storage` files by hand or with PowerShell — that caused prior corruption. The integration uses atomic JSON writes only.

---

## Optional alert scripts

The integration **never** creates these. You create `script.*` entities and point Global / room settings at them.

### `script.flair_zoning_device_connection_lost` (recommended id)

- **When:** room temperature sensor or smart vent unavailable for the connection grace period
- **Where:** room → connection-lost script
- **Variables:** `room_name`, `area_id`, `entity_id`, `device_type` (`temperature_sensor` | `smart_vent`), `duration_minutes`

### `script.flair_zoning_hvac_clash` (recommended id)

- **When:** one zone actively heating while another actively cooling, longer than clash debounce
- **Where:** Global settings → HVAC clash script
- **Variables:** `heating_zones`, `cooling_zones`, `thermostat_entities`, `clash_duration_minutes`

---

## Automation events

Listen on event type **`flair_zoning`**. Filter with `event_data.event_type`.

| `event_type` | Fires when |
|--------------|------------|
| `room_active_changed` | Room Active on/off |
| `room_comfort_state_changed` | Comfort band state changes |
| `room_set_point_changed` | Set-point changes |
| `schedule_block_changed` | Current schedule block changes |
| `zone_hvac_mode_changed` | Zone HVAC mode changes |
| `zone_hvac_action_changed` | heating/cooling/fan/idle/off |
| `user_thermostat_override_changed` | User thermostat override |
| `open_response_changed` | Window/door response active |
| `override_eco_mode_changed` | Override eco on/off |
| `vent_position_override_changed` | Manual vent override |
| `sensor_fallback_changed` | Sensor fallback active |
| `vent_fallback_changed` | Vent fallback active |
| `device_connection_lost` | Grace elapsed for sensor/vent |
| `hvac_clash_changed` | Clash start/end |
| `safety_override` | Back-pressure / safety |
| `vent_command_mismatch` | Reported ≠ commanded vent |

Example:

```yaml
automation:
  - alias: Notify Flair Zoning clash
    triggers:
      - trigger: event
        event_type: flair_zoning
        event_data:
          event_type: hvac_clash_changed
    conditions:
      - condition: template
        value_template: "{{ trigger.event.data.active }}"
    actions:
      - action: notify.persistent_notification
        data:
          message: "HVAC clash: {{ trigger.event.data }}"
```

Prefer automations/scripts named with the `flair_zoning_` prefix for discoverability.

---

## Migrating legacy vent automations

1. Configure zones and rooms in Flair Zoning until vents behave as expected.
2. **Disable** old YAML/UI automations that call Flair covers or Nest set-points for those rooms.
3. Leave Flair structure in **Manual**.
4. Optionally listen to `flair_zoning` events for notifications only — not for core vent logic.

---

## Troubleshooting

| Symptom | What to try |
|---------|-------------|
| Strategy timeout / `ll-strategy-view-flair-zoning` | Dashboard YAML must use `custom:flair_zoning` (**underscore**). Hard-refresh. Confirm resource `/flair_zoning_files/flair_zoning_loader.js?v=…` exists (type `js`). |
| Storage corruption `lovelace.flair_zoning` | Restore valid JSON (see Lovelace section), restart HA. |
| Dashboard blank after update | Reload Flair Zoning integration + Ctrl+F5. Check Settings footer for UI build version. |
| Vents not moving | Flair Manual mode? Room Active? Smart vents online? Check safety / fallback status. |
| Sensor offline | After grace, fallback opens or half-opens vents per setting. |
| Charts empty | Need Recorder history or **Sync from Recorder**; run equipment so runtime accumulates. |
| Nest jumped to odd set-point | Check Scheduler / other integrations writing `climate.*`; Family Room set-point sync uses midpoint of heat/cool dual setpoints. |
| HVAC clash notification | One zone heating while another cools past debounce — check modes and demand. |

---

## FAQ

**Multiple rooms Active in one zone?**  
Yes. Demand and vent plans combine; back-pressure limits how closed vents can be.

**Inactive room still has min/max?**  
Yes — Inactive uses the wider inactive threshold for set-point diagnostics. If any **Active** room in the zone is outside its **active** threshold, inactive set-point need is ignored (Active takes priority); min/max violations still matter for safety.

**Inherit vs override?**  
Inherit tracks parent. Custom sticks until you change it or use Re-apply global.

**Events vs scripts?**  
Core zoning never uses your automations. Events/scripts are for *your* notifications and extras only.

**Can I use Charts alone?**  
Yes — `template: charting`.

---

## Naming convention

Do **not** use bare `flair_` for zoning-owned assets — that namespace belongs to the base Flair integration. Always prefer `flair_zoning_` for entities, scripts, and related automations you create.

---

## Version

See `manifest.json` in this folder (`version` field). Frontend loader URL should match that version (`?v=`).
