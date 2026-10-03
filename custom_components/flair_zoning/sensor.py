"""Sensor platform for Flair Vent Zoning."""

from __future__ import annotations

import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import (
    AddEntitiesCallback,
    async_get_platforms,
)

from .const import DOMAIN
from .coordinator import FlairZoningCoordinator
from .device_registry import (
    room_device_info,
    room_entity_object_id,
    zone_device_info,
    zone_hvac_action_unique_id,
    zone_runtime_unique_id,
    zone_status_unique_id,
)
from .control.runtime_tracker import RUNTIME_SENSOR_MODES
from .entity import (
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    FlairZoningEntityMixin,
)
from .models import ThermostatZone, VentZoningType
from .storage import ensure_zone_records
from .util.temperature import integration_temperature_unit, normalize_temperature
from .util.room_status import build_room_status
from .models.room_runtime import RoomRuntimeState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from datetime import datetime, timedelta


_LOGGER = logging.getLogger(__name__)


def build_zone_status_sensors(
    coordinator: FlairZoningCoordinator,
    entry_id: str,
) -> list[ZoneStatusSensor | ZoneHvacActionSensor | ZoneRuntimeSensor]:
    """Build zone status, HVAC action, and runtime sensors for every zone."""
    sensors: list[ZoneStatusSensor | ZoneHvacActionSensor | ZoneRuntimeSensor] = []
    for zone_id, zone in coordinator.config.zones.items():
        sensors.append(ZoneStatusSensor(coordinator, entry_id, zone_id, zone))
        sensors.append(ZoneHvacActionSensor(coordinator, entry_id, zone_id, zone))
        for mode in RUNTIME_SENSOR_MODES:
            sensors.append(
                ZoneRuntimeSensor(coordinator, entry_id, zone_id, zone, mode)
            )
    return sensors


def _zone_sensor_unique_ids(zone: ThermostatZone) -> tuple[str, ...]:
    return (
        zone_status_unique_id(zone),
        zone_hvac_action_unique_id(zone),
        *(zone_runtime_unique_id(zone, mode) for mode in RUNTIME_SENSOR_MODES),
    )


def clear_zone_status_registration_blockers(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: FlairZoningCoordinator,
) -> None:
    """Remove orphan states/registry rows that block zone status registration.

    Home Assistant refuses to add an entity when the target ``entity_id`` already
    has a live state that is not marked ``restored``. That can happen after a
    partial install or registry migration left a row without a platform entity.
    """
    registry = er.async_get(hass)
    for zone in coordinator.config.zones.values():
        for unique_id in _zone_sensor_unique_ids(zone):
            expected_entity_id = f"sensor.{unique_id}"
            registered_entity_id = registry.async_get_entity_id(
                "sensor", DOMAIN, unique_id
            )

            if registered_entity_id:
                reg_entity = registry.entities.get(registered_entity_id)
                if reg_entity and reg_entity.config_entry_id not in (
                    None,
                    entry.entry_id,
                ):
                    _LOGGER.warning(
                        "Removing stale zone sensor registry row %s (old entry %s)",
                        registered_entity_id,
                        reg_entity.config_entry_id,
                    )
                    registry.async_remove(registered_entity_id)
                    registered_entity_id = None
                elif reg_entity and registered_entity_id != expected_entity_id:
                    _LOGGER.warning(
                        "Removing mis-registered zone sensor row %s (expected %s)",
                        registered_entity_id,
                        expected_entity_id,
                    )
                    registry.async_remove(registered_entity_id)
                    registered_entity_id = None
                elif (
                    reg_entity
                    and reg_entity.config_entry_id == entry.entry_id
                    and registered_entity_id
                    not in hass.states.async_entity_ids("sensor")
                ):
                    _LOGGER.warning(
                        "Removing broken zone sensor registry row %s so it can be recreated",
                        registered_entity_id,
                    )
                    registry.async_remove(registered_entity_id)
                    registered_entity_id = None

            for entity_id in {expected_entity_id, registered_entity_id} - {None}:
                state = hass.states.get(entity_id)
                if state is None or ATTR_RESTORED in state.attributes:
                    continue
                _LOGGER.warning(
                    "Removing orphan state %s blocking zone sensor registration",
                    entity_id,
                )
                hass.states.async_remove(entity_id)


