# Flair Zoning

## Overview

Local vent zoning for Home Assistant on top of the [Flair](https://www.flair.co/) integration. Flair still talks to the hardware. Flair Zoning decides set-points, schedules, room **active** state, and vent positions while the Flair structure is in **Manual** mode.

Flair Pucks are **not** required. Temperature can come from any `sensor` or `climate` entity you assign.

Core zoning runs inside the integration. It does **not** create Home Assistant automations or scripts. You can listen to `flair_zoning` bus events and call services from automations you write yourself. Optional alert scripts are also ones you create.

The integration generates Lovelace dashboards (Home, Schedule, Charts, Settings) so you do not hand-author the default UI.

Nothing in the package assumes a particular house. There are no built-in room names, thermostat entity ids, or vent lists. Areas, climates, sensors, and covers come only from your Home Assistant configuration.

| | |
|---|---|
| Domain | `flair_zoning` |
| Entity prefix | `flair_zoning_` (e.g. `switch.flair_zoning_room_office_active`) |
| Install folder | `custom_components/flair_zoning` |
| Frontend | `/flair_zoning_files/…` (auto-registered Lovelace resource) |

Do **not** use a bare `flair_` prefix for zoning-owned entities, scripts, or automations. That namespace belongs to the base Flair integration.

---

## Prerequisites

Install and configure Flair before Flair Zoning.

- Home Assistant **2024.8** or newer
- [Flair integration](https://github.com/flair-hvac/flair-homeassistant) installed and working (HACS or a manual copy)
- Flair structure **system mode = Manual**
- Home Assistant **Areas** for each room you will zone
- Supported entities you already have in Home Assistant:
  - Zone thermostat: `climate.*`
  - Room temperature: `sensor.*`, or a climate attribute
  - Optional set-point climate (bidirectional sync): `climate.*`
  - Smart vents: Flair `cover.*`
  - Optional duct pressure: `sensor.*` linked to a smart vent
  - Optional motion, window, and door: `binary_sensor.*`
  - Manual vents: Flair Zoning position selects (no cover command)

Pucks are **not** required.

---

## Installation

### Local copy / symlink (development)

1. Copy or symlink this folder to `<HA_CONFIG>/custom_components/flair_zoning`.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Flair Zoning**.

### HACS custom repository

Use this before the integration is in the default HACS store.

1. Install the Flair integration first.
2. HACS → Integrations → ⋮ → Custom repositories → add this GitHub repository (category: Integration).
3. Install **Flair Zoning**, restart Home Assistant, then add the integration.

### Default HACS

After Flair Zoning is listed in the default HACS store:

1. Install the Flair integration first.
2. HACS → Integrations → search **Flair Zoning** → Download.
3. Restart Home Assistant, then **Settings → Devices & services → Add integration → Flair Zoning**.

Until that listing exists, use the custom repository or a local copy.

### Verify

1. **Settings → Devices & services** shows **Flair Zoning**.
2. **Developer tools → States** lists entities whose ids start with `flair_zoning_` (for example `binary_sensor.flair_zoning_structure_manual_ok`).
3. **Settings → Automations** and **Scripts** do not gain new zoning logic from this integration. Alert scripts appear only if you create them.

After any update: restart or reload the integration, then **hard-refresh** the browser (Ctrl+F5 / Cmd+Shift+R).

---

## Quick start

1. Add **Flair Zoning** (**Settings → Devices & services → Add integration**) and open **Configure**.
2. Create a **thermostat zone** and link its `climate.*` entity.
3. Create a **zoning room**: pick an Area, assign the zone, choose a role, and assign a temperature sensor and vents.
4. Confirm the Flair structure is in **Manual**. `binary_sensor.flair_zoning_structure_manual_ok` should be on.
5. Open the **Flair Zoning** dashboard (or create one — see [Lovelace dashboards & templates](#lovelace-dashboards--templates)).
6. Turn the room **Active** or change its set-point. On the next conditioning call, that room’s smart vents should move (often within one 30-second control interval).

The integration regenerates Lovelace when you add, rename, or remove a zone or room. If a YAML-mode dashboard looks stale, run **`flair_zoning.regenerate_lovelace`** (Developer Tools → Actions) and hard-refresh the browser.

---

## How it works

One config entry owns every zone and room. A coordinator runs the control pipeline on Home Assistant state changes and again every **30 seconds** (the global control interval). Nothing in that loop is a generated automation.

Each cycle, in order:

1. **HVAC mode and runtime.** If the zone is not already Heat, Cool, Off, Fan, or Eco, the linked climate’s mode is copied in. Heat, Cool, Off, and Fan **stick**: a later change on the thermostat does not replace them. Eco is never overwritten by the thermostat. Runtime hour counters follow `hvac_action`.
2. **Duct pressure**, then the zone’s closed-vent weight (back-pressure).
3. **Schedules.** A new block is applied once, when it starts. It is not rewritten every cycle.
4. **Comfort.** Active / Inactive, motion timeout, and comfort state (`at_target`, `above_target`, `under_target`, `min_violation`, `max_violation`).
5. **Open windows and doors.**
6. **Fan hold**, then **demand-call** (nudge the zone thermostat if a room needs conditioning).
7. **Vent plan**, clamped by back-pressure, then sent to Flair covers. A reported position that stays wrong for about **45 seconds** is treated as a mismatch: the vent is commanded Half and a persistent notification is created.
8. **Connection fallbacks** and the optional connection-lost script.
9. **HVAC clash** across zones.

Vent commands are skipped while `binary_sensor.flair_zoning_structure_manual_ok` is off. The rest of the cycle still updates status.

`flair_zoning.run_control_cycle` (Developer Tools → Actions) runs that same function once. Use it when a state looks stuck. You do not need it in normal operation.

### What the vents do

Smart vents are commanded **Open**, **Half**, or **Closed**. **Obstructed** is only a report you set; it is not sent to the cover.

| Situation | Usual command |
|-----------|----------------|
| Active and the zone mode should correct the room (cool + too warm, heat + too cold, heat/cool either way) | Open |
| Active and at the set-point | Half |
| Inactive, inside min/max | Closed |
| Inactive with a mode-correctable min or max violation | Open, and the room stays Inactive |
| Actuator room while another room in the zone needs air | Half, otherwise Open |
| Manual-only room | No automatic command |
| Zone HVAC mode Off | Half (safety still applies) |
| Back-pressure or duct pressure would be exceeded | Stay Half or Open instead of Closed |

Several Active rooms in one zone are all kept. Air is shared. Back-pressure is what stops every vent from closing.

Weights toward the zone limit: Open **0**, Half **0.5**, Closed **1**, Obstructed **0.5** (the global obstructed weight). The default cap is one-third of the zone’s vent count.

### Demand-call

Room temperature decides whether the zone should run. The integration then writes the **zone** climate target so the thermostat actually calls:

- Cool: target at or below the climate’s current temperature, by at least the set-point threshold plus 1°.
- Heat: the mirror of that, upward.
- Off: no write.
- A demand-call write is marked as the integration’s own write. It does **not** count as you turning the dial, and it does not activate rooms by itself.

When the room is back at target, the climate target is restored.

### Motion and window sensors follow a source

Motion sensors and window/door sensors can live on the **zone** or on the **room**.

- **Inherit** (the default) uses the zone’s list.
- **Custom** uses the list stored on the room.

Saving a room that already has motion or window sensors flips that room to **Custom**, so those sensors are the ones that run. If the source is still Inherit and the zone list is empty, the room’s own sensor list is ignored: the motion switch will not turn on, and open-window response will not fire.

Set **Motion entity source** or **Entry entity source** to Custom when the sensors belong to that room. Set them to Inherit when every room in the zone should share the zone’s sensors.

---

## Thermostat zones

A zone is one HVAC system segment tied to one `climate.*` thermostat.

**Where:** integration **Configure** → add or edit a zone, or the dashboard **Settings** tab.

1. Name the zone and pick its Home Assistant area.
2. Link one `climate.*` thermostat.
3. Choose HVAC mode: heat, cool, heat/cool, fan, off, or **Eco** (Eco is zoning-only; it is not written to the thermostat as an “eco” mode).
4. Save. Vent count updates itself from the smart and manual vents you register on rooms in this zone. You do not type a vent total.

Optional: a zone schedule can change HVAC mode by time block. The Home tab can start a temporary **fan hold** (fan on for N minutes, then restore the previous fan mode).

**Mode changes on the physical thermostat or in the manufacturer app:**

- Temperature change: starts a user thermostat override, syncs rooms that use this climate as their set-point source, and can make those rooms Active.
- Mode-only change while the zone is already Heat, Cool, Off, or Fan: the zone selection **stays**. Rooms are not activated. Eco is also left alone if the zone is in Eco.
- The zone HVAC select in Flair Zoning is the control you use when you want the mode to change. Heat, Cool, Heat/Cool, Fan, and Off are written through to the climate. Eco is not.

---

## Zoning rooms

A room maps to one Area and one zone.

**Roles**

| Role | What it is for | Vents |
|------|----------------|--------|
| **Demand** | Has a temperature sensor and should call for air. Often fewer smart vents of its own. | Follow the comfort plan when this room has vents |
| **Balanced** | Sensor and vents. The usual room. | Comfort plan: Open when it needs conditioning, Half at target, Closed when Inactive |
| **Actuator** | Vents, little or no sensor. Moves air for other rooms in the zone. | Open, or Half when another room in the zone has higher demand |
| **Manual only** | You set the vent. | Never commanded by the comfort plan. Still counted in back-pressure |

**Where:** integration **Configure** → add or edit a room, or the room card on the dashboard.

1. Pick the Home Assistant **Area**. That area is the room’s identity.
2. Assign the thermostat zone and a role from the table above.
3. Assign a temperature sensor (required for demand). Actuator rooms can be vents-only.
4. Add smart vents (`cover.*`) and/or manual vents. Each vent is stored as `vent_zoning_type` **smart** or **manual**. Supply vents are named `vent_1`, `vent_2`, and so on.
5. Optionally add motion sensors, window/door sensors, humidity, and a set-point source climate.

**Obstructed** is a user-reported overlay on a smart vent (the obstruction select on the room). It is not a position Flair hardware reports. An obstructed vent still counts toward back-pressure using the global obstructed weight (default **0.5**). You cannot command Obstructed; you can command Open, Half, or Closed.

---

## Comfort targets

Each room has **set-point**, **min**, and **max** (min ≤ set-point ≤ max).

- **Set-point threshold** (±°): how far from set-point before comfort state leaves “at target.”
- **Inactive set-point threshold**: wider band while the room is Inactive.
- Values persist until changed by **you** or a **schedule** block.
- Changing set-point from the thermostat (or linked set-point climate) activates the room and holds that set-point for the current schedule block until the block changes.
- **Bypass eco** (the room switch; event name `override_eco_mode_changed`) forces heat or cool for that room until it reaches the set-point, you turn the switch off, or the schedule block changes. See [Eco-mode](#eco-mode).

---

## Active mode

A room is **Active** or **Inactive**. Only Active rooms drive demand and normal vent logic (Inactive rooms still respect min/max safety).

**What can activate a room**

- Manual Active switch / hold (`switch.flair_zoning_room_*_active`)
- User set-point change (dashboard, room climate card, or a climate linked as the set-point source)
- Schedule block marked Active
- Motion, when **Motion-based active mode** is on and the effective motion sensor (room Custom list, or the zone list when Inherit) reports on. The room stays Active until the motion timeout after the last detection (default **30 minutes**, inheritable). The switch does nothing if that effective list is empty.
- An automation calling `flair_zoning.set_room_active` with `room_id` and `active: true` (reason `automation`)

**Where:** the room card Active switch, the schedule card, or Developer Tools → Actions.

Manual overrides expire after the global **manual override timeout** (default 6 hours) or when the schedule block changes. On expiry the room goes Inactive and its set-point resets to the **zone set-point**.

`flair_zoning.return_room_to_auto` clears user overrides and restores the schedule-driven set-point and active state for one `room_id`.

**Zone thermostat sync (not a user override):** In cool mode the linked zone thermostat is driven to the **lowest** room set-point; in heat mode to the **highest**; in heat/cool to the span of room set-points. Those writes are extension-owned and do **not** start user thermostat override or wipe room holds.

---

## Schedules

Per-room time blocks control Active/Inactive, set-point, optional **fan on for the block**, and (via zone schedule) HVAC mode.

**Where:** Flair Zoning dashboard → **Schedule** tab (`flair-zoning-schedule-card`).

- Day-of-week checkboxes, start/end times, mode Active/Inactive, set-point slider, **Fan** toggle, multi-room assignment
- **Copy** one room’s blocks onto another room, or one day’s blocks onto another day
- **Presets** (Summer/Fall/… and ones you save). Applying a preset replaces that room’s blocks with the saved program
- **Default to Inactive** for unscheduled time (global setting, on by default). An Inactive block can still change the set-point without turning the room Active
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
| Sensor offline fallback | Enabled (Open) | Enabled commands **Open**; Disabled commands **Half**. Rooms may inherit or override |
| Vent offline fallback | Enabled (Open) | Same Open vs Half choice for vents that are still online |
| Eco mode default | Disabled | Rooms and zones that inherit |
| Eco cooling delta | 3° | Outdoor-vs-room gap used when Eco decides fan is not useful |
| Eco adjustment period | 120 min | How long Eco mixes before escalating to heat or cool |
| Outdoor temperature | none | Assign a sensor before relying on Eco fan viability |
| Duct pressure threshold | 1.0 kPa | At or above this, that vent is forced Open |
| Obstructed weight | 0.5 | Back-pressure weight of a user-reported Obstructed vent |
| Max restriction ratio | 1/3 | Max closed-vent weight per zone. Raising it requires an HVAC-risk acknowledgment |
| Schedule default | Inactive | Unscheduled time does not turn rooms Active |
| Manual override timeout | 6 h | Clears manual Active holds |
| HVAC clash script | optional | Your `script.*` |

\*Raise retention in Global settings and match Recorder `purge_keep_days` if you want longer charts.

**Inherit model:** Global → Zone → Room. A room set to **inherit** uses the zone’s effective value. A zone set to **inherit** uses the global value. Changing a global option updates inherit rooms and zones on the next control cycle. A room or zone with its own override keeps that override.

**Re-apply global settings** (dashboard Settings, or service `flair_zoning.reapply_global_settings` with `confirm: true`) sets every zone and room policy override back to inherit. It does **not** change the global values themselves, set-point / min / max, schedules, or transient user overrides (set-point hold, Bypass eco, thermostat or fan holds, vent locks).

**Re-apply one zone:** `flair_zoning.reapply_zone_settings` with `zone_id` and `confirm: true`. That resets rooms in that zone only. The zone’s own overrides stay.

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

**Where:** room settings → window/door sensors. Each sensor is a `binary_sensor` (`on` means open). The room’s open-response defaults to **inherit** (global default **None**). A single sensor can override the room.

**Entry entity source** must be **Custom** for the room’s own sensors to count. Inherit uses the zone’s sensors instead. A room saved with sensors is switched to Custom automatically.

**Suspend zone thermostat mode** is per zone, under zone settings: **off** (default) or **fan**. It applies only when a sensor’s effective response is **Suspend zone**.

Responses:

| Response | Effect |
|----------|--------|
| **None** | No automatic action |
| **Suspend room** | Room stops demanding; vents safe |
| **Suspend zone** | Zone thermostat suspend (off or fan — zone setting) |
| **Fan only** | Prefer fan while open |

Per-sensor overrides are allowed. Status shows open/closed/unavailable and active response.

---

## Safety

Safety runs before comfort on every control cycle.

- **Duct pressure:** each smart vent can have a pressure sensor. At or above the threshold (default **1.0 kPa**), that vent is commanded **Open** and the zone stops further restriction, even if the vent-count math would allow more Closed vents.
- **Back-pressure:** closed weight is summed across the zone. Open = 0, Half = 0.5, Closed = 1, Obstructed = the global weight (default **0.5**). The sum cannot exceed `vent count × max restriction ratio` (default one-third). Extra close requests stay Half or Open. Zone status includes the restriction summary when the limit is in play.
- Raising the max restriction ratio above one-third requires an explicit HVAC-risk acknowledgment.

Command priority on a cycle: duct pressure and back-pressure, then open-window response and connection fallbacks, then the comfort plan. A transient vent position override (you moved the cover, or set the override select) holds until you change the room set-point or clear it.

---

## Fallbacks

After the **connection alert grace** period:

| Situation | Open vents | Half-open vents |
|-----------|------------|-----------------|
| Temperature sensor offline | That room’s smart vents **Open** | Smart vents **Half** |
| Smart vent offline | Remaining online vents **Open** | Remaining online vents **Half** |

Global defaults are **Enabled**, which commands **Open**. Set the global or the room to **Disabled** for **Half**. Rooms can inherit or override. Fallbacks do not apply to rooms with no smart vents.

The same grace period gates the optional connection-lost script. That script runs **once per outage** and not again until the entity recovers and drops out again.

---

## HVAC runtime & charts

Each zone exposes:

- `sensor.flair_zoning_zone_{slug}_hvac_action` — heating / cooling / fan / idle / off
- `sensor.flair_zoning_zone_{slug}_runtime_{heating|cooling|fan|eco|idle}` — cumulative hours

**Where:** dashboard **Charts** tab, or a view with `template: charting`.

**Charts** show per-zone runtime hours (Recorder plus Flair Zoning’s own daily retention). Fan recirculation while the zone is in **Eco** counts as Eco (green); explicit Fan mode is yellow; Idle is grey. Use **Sync from Recorder** once to backfill.

Shipped retention default is **10 days** (Global settings). Raise it when you want a longer chart. Home Assistant Recorder `purge_keep_days` (often 10) deletes history on its own. If Flair Zoning retention is longer than that purge window, increase `purge_keep_days` or the older chart points disappear.

---

## Status fields

Room and zone **Status** sensors are short states plus attributes. Open the entity in Developer Tools → States to read them. The dashboard uses the same fields.

**Room status** (`sensor.flair_zoning_room_*_status` attributes):

| Attribute | Meaning |
|-----------|---------|
| `active`, `reason` | Active or Inactive, and why (`user_set_point_change`, `schedule`, `motion`, `automation`, …) |
| `role` | actuator, demand, balanced, or manual-only |
| `set_point`, `min`, `max` | Effective comfort targets |
| `effective_threshold` | Band in use right now |
| `effective_active_threshold`, `effective_inactive_threshold` | The two configured bands |
| `comfort_state` | `at_target`, `above_target`, `under_target`, `min_violation`, `max_violation` |
| `schedule_override_active`, `user_override_active`, `user_override_reasons` | Holds that block the schedule from rewriting the set-point |
| `override_eco_mode_active` | Bypass eco is on |
| `sensor_fallback`, `vent_fallback` | Connection fallback is currently commanding vents |
| `openings` | Registered window/door sensors and any per-sensor response override |
| `vents` | Type, commanded position, reported position, obstructed overlay, position override |
| `vent_command_mismatch` | Reported damper position stayed different from the last command |

**Zone status** (`sensor.flair_zoning_zone_*_status`): the state is the HVAC mode. Attributes include `hvac_action`, `demand_call_active`, `total_vent_count`, `room_count`, `manual_mode_ok`, runtime hour counters, `max_restriction_ratio`, and `restriction` (weight sum vs limit) when back-pressure math has run. `pipeline_error` appears only after a control cycle fails.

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

Use `room_id` instead of `room` when two rooms could share a display name. Zone views take `zone` (friendly name) or `zone_id`.

### Section strategy

Embed one block inside a sections view. The strategy type is still `custom:flair_zoning` (underscore).

```yaml
views:
  - title: Climate
    type: sections
    sections:
      - strategy:
          type: custom:flair_zoning
          template: room
          room: Office
```

`template` for a section: `home`, `app`, `scheduling`, `global_settings`, `settings`, `room`, `room_settings`, or `zone`. Room and zone templates need `room` / `room_id` or `zone` / `zone_id`.

### Resources

Storage-mode HA: the integration auto-registers:

`/flair_zoning_files/flair_zoning_loader.js?v=<version>` as type **`js`**.

YAML-mode resources (keep `?v=` in sync with `manifest.json`):

```yaml
lovelace:
  resources:
    - url: /flair_zoning_files/flair_zoning_loader.js?v=0.3.241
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

You may assign any `script.*` entity. Recommended ids use the `flair_zoning_` prefix so they sit next to the integration’s entities. Global timing:

| Setting | Default | Used for |
|---------|---------|----------|
| Connection alert grace period | 5 minutes | Connection-lost script, sensor fallback, vent fallback |
| HVAC clash alert debounce | 2 minutes | HVAC clash script |

### `script.flair_zoning_device_connection_lost` (recommended id)

| | |
|---|---|
| Purpose | Notify when a room’s temperature sensor or smart vent is unavailable |
| Where | Room settings → connection-lost alert script |
| When | That entity stays `unavailable` or `unknown` for the grace period |
| How often | Once per outage. It runs again only after the entity recovers and fails again |

Variables passed: `room_id`, `room_name`, `zone_id`, `area_id`, `entity_id`, `device_type` (`temperature_sensor` or `smart_vent`), `duration_minutes`.

### `script.flair_zoning_hvac_clash` (recommended id)

| | |
|---|---|
| Purpose | Notify when one zone is heating while another is cooling |
| Where | Global settings → HVAC clash alert script |
| When | The opposing actions last longer than the clash debounce |
| How often | Once per clash episode |

Variables passed: `heating_zones`, `cooling_zones`, `heating_zone_names`, `cooling_zone_names`, `thermostat_entities`, `clash_duration_minutes`.

---

## Automation events

Listen on the bus event **`flair_zoning`**. The subtype is `event_data.event_type`. Events fire on transitions only. A value that stays the same across later control cycles does not fire again.

**Developer tools → Events → Listen to events** and enter `flair_zoning` to watch them.

Room-scoped payloads include `room_id` and usually `zone_id`. Zone-scoped payloads include `zone_id`. Some also include `area_id`, `room_name`, or `zone_name`. Name automations you write for these events with a `flair_zoning_` prefix so they are easy to find. The integration does not create those automations.

### Room

`room_active_changed` — `active` and `previous_active` are `on` or `off`. `reason` is the active reason string.

```yaml
alias: flair_zoning_room_became_active
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: room_active_changed
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.active == 'on' }}"
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.room_id }} is active ({{ trigger.event.data.reason }})"
```

`room_comfort_state_changed` — `comfort_state` and `previous_comfort_state`: `at_target`, `above_target`, `under_target`, `min_violation`, `max_violation`.

```yaml
alias: flair_zoning_room_left_target
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: room_comfort_state_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.room_id }} comfort {{ trigger.event.data.comfort_state }}"
```

`room_set_point_changed` — `source` is `user`, `schedule`, or `user_thermostat`. Includes `set_point` and `previous_set_point` (min/max when those changed too).

```yaml
alias: flair_zoning_set_point_changed
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: room_set_point_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.room_id }} set-point {{ trigger.event.data.set_point }} ({{ trigger.event.data.source }})"
```

`schedule_block_changed` — `block_id`, `previous_block_id`, `active`, `set_point`, `min`, `max`, `fan_preference`.

```yaml
alias: flair_zoning_schedule_block
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: schedule_block_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Block {{ trigger.event.data.block_id }} active={{ trigger.event.data.active }}"
```

`open_response_changed` — `sensor_entity_id`, `response` (`none`, `suspend_zone`, `suspend_room`, `fan_only`), `active` (bool).

```yaml
alias: flair_zoning_window_opened
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: open_response_changed
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.active }}"
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.sensor_entity_id }} open ({{ trigger.event.data.response }})"
```

`override_eco_mode_changed` — `active` (bool). This is the Bypass eco switch.

```yaml
alias: flair_zoning_bypass_eco
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: override_eco_mode_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Bypass eco {{ trigger.event.data.active }} on {{ trigger.event.data.room_id }}"
```

`vent_position_override_changed` — `vent_entity_id`, `active` (bool), `position` (`open`, `half`, `closed`, or null when cleared).

```yaml
alias: flair_zoning_vent_locked
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: vent_position_override_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.vent_entity_id }} override {{ trigger.event.data.position }}"
```

`sensor_fallback_changed` — `active` (bool), `sensor_entity_id`.

```yaml
alias: flair_zoning_sensor_fallback
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: sensor_fallback_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Sensor fallback {{ trigger.event.data.active }} ({{ trigger.event.data.sensor_entity_id }})"
```

`vent_fallback_changed` — `active` (bool), `vent_entity_id`.

```yaml
alias: flair_zoning_vent_fallback
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: vent_fallback_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Vent fallback {{ trigger.event.data.active }} ({{ trigger.event.data.vent_entity_id }})"
```

`device_connection_lost` — `entity_id`, `device_type` (`temperature_sensor` or `smart_vent`), `duration_minutes`, plus `room_id`, `room_name`, `zone_id`, `area_id`.

```yaml
alias: flair_zoning_device_offline
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: device_connection_lost
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.entity_id }} offline {{ trigger.event.data.duration_minutes }} min"
```

### Zone

`zone_hvac_mode_changed` — `mode`, `previous_mode`, `source` (`user`, `schedule`, `eco_mode`, `open_response`, `zoning_ui`, or `climate`).

```yaml
alias: flair_zoning_zone_mode
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: zone_hvac_mode_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Zone {{ trigger.event.data.zone_id }} mode {{ trigger.event.data.mode }}"
```

`zone_hvac_action_changed` — `action` and `previous_action`: `off`, `heating`, `cooling`, `fan`, `idle`.

```yaml
alias: flair_zoning_zone_action
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: zone_hvac_action_changed
actions:
  - action: notify.persistent_notification
    data:
      message: "Zone {{ trigger.event.data.zone_id }} {{ trigger.event.data.action }}"
