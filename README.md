# Adaptive Zoning

Intelligent zone-based HVAC control for Home Assistant. Control room temperature independently using smart vents, dampers, or bypass dampers with automatic climate balancing and scheduling.

| | |
|---|---|
| **Domain** | `adaptive_zoning` |
| **Entity prefix** | `adaptive_zoning_` (e.g., `switch.adaptive_zoning_room_office_active`) |
| **Install folder** | `custom_components/adaptive_zoning` |
| **Frontend** | Auto-registered Lovelace strategy and cards |
| **Minimum HA version** | 2024.1.0 |

## What It Does

Adaptive Zoning manages:
- **Zones**: HVAC system segments tied to climate (thermostat) entities
- **Rooms**: Individual areas with temperature setpoints and role-based demand
- **Vents**: Smart dampers/vents that balance airflow based on comfort targets
- **Schedules**: Time-based room activation and setpoint management
- **Fallbacks**: Safe defaults when sensors or vents go offline

It does **not** create Home Assistant automations or scripts — you control zoning entirely through the integration's UI and services.

## Prerequisites

- Home Assistant **2024.1.0** or newer
- At least one **climate entity** (thermostat) to control
- Smart **vent/damper entities** (cover type, supporting position or tilt commands)
- Home Assistant **Areas** for each room you want to zone
- Temperature **sensors** for rooms (sensor entities or climate attributes)

**Flair integration is optional** — Adaptive Zoning works with any vent/damper entities.

## Quick Start

1. Install Adaptive Zoning (via HACS or local copy)
2. **Settings → Devices & services → Add integration → Adaptive Zoning**
3. **Configure:**
   - Add a **thermostat zone** and link its `climate.*` entity
   - Add a **room**: pick an Area, assign the zone, role, temperature sensor, and vents
4. Open the **Adaptive Zoning** dashboard
5. Activate a room and confirm vents move toward comfort targets

## Installation

### Development (local copy)

1. Copy or symlink this folder to `<HA_CONFIG>/custom_components/adaptive_zoning`
2. Restart Home Assistant
3. **Settings → Devices & services → Add integration → Adaptive Zoning**

### HACS (Community Store)

1. HACS → Integrations → ⋮ → Custom repositories
2. Add `https://github.com/Techgeekster/adaptive-zoning-ha` (category: Integration)
3. Install **Adaptive Zoning**, restart HA, then add the integration

## Key Concepts

### Zones
A zone maps to one HVAC system segment and one thermostat (climate entity). Configure:
- Linked climate entity
- Default HVAC mode (heat/cool/heat-cool/fan/off/eco)
- Optional zone schedule for mode/fan changes
- Optional outdoor temperature (for eco-mode viability)

### Rooms
Each room belongs to one Area and one zone. Define:
- **Role**: Demand (calls for heat/cool), Balanced, Actuator, or Manual-only
- **Temperature sensor**: for comfort evaluation
- **Vents**: smart (position-controlled) or manual (user-operated)
- **Optional sensors**: humidity, motion, window/door contact
- **Optional set-point sync**: bidirectional link to another climate entity

### Vent Types
- **Smart vents**: commands sent via `cover.set_cover_tilt_position` or `cover.set_cover_position`
- **Manual vents**: tracked for airflow planning, no commands sent
- **Entity-agnostic**: supports any vent/damper with a cover entity

### Comfort Targets
Each room has **set-point**, **min**, and **max** temperatures. When Active:
- Room activates via manual switch, set-point change, schedule, or motion
- Set-point is maintained within thresholds
- Inactive rooms use a wider tolerance band
- Manual overrides expire after a global timeout or schedule change

### Schedules
Per-room time blocks control:
- Active/Inactive state
- Set-point override
- Optional fan-on toggle
- (Zone schedules also control zone HVAC mode)

Run **`adaptive_zoning.regenerate_lovelace`** after adding/renaming zones/rooms to refresh dashboard fragments.

## Safety Features

- **Max restriction ratio**: limits how much vents can close in aggregate (back-pressure safety)
- **Duct pressure monitoring**: overrides vent-count assumptions if pressure rises
- **Fallback modes**: when sensors/vents go offline, vents default to safe positions (open or half-open per setting)
- **Obstructed vent tracking**: manual override weight for vents reported as blocked
- **Dual-control prevention**: only one entity (zoning or user) commands vents at a time

## Lovelace

### Default Dashboard

Create a dashboard with this raw config:

```yaml
views:
  - title: Adaptive Zoning
    path: "0"
    strategy:
      type: custom:adaptive_zoning
```

### Templates

| Template | Contents |
|----------|----------|
| `app` (default) | Home, Schedule, Charts, Settings tabs |
| `home` | Zone columns + room list |
| `scheduling` | Schedule editor |
| `settings` | Global + zone + room options |
| `charting` | Runtime hour charts |
| `room` | Single room view |
| `zone` | Single zone view |

Example — room view only:

```yaml
views:
  - title: Office
    strategy:
      type: custom:adaptive_zoning
      template: room
      room: Office
```

## Events

Listen on **`adaptive_zoning`** event type. Example events:
- `room_active_changed`
- `room_comfort_state_changed`
- `room_set_point_changed`
- `zone_hvac_mode_changed`
- `safety_override`

See `ARCHITECTURE.md` for full event list.

## Architecture

See `ARCHITECTURE.md` for:
- Entity types and platforms
- Zone/room/vent data models
- Control logic and comfort algorithms
- Integration points and event dispatch

## Contributing

See `CONTRIBUTING.md` for development setup, code style, and PR process.

## Troubleshooting

| Symptom | Solution |
|---------|----------|
| Strategy timeout | Use `custom:adaptive_zoning` (underscore). Hard-refresh browser. Check resource `/adaptive_zoning_files/adaptive_zoning_loader.js` exists. |
| Vents not moving | Check room is Active, sensors online, vents in manual control (no other automations). |
| Sensor offline | After grace period, fallback mode opens or half-opens vents. |
| Dashboard blank after update | Reload integration + Ctrl+F5. |
| Charts empty | Enable Recorder history; run equipment to accumulate runtime. |

## License

MIT License — see LICENSE file.

## Version

See `manifest.json` for current version. Changelog available in GitHub releases.