async def async_ensure_zone_status_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: FlairZoningCoordinator,
) -> None:
    """Register any missing zone status sensors after platform setup."""
    if ensure_zone_records(coordinator.config, entry):
        await coordinator.storage.async_save(coordinator.config)
        _LOGGER.warning("Repaired missing thermostat zone records before sensor ensure")

    if not coordinator.config.zones:
        _LOGGER.error(
            "No thermostat zones in config; zone status sensors cannot be created"
        )
        return

    clear_zone_status_registration_blockers(hass, entry, coordinator)

    registry = er.async_get(hass)
    missing = [
        sensor
        for sensor in build_zone_status_sensors(coordinator, entry.entry_id)
        if registry.async_get_entity_id("sensor", DOMAIN, sensor.unique_id) is None
    ]
    if not missing:
        return

    platform = _get_sensor_platform(hass, entry)
    if platform is None:
        _LOGGER.error(
            "Zone status sensors missing but sensor platform is unavailable (zones=%s)",
            ", ".join(zone.name for zone in coordinator.config.zones.values()),
        )
        return

    _LOGGER.warning(
        "Late-registering %d zone status sensor(s): %s",
        len(missing),
        ", ".join(sensor.name or sensor.unique_id for sensor in missing),
    )
    await platform.async_add_entities(missing)


def _get_sensor_platform(hass: HomeAssistant, entry: ConfigEntry):
    """Return this integration's sensor entity platform for the config entry."""
    for platform in async_get_platforms(hass, "sensor"):
        if platform.platform_name == DOMAIN and platform.config_entry == entry:
            return platform
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    if ensure_zone_records(coordinator.config, entry):
        await coordinator.storage.async_save(coordinator.config)
        _LOGGER.warning("Repaired missing thermostat zone records before sensor setup")

    clear_zone_status_registration_blockers(hass, entry, coordinator)

    if not coordinator.config.zones:
        _LOGGER.error(
            "No thermostat zones in config; zone status sensors cannot be created"
        )
        return

    entities = build_zone_status_sensors(coordinator, entry.entry_id)
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        entities.extend(
            [
                RoomActiveReasonSensor(
                    coordinator, entry.entry_id, room_id, room, zone
                ),
                RoomComfortStateSensor(
                    coordinator, entry.entry_id, room_id, room, zone
                ),
                RoomTemperatureSensor(coordinator, entry.entry_id, room_id, room, zone),
                RoomStatusSensor(coordinator, entry.entry_id, room_id, room, zone),
                RoomHoldingUntilSensor(
                    coordinator, entry.entry_id, room_id, room, zone
                ),
            ]
        )
    if entities:
        _LOGGER.info(
            "Registering zone status sensors: %s",
            ", ".join(zone.name for zone in coordinator.config.zones.values()),
        )
    async_add_entities(entities)


class RoomActiveReasonSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Why a room is currently Active."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        """Initialize active-reason sensor."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "active_reason")
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Active reason"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def native_value(self) -> str | None:
        """Return active reason or None when inactive."""
        room = self.coordinator.config.rooms[self._room_id]
        if not room.active:
            return None
        return str(room.active_reason) if room.active_reason else None


class RoomComfortStateSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Room comfort relative to set-point band."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        """Initialize comfort-state sensor."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "comfort_state")
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Comfort state"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def native_value(self) -> str:
        """Return comfort state string."""
        return str(self.coordinator.config.rooms[self._room_id].comfort_state)


class RoomTemperatureSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Mirrored room temperature converted to the integration unit."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        """Initialize mirrored temperature sensor."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "temperature")
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Temperature"
        self._attr_device_info = room_device_info(room, zone)
        self._attr_native_unit_of_measurement = integration_temperature_unit(
            coordinator.config.global_options.temperature_unit
        )

    @property
    def available(self) -> bool:
        """Unavailable when no temperature source is configured."""
        room = self.coordinator.config.rooms[self._room_id]
        return bool(room.temperature_entity_id)

    @property
    def native_value(self) -> float | None:
        """Return mirrored temperature in the integration unit."""
        room = self.coordinator.config.rooms[self._room_id]
        entity_id = room.temperature_entity_id
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            value = float(state.state)
        except (TypeError, ValueError):
            return None
        unit = state.attributes.get("unit_of_measurement") or (
            self.coordinator.config.global_options.temperature_unit
        )
        return normalize_temperature(
            value,
            str(unit),
            self.coordinator.config.global_options.temperature_unit,
        )


class RoomStatusSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Room status summary (FR-027): short state + rollup attributes."""

    _attr_icon = "mdi:home-analytics"

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        """Initialize room status sensor."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "status")
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Status"
        self._attr_device_info = room_device_info(room, zone)

    def _status_summary(self) -> dict:
        """Build FR-027 room status dict."""
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(room.zone_id)
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        reported: dict[str, str | None] = {}
        for vent in room.vents:
            if vent.vent_zoning_type != VentZoningType.SMART or not vent.entity_id:
                reported[vent.entity_id] = (
                    str(vent.position) if vent.entity_id else None
                )
                continue
            position = self.coordinator.bridge.read_cover_reported_position(
                vent.entity_id
            )
            reported[vent.entity_id] = str(position) if position else None
        pressure_hits = {
            item.get("vent_entity_id")
            for item in self.coordinator.pressure_safety.get("triggered", [])
        }
        summary = build_room_status(
            room,
            self.coordinator.config.global_options,
            runtime,
            reported_positions=reported,
            zone=zone,
        )
        summary["duct_pressure_safety"] = any(
            vent.entity_id in pressure_hits for vent in room.vents if vent.entity_id
        )
        return summary

    @property
    def native_value(self) -> str:
        """Return comfort_state as a short state (under 255 chars)."""
        return str(self.coordinator.config.rooms[self._room_id].comfort_state)

    @property
    def extra_state_attributes(self) -> dict:
        """Return FR-027 rollup as attributes."""
        return self._status_summary()


class RoomHoldingUntilSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Human-readable 'Holding until …' for manual overrides / schedule holds."""

    _attr_icon = "mdi:timer-sand"

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "holding_until")
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Holding until"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def native_value(self) -> str | None:
        """Return a short holding description or None when not holding."""
        from .models.enums import ActiveReason
        from .control.schedule_engine import (
            evaluate_schedule,
            _room_schedule_blocks,
        )

        room = self.coordinator.config.rooms.get(self._room_id)
        if room is None:
            return None
        if room.active_reason not in (
            ActiveReason.MANUAL_OVERRIDE,
            ActiveReason.USER_SET_POINT_CHANGE,
        ):
            return None

        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        from .control.schedule_engine import _ensure_hold_clock_from_store

        _ensure_hold_clock_from_store(room, runtime)
        now = datetime.now().astimezone()
        timeout_hours = (
            self.coordinator.config.global_options.manual_override_timeout_hours
        )
        candidates: list[datetime] = []

        # Timeout expiry
        if runtime.manual_override_at is not None:
            expiry = runtime.manual_override_at + timedelta(hours=timeout_hours)
            candidates.append(expiry)

        # Next schedule block change
        blocks = _room_schedule_blocks(self.coordinator, room.schedule_id)
        if blocks:
            result = evaluate_schedule(blocks, now)
            if result.next_change is not None:
                candidates.append(result.next_change)

        if not candidates:
            return None

        soonest = min(candidates)
        if soonest <= now:
            return None
        return soonest.strftime("%I:%M %p").lstrip("0")

    @property
    def extra_state_attributes(self) -> dict:
        from .models.enums import ActiveReason

        room = self.coordinator.config.rooms.get(self._room_id)
        if room is None or room.active_reason not in (
            ActiveReason.MANUAL_OVERRIDE,
            ActiveReason.USER_SET_POINT_CHANGE,
        ):
            return {}
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        from .control.schedule_engine import _ensure_hold_clock_from_store

        _ensure_hold_clock_from_store(room, runtime)
        return {
            "override_active": True,
            "active_reason": str(room.active_reason),
            "override_since": (
                runtime.manual_override_at.isoformat()
                if runtime.manual_override_at is not None
                else room.runtime_state.active_hold_at
            ),
        }


class ZoneHvacActionSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Observed HVAC action from the zone's linked thermostat (Recorder)."""

    _attr_icon = "mdi:hvac"

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        zone_id: str,
        zone: ThermostatZone,
    ) -> None:
        """Initialize zone HVAC action sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_hvac_action_unique_id(zone)
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "HVAC action"
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def native_value(self) -> str:
        """Return the linked thermostat action (heating/cooling/idle/...)."""
        return str(
            self.coordinator.config.zones[self._zone_id].runtime_state.hvac_action
        )


class ZoneRuntimeSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Cumulative HVAC runtime hours per mode (Recorder total_increasing)."""

    _attr_icon = "mdi:timer-outline"
    _attr_native_unit_of_measurement = "h"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        zone_id: str,
        zone: ThermostatZone,
        mode: str,
    ) -> None:
        """Initialize a zone runtime aggregate sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._mode = mode
        self._hours_field = f"runtime_{mode}_hours"
        self._attr_unique_id = zone_runtime_unique_id(zone, mode)
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = f"Runtime {mode.title()}"
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def native_value(self) -> float:
        """Return cumulative hours spent in this HVAC action."""
        return float(
            getattr(
                self.coordinator.config.zones[self._zone_id].runtime_state,
                self._hours_field,
                0.0,
            )
        )


class ZoneStatusSensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SensorEntity
):
    """Zone status summary: short state + rollup attributes."""

    _attr_icon = "mdi:home-thermometer"

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        zone_id: str,
        zone: ThermostatZone,
    ) -> None:
        """Initialize zone status sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._zone = zone
        self._attr_unique_id = zone_status_unique_id(zone)
        self._assign_contract_entity_id("sensor", self._attr_unique_id)
        self._attr_name = "Status"
        self._attr_device_info = zone_device_info(zone, entry_id)

    def _status_summary(self) -> dict:
        """Build zone status attribute dict."""
        zone = self.coordinator.config.zones[self._zone_id]
        room_count = sum(
            1
            for room in self.coordinator.config.rooms.values()
            if room.zone_id == zone.zone_id
        )
        summary = {
            "zone_id": zone.zone_id,
            "name": zone.name,
            "climate_entity_id": zone.climate_entity_id,
            "hvac_mode": str(zone.hvac_mode),
            "hvac_action": str(zone.runtime_state.hvac_action),
            "total_vent_count": zone.total_vent_count,
            "room_count": room_count,
            "manual_mode_ok": self.coordinator.manual_mode_ok,
            "demand_call_active": zone.runtime_state.demand_call_active,
            "runtime_heating_hours": zone.runtime_state.runtime_heating_hours,
            "runtime_cooling_hours": zone.runtime_state.runtime_cooling_hours,
            "runtime_fan_hours": zone.runtime_state.runtime_fan_hours,
            "runtime_eco_hours": zone.runtime_state.runtime_eco_hours,
            "runtime_idle_hours": zone.runtime_state.runtime_idle_hours,
        }
        from .util.inherit import (
            effective_zone_max_restriction_ratio,
            is_inherit,
        )

        ratio = effective_zone_max_restriction_ratio(
            zone, self.coordinator.config.global_options
        )
        summary["max_restriction_ratio"] = ratio
        summary["max_restriction_ratio_source"] = (
            "inherit"
            if is_inherit(zone.inheritable_overrides.max_restriction_ratio)
            else "override"
        )
        summary["restriction_ratio_above_default"] = ratio > (1.0 / 3.0) + 1e-9
        restriction = self.coordinator.zone_restrictions.get(self._zone_id)
        if restriction:
            summary["restriction"] = restriction
        pipeline_error = getattr(self.coordinator, "_last_pipeline_error", None)
        if pipeline_error:
            summary["pipeline_error"] = pipeline_error
        return summary

    @property
    def native_value(self) -> str:
        """Return HVAC mode as a short state (under 255 chars)."""
        return str(self.coordinator.config.zones[self._zone_id].hvac_mode)

    @property
    def extra_state_attributes(self) -> dict:
        """Return zone rollup as attributes."""
        return self._status_summary()
