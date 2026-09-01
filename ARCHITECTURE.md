# Adaptive Zoning Architecture

## Overview

Adaptive Zoning is a zone-based HVAC control integration for Home Assistant. It manages multiple independent "zones" (HVAC system segments), each with a thermostat and one or more rooms that share airflow via smart vents/dampers.

**Core responsibility:** Balance room temperatures by opening/closing vents, adjusting thermostat setpoints, and managing schedules—without requiring a specific HVAC brand.

## Data Model

### Zone (`models/zone.py`)
Represents one HVAC system segment:
- Linked `climate.*` entity (the thermostat)
- HVAC mode (heat, cool, heat_cool, fan, off, eco)
- List of rooms sharing this zone
- Runtime state (hvac_action: heating/cooling/fan/idle/off)
- Optional zone schedule (time-based mode changes)
- Comfort/safety settings (min/max vent restriction, etc.)

### Room (`models/room.py`)
Represents one physical space with independent comfort control:
- Belongs to one Area and one Zone
- Role: Demand (calls heat/cool), Balanced, Actuator, Manual-only
- Temperature setpoint (target) with min/max bounds
- Active/Inactive state (Active rooms drive demand; Inactive rooms apply safety only)
- List of vents (smart or manual)
- Optional temperature sensor, humidity, motion, window/door sensors
- Optional linked `climate.*` for bidirectional setpoint sync (e.g., Nest)
- Runtime state (comfort level: at-target, cold, hot, etc.)

### Vent (models implicit in control/)
A `cover.*` entity representing a smart damper or vent:
- Position (0-100%) or tilt (0-100%) commanded by zoning logic
- Reported position (feedback from sensor if available)
- Vent type: smart (command-driven) or manual (user-only)
- Role: standard or bypass damper

### Schedule (`models/schedule.py`)
Per-room or per-zone time blocks:
- Day-of-week and start/end times
- For rooms: Active/Inactive, setpoint override, fan-on toggle
- For zones: HVAC mode override
- Priority: schedule blocks apply when they start; manual changes hold until next block

## Entity Types & Platforms

Integration exposes entities per HA platform type:

| Platform | Entity | Purpose |
|----------|--------|---------|
| `climate` | Per-room "room climate" | Display comfort state, allow manual setpoint/Active changes |
| `sensor` | Zone runtime state, per-room comfort level | Track hvac_action, room temp status |
| `switch` | Room Active toggle | Manual on/off for zone demand |
| `number` | Setpoint adjusters | Adjust min/max/set-point per room/zone |
| `select` | Mode selector, role selector | Choose HVAC mode, room role |
| `button` | Trigger actions | Regenerate dashboard, apply global settings |
| `binary_sensor` | Hub device | Attached device for vent/sensor discovery |

## Control Pipeline

**Coordinator** (`coordinator.py`) runs on an interval (default 30s):

1. **Read phase:** Fetch all entity states (climate, sensors, covers)
2. **Evaluate phase:** Run comfort logic, check safety constraints
   - Per-room: evaluate current temp vs. setpoint → comfort state
   - Per-zone: evaluate all room demands → required thermostat mode/temp
   - Safety: check duct pressure, back-pressure limits, timeout expiry
3. **Plan phase:** Compute vent positions for each room
   - Comfort-based: open vents in cold rooms, close in hot
   - Safety-based: respect max restriction ratios
   - Manual overrides: apply user locks/holds
4. **Write phase:** Issue vent commands via cover service calls
5. **Emit phase:** Fire `adaptive_zoning` events for state changes

**Fallback logic:** If a room's temperature sensor goes offline after a grace period, open or half-open its vents (configurable per room).

## Abstraction: Entity Types

The integration is **brand-agnostic** — it works with any:
- `climate.*` for thermostat control
- `cover.*` for vent/damper commands
- `sensor.*` for temperature, humidity, pressure

**No hard dependency on any other integration** (e.g., no Flair-specific code path in setup or config flow).

**Optional integrations:** If Flair or another brand is installed, adapters can layer on top (e.g., detect Flair vents automatically). But setup never assumes a brand is present.

## Key Services

The integration exposes these services:

| Service | Purpose |
|---------|---------|
| `adaptive_zoning.reapply_global_settings` | Push global settings to rooms/zones still on inherit |
| `adaptive_zoning.reapply_zone_settings` | Push zone settings to rooms in that zone |
| `adaptive_zoning.regenerate_lovelace` | Rebuild YAML dashboard fragments |
| `adaptive_zoning.set_vent_position` | Manually override a vent position |
| `adaptive_zoning.set_room_active` | Activate/deactivate a room |

## Event Types

Integration fires `adaptive_zoning` bus events:

| Event | Fired when | Data |
|-------|-----------|------|
| `room_active_changed` | Room Active state changes | room_id, state (true/false) |
| `room_set_point_changed` | Room setpoint changes | room_id, new_setpoint |
| `room_comfort_state_changed` | Comfort band state changes | room_id, comfort_state |
| `zone_hvac_mode_changed` | Zone mode changes | zone_id, mode |
| `zone_hvac_action_changed` | Zone runtime action changes | zone_id, action |
| `schedule_block_changed` | Active schedule block changes | zone_id/room_id, block_id |
| `safety_override` | Safety limit triggered (back-pressure, etc.) | zone_id, reason |
| `vent_position_override` | Manual vent command issued | vent_id, position |
| `device_connection_lost` | Sensor/vent offline after grace | room_id, device_id, device_type |

## Configuration Storage

- **Options storage** (`hass.data[DOMAIN][entry_id]`): zone/room/vent definitions, global settings
- **Lovelace storage** (`.storage/lovelace.adaptive_zoning`): dashboard config, strategy meta

On restart or reload, the coordinator re-hydrates from storage.

## Frontend

**Custom Lovelace strategy:** (`frontend/flair_zoning.js` — note: will be renamed during rewrite)
- Provides `custom:adaptive_zoning` strategy type
- Renders views: Home, Schedule, Charts, Settings
- Communicates with backend via WebSocket API

**Custom cards:**
- Zone card (shows thermostat + room list)
- Room card (setpoint, active toggle, vent status)
- Schedule card (time block editor)
- Chart card (runtime history)

**Websocket API:** (`websocket_api.py`) handles real-time updates and user actions.

## Configuration Flow

**Setup flow** (`config_flow.py`):

1. **User step:** Ask which climate entity (thermostat) to control
2. **Zone step:** Define zone name, HVAC mode defaults, schedule
3. **Room step:** Define room (Area, temperature sensor, vents, role)
4. **Vent step:** (Optional) Define each vent: entity, type, role
5. **Summary:** Confirm config and create entry

**Reconfigure flow:** Users can modify zones/rooms/vents after initial setup without re-entering earlier steps.

**Schema validation** (`util/validation.py`): Ensures entity IDs exist, types match, etc.

## Logging & Debugging

- **Logger:** `custom_components.adaptive_zoning`
- **Debug mode:** Enable in HA to see control logic tracing
- **Repair issues:** Integration creates issues for setup problems (missing entities, etc.)

## Testing Strategy

**Unit tests** (future):
- Models (Zone, Room, Vent) — serialization, defaults
- Comfort logic — setpoint evaluation, state transitions
- Config validation — entity existence, type checking

**Integration tests** (manual/HA):
- Setup flow with various entity types
- Vent command sequence under different comfort states
- Fallback behavior when sensors/vents offline
- Event firing on state changes

## Migration from Flair Zoning

This is a rewrite of the earlier "Flair Zoning" integration, with:
- Removed hard Flair dependency
- Generalized entity selection (any climate/cover/sensor)
- Cleaner config flow (no Flair-specific branching)
- Same feature set (zones, rooms, comfort, schedules, events)
- Same frontend/Lovelace experience

**For users upgrading:** Re-add the integration (old data may not migrate automatically); zones/rooms can be reconfigured from the UI in a few minutes.

## Future Enhancements

- Flair adapter: auto-detect Flair vents if Flair integration present
- Ecobee/Nest adapter: simpler setup for those brands
- ML-based comfort: predictive setpoint adjustment
- Multi-stage HVAC: handle staged heating/cooling modes
- Remote access: expose API for dashboards outside HA