```

`user_thermostat_override_changed` — `active` (bool), `trigger` (`temperature`, `both`, or null when cleared). Mode-only thermostat changes do not start this override.

```yaml
alias: flair_zoning_user_dial
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: user_thermostat_override_changed
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.active }}"
actions:
  - action: notify.persistent_notification
    data:
      message: "Thermostat override ({{ trigger.event.data.trigger }})"
```

`hvac_clash_changed` — `active` (bool), `heating_zones`, `cooling_zones` (zone id lists).

```yaml
alias: flair_zoning_hvac_clash_event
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
      message: "Heating {{ trigger.event.data.heating_zones }} / cooling {{ trigger.event.data.cooling_zones }}"
```

### Safety

`safety_override` — `safety_type` is `duct_pressure` or `back_pressure`. `action_taken` is `open` (duct pressure) or `block_further_closed` (back-pressure). `vent_entity_id` is set for duct pressure and null for a zone-level back-pressure block.

```yaml
alias: flair_zoning_safety
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: safety_override
actions:
  - action: notify.persistent_notification
    data:
      message: "Safety {{ trigger.event.data.safety_type }}: {{ trigger.event.data.action_taken }}"
```

`vent_command_mismatch` — `vent_entity_id`, `commanded_position`, `reported_position`, `fallback_position` (`open` or `half`), `cleared` (`false` when detected, `true` when it clears). The integration also raises a persistent notification.

```yaml
alias: flair_zoning_vent_mismatch
triggers:
  - trigger: event
    event_type: flair_zoning
    event_data:
      event_type: vent_command_mismatch
