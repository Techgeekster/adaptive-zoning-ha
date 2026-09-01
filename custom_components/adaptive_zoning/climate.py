"""Climate platform for Flair Zoning room thermostats."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, INTEGRATION_VERSION, SIGNAL_ZONE_HVAC_MODE_CHANGED
from .control.comfort import _read_temperature, apply_user_set_point_change
from .coordinator import FlairZoningCoordinator
from .device_registry import room_climate_unique_id, room_device_info
from .entity import FlairRoomComfortRefreshMixin, FlairZoningCoordinatorEntity, FlairZoningEntityMixin
from .events import FlairZoningEventDispatcher
from .models import HvacMode, ZoningRoom
from .models.room_runtime import RoomRuntimeState
from .util.comfort import effective_comfort_value
from .util.temperature import integration_temperature_unit
from .util.validation import validate_room_comfort_override

_LOGGER = logging.getLogger(__name__)
_SETUP_MARKER = Path(__file__).with_name(".climate_setup")


def room_should_expose_climate(room: ZoningRoom) -> bool:
    """Every configured room gets an owned climate thermostat entity."""
    del room
    return True


def zone_hvac_mode_to_ha_hvac_mode(mode: HvacMode) -> HVACMode:
    """Map zoning zone HVAC mode to HA climate HVACMode for room display."""
    return {
        HvacMode.HEAT: HVACMode.HEAT,
        HvacMode.COOL: HVACMode.COOL,
        HvacMode.HEAT_COOL: HVACMode.HEAT_COOL,
        HvacMode.OFF: HVACMode.OFF,
        HvacMode.FAN: HVACMode.FAN_ONLY,
        HvacMode.ECO: HVACMode.HEAT_COOL,
    }.get(mode, HVACMode.HEAT_COOL)


def _write_setup_marker(lines: list[str]) -> None:
    try:
        _SETUP_MARKER.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        _LOGGER.debug("Could not write climate setup marker")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up room climate entities from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[RoomClimateEntity] = []
    for room_id, room in coordinator.config.rooms.items():
        if not room_should_expose_climate(room):
            continue
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            _LOGGER.warning(
                "Skipping room climate for %s; zone %s is missing",
                room.name,
                room.zone_id,
            )
            continue
        try:
            entities.append(
                RoomClimateEntity(coordinator, entry.entry_id, room_id, room, zone)
            )
        except Exception:  # noqa: BLE001 — one bad room must not drop all thermostats
            _LOGGER.exception(
                "Failed to create room climate for %s (%s)", room.name, room_id
            )
    _LOGGER.warning(
        "Flair Zoning registering %s room climate thermostat(s) (v%s)",
        len(entities),
        INTEGRATION_VERSION,
    )
    _write_setup_marker(
        [
            f"version={INTEGRATION_VERSION}",
            f"created={len(entities)}",
            *[f"room={entity._room_id} id={entity.entity_id}" for entity in entities],
        ]
    )
    async_add_entities(entities, update_before_add=False)


class RoomClimateEntity(
    FlairZoningEntityMixin,
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    ClimateEntity,
):
    """Temperature-only room thermostat for HA climate cards (FR-003e-a)."""

    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_precision = 0.5
    _attr_target_temperature_step = 0.5
    _attr_available = True
    _attr_hvac_mode = HVACMode.HEAT_COOL
    _attr_hvac_modes = [HVACMode.HEAT_COOL]
    _attr_current_temperature: float | None = None
    _attr_target_temperature: float | None = None
    _attr_min_temp = 68.0
    _attr_max_temp = 75.0

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room: ZoningRoom,
        zone,
    ) -> None:
        """Initialize room climate entity."""
        del entry_id
        self._room_id = room_id
        self._zone_id = zone.zone_id
        super().__init__(coordinator)
        self._attr_unique_id = room_climate_unique_id(room)
        self._assign_contract_entity_id("climate", self._attr_unique_id)
        self._attr_name = "Thermostat"
        self._attr_device_info = room_device_info(room, zone)
        self._attr_temperature_unit = integration_temperature_unit(
            coordinator.config.global_options.temperature_unit
        )
        self._sync_from_config()

    @property
    def available(self) -> bool:
        """Keep room thermostats on the dashboard even if a poll fails."""
        return True

    def _sync_from_config(self) -> None:
        """Copy live room/zone values into HA 2026 cached climate attributes."""
        self._attr_available = True
        try:
            room = self.coordinator.config.rooms.get(self._room_id)
            zone = self.coordinator.config.zones.get(self._zone_id)
            mode = (
                zone_hvac_mode_to_ha_hvac_mode(zone.hvac_mode)
                if zone is not None
                else HVACMode.HEAT_COOL
            )
            self._attr_hvac_mode = mode
            self._attr_hvac_modes = [mode]
            if room is None:
                return
            hass = self.hass or getattr(self.coordinator, "hass", None)
            if hass is not None:
                self._attr_current_temperature = _read_temperature(
                    hass,
                    room.temperature_entity_id,
                    self.coordinator.config.global_options,
                )
            self._attr_target_temperature = effective_comfort_value(
                room,
                self.coordinator.config.global_options,
                "set_point",
                zone=zone,
            )
            self._attr_min_temp = effective_comfort_value(
                room,
                self.coordinator.config.global_options,
                "min",
                zone=zone,
            )
            self._attr_max_temp = effective_comfort_value(
                room,
                self.coordinator.config.global_options,
                "max",
                zone=zone,
            )
        except Exception:  # noqa: BLE001 — never fail entity add/write
            _LOGGER.exception(
                "Room climate sync failed for %s", self._room_id
            )
            if getattr(self, "_attr_hvac_mode", None) is None:
                self._attr_hvac_mode = HVACMode.HEAT_COOL
                self._attr_hvac_modes = [HVACMode.HEAT_COOL]

    async def async_added_to_hass(self) -> None:
        """Subscribe for zone-mode changes, then publish cached climate attrs."""
        await super().async_added_to_hass()
        self._sync_from_config()

        @callback
        def _on_zone_hvac_mode_changed(changed_zone_id: str) -> None:
            if changed_zone_id == self._zone_id:
                self._sync_from_config()
                self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_ZONE_HVAC_MODE_CHANGED,
                _on_zone_hvac_mode_changed,
            )
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Refresh cached climate values whenever the coordinator ticks."""
        self._sync_from_config()
        super()._handle_coordinator_update()

    @callback
    def async_write_ha_state(self) -> None:
        """Refresh cached attrs immediately before every HA state write."""
        self._sync_from_config()
        super().async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """HVAC mode follows the zone; ignore mode changes from the room card."""
        del hvac_mode
        self._sync_from_config()
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs: object) -> None:
        """Persist target as a user set-point change (FR-014)."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        value = float(temperature)
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(self._zone_id)
        global_options = self.coordinator.config.global_options
        comfort_errors = validate_room_comfort_override(
            room,
            global_options,
            "set_point",
            value,
            zone=zone,
        )
        if comfort_errors:
            raise HomeAssistantError("Set-point must be between min and max.")
        previous = effective_comfort_value(
            room, global_options, "set_point", zone=zone
        )
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        apply_user_set_point_change(
            room, runtime, value, coordinator=self.coordinator
        )
        events: FlairZoningEventDispatcher = self.coordinator.events
        events.fire_if_changed(
            "room_set_point_changed",
            ("room_set_point", self._room_id),
            value,
            {
                "room_id": self._room_id,
                "source": "user",
                "set_point": value,
                "previous_set_point": previous,
            },
        )
        events.fire_if_changed(
            "room_active_changed",
            ("room_active", self._room_id),
            True,
            {
                "room_id": self._room_id,
                "zone_id": room.zone_id,
                "area_id": room.area_id,
                "active": True,
                "reason": str(room.active_reason),
            },
        )
        await self.coordinator.async_save_config(room_id=self._room_id)
        self._sync_from_config()
