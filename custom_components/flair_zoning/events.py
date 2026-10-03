"""Transition-only ``flair_zoning`` bus event dispatcher (FR-041)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, callback

from .models import ThermostatZone, ZoningRoom

EVENT_FLAIR_ZONING = "flair_zoning"

# FR-041b minimum event subtypes (contracts/bus-events.md).
EVENT_SUBTYPES = (
    "room_active_changed",
    "room_comfort_state_changed",
    "room_set_point_changed",
    "schedule_block_changed",
    "zone_hvac_mode_changed",
    "zone_hvac_action_changed",
    "user_thermostat_override_changed",
    "open_response_changed",
    "override_eco_mode_changed",
    "vent_position_override_changed",
    "sensor_fallback_changed",
    "vent_fallback_changed",
    "device_connection_lost",
    "hvac_clash_changed",
    "safety_override",
    "vent_command_mismatch",
)


def active_on_off(value: bool | str | None) -> str:
    """Normalize active flags to contract ``on`` / ``off`` strings."""
    if isinstance(value, str):
        lowered = value.lower()
        if lowered in ("on", "true", "1", "active"):
            return "on"
        if lowered in ("off", "false", "0", "inactive"):
            return "off"
        return lowered
    return "on" if value else "off"


def room_context(
    room: ZoningRoom, zone: ThermostatZone | None = None
) -> dict[str, Any]:
    """Stable room-scoped fields for bus payloads."""
    ctx: dict[str, Any] = {
        "room_id": room.room_id,
        "zone_id": room.zone_id,
        "area_id": room.area_id,
        "room_name": room.name,
    }
    if zone is not None:
        ctx["zone_name"] = zone.name
    return ctx


def zone_context(zone: ThermostatZone) -> dict[str, Any]:
    """Stable zone-scoped fields for bus payloads."""
    return {
        "zone_id": zone.zone_id,
        "zone_name": zone.name,
    }


class FlairZoningEventDispatcher:
    """Fire ``flair_zoning`` events only when values change (FR-041a)."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize dispatcher."""
        self._hass = hass
        self._last_values: dict[tuple[str, ...], Any] = {}

    @callback
    def fire_if_changed(
        self,
        event_subtype: str,
        key: tuple[str, ...],
        value: Any,
        payload: dict[str, Any],
    ) -> bool:
        """Fire an event when ``value`` differs from the last seen value for ``key``.

        Returns True when an event was fired.
        """
        if self._last_values.get(key) == value:
            return False

        previous = self._last_values.get(key)
        self._last_values[key] = value

        event_data = {
            "event_type": event_subtype,
            **payload,
        }
        if previous is not None and "previous_value" not in event_data:
            event_data["previous_value"] = previous

        self._hass.bus.async_fire(EVENT_FLAIR_ZONING, event_data)
        return True

    @callback
    def reset(self, key: tuple[str, ...] | None = None) -> None:
        """Clear cached values for one key or all keys."""
        if key is None:
            self._last_values.clear()
            return
        self._last_values.pop(key, None)

    @callback
    def fire_room_active_changed(
        self,
        room: ZoningRoom,
        *,
        previous_active: bool,
        zone: ThermostatZone | None = None,
        reason: str | None = None,
    ) -> bool:
        """Emit ``room_active_changed`` with contract field shapes."""
        active_reason = reason
        if active_reason is None and room.active_reason is not None:
            active_reason = str(room.active_reason)
        return self.fire_if_changed(
            "room_active_changed",
            ("room_active", room.room_id),
            room.active,
            {
                **room_context(room, zone),
                "active": active_on_off(room.active),
                "previous_active": active_on_off(previous_active),
                "reason": active_reason,
            },
        )

    @callback
    def fire_room_comfort_state_changed(
        self,
        room: ZoningRoom,
        *,
        comfort_state: str,
        previous_comfort_state: str,
        zone: ThermostatZone | None = None,
    ) -> bool:
        """Emit ``room_comfort_state_changed``."""
        return self.fire_if_changed(
            "room_comfort_state_changed",
            ("room_comfort", room.room_id),
            comfort_state,
            {
                **room_context(room, zone),
                "comfort_state": comfort_state,
                "previous_comfort_state": previous_comfort_state,
            },
        )

    @callback
    def fire_zone_hvac_action_changed(
        self,
        zone: ThermostatZone,
        *,
        action: str,
        previous_action: str,
    ) -> bool:
        """Emit ``zone_hvac_action_changed``."""
        return self.fire_if_changed(
            "zone_hvac_action_changed",
            ("zone_hvac_action", zone.zone_id),
            action,
            {
                **zone_context(zone),
                "action": action,
                "previous_action": previous_action,
            },
        )

    @callback
    def fire_hvac_clash_changed(
        self,
        *,
        active: bool,
        heating_zones: list[str],
        cooling_zones: list[str],
    ) -> bool:
        """Emit ``hvac_clash_changed``."""
        return self.fire_if_changed(
            "hvac_clash_changed",
            ("hvac_clash",),
            active,
            {
                "active": active,
                "heating_zones": list(heating_zones),
                "cooling_zones": list(cooling_zones),
            },
        )

    @callback
    def fire_open_response_changed(
        self,
        room: ZoningRoom,
        *,
        sensor_entity_id: str,
        response: str,
        active: bool,
        zone: ThermostatZone | None = None,
    ) -> bool:
        """Emit ``open_response_changed`` for one window/door sensor."""
        return self.fire_if_changed(
            "open_response_changed",
            ("open_response", room.room_id, sensor_entity_id),
            active,
            {
                **room_context(room, zone),
                "sensor_entity_id": sensor_entity_id,
                "response": response,
                "active": active,
            },
        )