conditions:
  - condition: template
    value_template: "{{ not trigger.event.data.cleared }}"
actions:
  - action: notify.persistent_notification
    data:
      message: "{{ trigger.event.data.vent_entity_id }} reported {{ trigger.event.data.reported_position }} after {{ trigger.event.data.commanded_position }}"
```

---

## Migrating legacy vent automations

1. Add the zone and each room in Flair Zoning, including the vents those old automations moved.
2. Watch a conditioning cycle and confirm vents move the way you want.
3. **Disable** the old YAML or UI automations that command those covers or write thermostat set-points. Leaving both enabled fights over the same vents.
4. Leave the Flair structure in **Manual**.
5. If you still want notifications, listen to `flair_zoning` events. Do not put vent commands back into automations.

---

## Troubleshooting

| Symptom | What to try |
|---------|-------------|
| Flair unavailable or vents ignored | Confirm the Flair integration is loaded and the structure is **Manual**. `binary_sensor.flair_zoning_structure_manual_ok` off means vent commands are blocked. A repair issue is raised when Manual mode is off. |
| Strategy timeout / `ll-strategy-view-flair-zoning` | Dashboard YAML must use `custom:flair_zoning` (**underscore**). Hard-refresh. Confirm resource `/flair_zoning_files/flair_zoning_loader.js?v=…` exists (type `js`). |
| Storage corruption `lovelace.flair_zoning` | Reload the integration so self-heal runs (see Lovelace section). Do not hand-edit `.storage`. |
| Dashboard blank or missing a new room | Reload Flair Zoning, then Ctrl+F5. Run `flair_zoning.regenerate_lovelace` if you use copied YAML. Auto-regeneration runs when a zone or room is added, renamed, or removed. |
| Vents not moving | Manual mode on? Room Active (or a min/max violation)? Smart vents online? Read room status `vents` and zone status `restriction` / `pipeline_error`. |
| State looks stuck | Developer Tools → Actions → `flair_zoning.run_control_cycle`. That runs one evaluation immediately. The log line `Completed one Flair Zoning control cycle` means it finished. A pipeline error is logged as a warning and copied onto zone status as `pipeline_error`. This action is for diagnosis. The 30-second cycle already runs on its own. |
| Sensor offline | After the grace period, fallback opens or half-opens vents. `sensor_fallback` on the room status sensor shows it. |
| Eco seems skipped | Eco needs an outdoor temperature entity to judge fan viability. If outdoor air cannot help (cooling while it is much hotter outside, and no cooler room to mix from), Eco escalates to heat or cool instead of waiting. Min/max violations escalate immediately. Bypass eco forces heat or cool until the set-point is met. |
| Window open but HVAC still conditioning | Check the sensor’s effective response (none / suspend room / suspend zone / fan only) on the room. Suspend zone uses that zone’s suspend thermostat mode (**off** or **fan**). `open_response_changed` fires when the response becomes active. |
| Charts empty | Need Recorder history or **Sync from Recorder**. Runtime accumulates only while equipment runs. |
| Thermostat set-point jumped | Another integration may be writing `climate.*`. A room whose set-point source is a heat/cool climate syncs to the midpoint of the dual set-points. Demand-call can also nudge the zone target while a room needs conditioning; that nudge is not a user override. |
| HVAC clash notification | One zone heating while another cools, longer than the debounce. Check zone HVAC modes and `hvac_action`. |

---

## FAQ

**Multiple rooms Active in one zone?**  
Yes. Demand and vent plans combine; back-pressure limits how closed vents can be.

**Inactive room still has min/max?**  
Yes — Inactive uses the wider inactive threshold for set-point diagnostics. If any **Active** room in the zone is outside its **active** threshold, inactive set-point need is ignored (Active takes priority); min/max violations still matter for safety.

**Inherit vs override?**  
Inherit tracks parent. Custom sticks until you change it or use Re-apply global.

**Events vs scripts?**  
Core zoning never uses your automations. `flair_zoning` events are a log of transitions you can listen to. The two alert scripts are optional calls into scripts you created. Use either, both, or neither.

**Can I use Charts alone?**  
Yes — `template: charting`.

**Will this work in a different house?**  
Yes. Copy the integration, add your own zones and rooms, and point them at your climates, sensors, and vents. Defaults are generic (°F, 72 / 68 / 75, 30-second cycle). Nothing is pre-bound to a room name or entity id.

---

## Services

Developer Tools → Actions. `room_id` and `zone_id` are the stored ids, not the friendly names. Read them from the room or zone **Status** sensor attributes (`room_id`, `zone_id`).

| Service | Fields | What it does |
|---------|--------|----------------|
| `flair_zoning.set_room_active` | `room_id`, `active` | Turn a room Active or Inactive. On uses reason `automation`. |
| `flair_zoning.return_room_to_auto` | `room_id` | Clear user overrides and restore the schedule’s set-point and active state. |
| `flair_zoning.regenerate_lovelace` | none | Rewrite `lovelace/*.yaml` from current zones and rooms. Also runs automatically on add, rename, and remove. |
| `flair_zoning.reapply_global_settings` | `confirm: true` | Set every zone and room policy override back to inherit. Does not change set-points, schedules, or transient holds. |
| `flair_zoning.reapply_zone_settings` | `zone_id`, `confirm: true` | Same reset for rooms in one zone. That zone’s own overrides stay. |
| `flair_zoning.run_control_cycle` | none | Run one control cycle now. For diagnosis. |

There is no service that creates automations or alert scripts.

## Entities you will see

Ids are `flair_zoning_` plus a slug from the zone or room name. Renaming a room updates the preferred id on the next reload. Examples use a room slug `office` and a zone slug `main_floor`.

| Entity | Use |
|--------|-----|
| `binary_sensor.flair_zoning_structure_manual_ok` | On only while the Flair structure is in Manual. Off blocks vent commands. |
| `binary_sensor.flair_zoning_hvac_clash` | On during a clash episode. |
| `switch.flair_zoning_room_office_active` | Active / Inactive. |
| `switch.flair_zoning_room_office_motion_enabled` | Allow motion to activate the room. Unavailable when no effective motion sensor exists. |
| `switch.flair_zoning_room_office_override_eco_mode` | Bypass eco for this room. |
| `climate.flair_zoning_room_office_climate` | Room set-point. Limits are the room min and max. |
| `number.flair_zoning_room_office_set_point` (and `_min`, `_max`) | The same targets as numbers. |
| `sensor.flair_zoning_room_office_status` | Short state plus the attribute rollup in [Status fields](#status-fields). |
| `sensor.flair_zoning_room_office_comfort_state` | Comfort band. |
| `sensor.flair_zoning_room_office_active_reason` | Why the room is Active. |
| `sensor.flair_zoning_room_office_holding_until` | When a manual hold expires, if one is running. |
| `sensor.flair_zoning_zone_main_floor_status` | Zone HVAC mode, plus demand-call, vent count, restriction. |
| `sensor.flair_zoning_zone_main_floor_hvac_action` | heating / cooling / fan / idle / off. |
| `sensor.flair_zoning_zone_main_floor_runtime_heating` (also `_cooling`, `_fan`, `_eco`, `_idle`) | Cumulative hours. |
| `select.flair_zoning_zone_main_floor_hvac_mode` | Heat, Cool, Heat/Cool, Fan, Off, Eco. |
| `select.flair_zoning_vent_*_position_override` | Auto, or a locked Open / Half / Closed. Changing the room set-point returns it to Auto. |
| `binary_sensor.flair_zoning_zone_main_floor_user_thermostat_override` | On after you change the zone climate temperature. |

Manual vents get a position select (Open / Half / Closed / Obstructed) instead of a cover command. Smart vents keep the Flair `cover.*` and add an obstruction select.

## For developers

Package path: `custom_components/flair_zoning`. Domain: `flair_zoning`. Home Assistant **2024.8+**. Hard dependencies in `manifest.json`: `flair`, `recorder`.

| Piece | Role |
|-------|------|
| `coordinator.py` | Store load, 30s loop, `_async_update_data` |
| `control/pipeline.py` | Cycle order above |
| `control/safety.py` | Duct pressure and back-pressure weights |
| `control/comfort.py` | Active, motion, comfort state |
| `control/schedule_engine.py` | Blocks, presets, fan preference |
| `control/thermostat_sync.py` | User dial vs extension writes, demand-call, fan hold |
| `control/vent_control.py` | Per-room vent plan |
| `control/eco_mode.py` | Eco mixing, adjustment period, Bypass eco |
| `control/open_response.py` | Window / door actions |
| `control/fallback.py` | Sensor and vent fallback, connection-lost script |
| `events.py` | `flair_zoning` bus events, transition-only |
| `services.py` | The actions in the table above |
| `storage.py` | `Store` JSON for zones, rooms, schedules, globals |
| `frontend/flair_zoning.js` | Dashboard, view, and section strategies |
| `lovelace/` | Generated YAML fragments |

Local install is a copy or symlink of this folder into `<HA_CONFIG>/custom_components/flair_zoning`, then a restart or a reload of the config entry. Frontend edits need a hard refresh. The loader URL is `/flair_zoning_files/flair_zoning_loader.js?v=<manifest version>`.

Tests: `pip install -r requirements_test.txt`, then `pytest tests` and `ruff check` / `ruff format` on `custom_components` and `tests`. Safety behavior (duct pressure, back-pressure, user-vs-extension thermostat writes, schedule vs Active) is covered by unit tests. Do not put a specific home’s entity ids into defaults.

Config lives in Home Assistant storage (`flair_zoning.<entry_id>`), not in YAML. Do not hand-edit `.storage` files. The integration rewrites `lovelace.flair_zoning` and the Lovelace resource entry itself on reload.

## Naming convention

Do **not** use bare `flair_` for zoning-owned assets — that namespace belongs to the base Flair integration. Always prefer `flair_zoning_` for entities, scripts, and related automations you create.

---

## Version

See `manifest.json` in this folder (`version` field). Frontend loader URL should match that version (`?v=`).
