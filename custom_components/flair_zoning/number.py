"""Number platform for Flair Vent Zoning."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .control.comfort import apply_user_set_point_change
from .coordinator import FlairZoningCoordinator
from .device_registry import (
    room_device_info,
    room_number_unique_id,
    zone_device_info,
    zone_number_unique_id,
)
from .entity import (
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    FlairZoningEntityMixin,
)
from .entity_names import room_number_display_name, zone_number_display_name
from .events import FlairZoningEventDispatcher
from .models import InheritTriState
from .models.room_runtime import RoomRuntimeState
from .util.comfort import (
    apply_threshold_number_change,
    effective_comfort_value,
    effective_inactive_set_point_threshold,
    effective_set_point_threshold,
    set_comfort_override,
)
from .util.inherit import effective_zone_float, is_inherit
from .util.temperature import integration_temperature_unit
from .util.validation import validate_room_comfort_override

THRESHOLD_NUMBER_FIELD = "set_point_threshold_custom"
INACTIVE_THRESHOLD_NUMBER_FIELD = "inactive_set_point_threshold_custom"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[NumberEntity] = []
    for zone_id, zone in coordinator.config.zones.items():
        entities.append(
            ZoneRestrictionRatioNumber(coordinator, entry.entry_id, zone_id, zone)
        )
        entities.append(ZoneThresholdNumber(coordinator, entry.entry_id, zone_id, zone))
        entities.append(
            ZoneThresholdNumber(
                coordinator, entry.entry_id, zone_id, zone, inactive=True
            )
        )
        entities.append(
            ZoneEcoAdjustmentPeriodNumber(coordinator, entry.entry_id, zone_id, zone)
        )
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        entities.extend(
            [
                RoomTargetNumber(
                    coordinator, entry.entry_id, room_id, room, zone, "set_point"
                ),
                RoomTargetNumber(
                    coordinator, entry.entry_id, room_id, room, zone, "min"
                ),
                RoomTargetNumber(
                    coordinator, entry.entry_id, room_id, room, zone, "max"
                ),
                RoomThresholdNumber(coordinator, entry.entry_id, room_id, room, zone),
                RoomThresholdNumber(
                    coordinator, entry.entry_id, room_id, room, zone, inactive=True
                ),
            ]
        )
    async_add_entities(entities)


class ZoneRestrictionRatioNumber(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, NumberEntity
):
    """Zone max restriction ratio when not inheriting global."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0.20
    _attr_native_max_value = 0.50
    _attr_native_step = 0.01
    _attr_available = True

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_number_unique_id(zone, "max_restriction_ratio")
        self._assign_contract_entity_id("number", self._attr_unique_id)
        self._attr_name = zone_number_display_name("max_restriction_ratio")
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def available(self) -> bool:
        """Always show the effective ratio; editing applies or clears an override."""
        return True

    @property
    def native_value(self) -> float:
        zone = self.coordinator.config.zones[self._zone_id]
        value = effective_zone_float(
            zone,
            self.coordinator.config.global_options,
            "max_restriction_ratio",
            "max_restriction_ratio",
        )
        self._attr_native_value = value
        self._attr_available = True
        return value

    async def async_set_native_value(self, value: float) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        parent = float(self.coordinator.config.global_options.max_restriction_ratio)
        if abs(float(value) - parent) < 1e-9:
            zone.inheritable_overrides.max_restriction_ratio = InheritTriState.INHERIT
            zone.inheritable_overrides.max_restriction_ratio_risk_acked = False
        else:
            if not zone.inheritable_overrides.max_restriction_ratio_risk_acked:
                raise HomeAssistantError(
                    "Acknowledge restriction ratio risk before changing max restriction ratio."
                )
            zone.inheritable_overrides.max_restriction_ratio = float(value)
        await self.coordinator.async_save_config()


class ZoneThresholdNumber(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, NumberEntity
):
    """Zone set-point threshold. Always editable; inherit until the value changes."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0.1
    _attr_native_max_value = 10.0
    _attr_native_step = 0.1
    _attr_available = True

    def __init__(
        self, coordinator, entry_id, zone_id, zone, *, inactive: bool = False
    ) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._inactive = inactive
        self._field = (
            "inactive_set_point_threshold" if inactive else "set_point_threshold"
        )
        self._attr_unique_id = zone_number_unique_id(zone, self._field)
        self._assign_contract_entity_id("number", self._attr_unique_id)
        self._attr_name = zone_number_display_name(self._field)
        self._attr_device_info = zone_device_info(zone, entry_id)
        self._attr_native_unit_of_measurement = integration_temperature_unit(
            coordinator.config.global_options.temperature_unit
        )
        self._attr_available = True

    @property
    def available(self) -> bool:
        """Always allow editing; saving a different value applies an override."""
        return True

    @property
    def native_value(self) -> float:
        zone = self.coordinator.config.zones[self._zone_id]
        value = effective_zone_float(
            zone,
            self.coordinator.config.global_options,
            self._field,
            self._field,
        )
        self._attr_native_value = value
        self._attr_available = True
        return value

    async def async_set_native_value(self, value: float) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        parent = float(getattr(self.coordinator.config.global_options, self._field))
        if abs(float(value) - parent) < 1e-9:
            setattr(
                zone.inheritable_overrides,
                self._field,
                InheritTriState.INHERIT,
            )
        else:
            setattr(zone.inheritable_overrides, self._field, float(value))
        await self.coordinator.async_save_config()


class ZoneEcoAdjustmentPeriodNumber(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, NumberEntity
):
    """Minutes of Eco fan equalization before heat/cool escalate (zone→global)."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 5.0
    _attr_native_max_value = 1440.0
    _attr_native_step = 5.0
    _attr_native_unit_of_measurement = "min"
    _attr_available = True

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_number_unique_id(
            zone, "eco_adjustment_period_minutes"
        )
        self._assign_contract_entity_id("number", self._attr_unique_id)
        self._attr_name = zone_number_display_name("eco_adjustment_period_minutes")
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def native_value(self) -> float:
        zone = self.coordinator.config.zones[self._zone_id]
        value = effective_zone_float(
            zone,
            self.coordinator.config.global_options,
            "eco_adjustment_period_minutes",
            "eco_adjustment_period_minutes",
        )
        self._attr_native_value = value
        return value

    async def async_set_native_value(self, value: float) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        parent = float(
            self.coordinator.config.global_options.eco_adjustment_period_minutes
        )
        if abs(float(value) - parent) < 1e-9:
            zone.inheritable_overrides.eco_adjustment_period_minutes = (
                InheritTriState.INHERIT
            )
        else:
            zone.inheritable_overrides.eco_adjustment_period_minutes = float(value)
        await self.coordinator.async_save_config()


class RoomTargetNumber(
    FlairZoningEntityMixin,
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    NumberEntity,
):
    """Room set-point, min, or max number entity."""

    _attr_mode = NumberMode.BOX
    _attr_native_step = 0.5
    _attr_native_min_value = 32.0
    _attr_native_max_value = 100.0

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        field: str,
    ) -> None:
        """Initialize room target number."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._zone_id = zone.zone_id
        self._field = field
        self._attr_unique_id = room_number_unique_id(room, field)
        self._assign_contract_entity_id("number", self._attr_unique_id)
        self._attr_name = room_number_display_name(field)
        self._attr_device_info = room_device_info(room, zone)
        unit = integration_temperature_unit(
            coordinator.config.global_options.temperature_unit
        )
        self._attr_native_unit_of_measurement = unit
        if str(unit).upper().endswith("C"):
            self._attr_native_min_value = 0.0
            self._attr_native_max_value = 40.0

    @property
    def native_value(self) -> float:
        """Return effective target value (room → zone → global)."""
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(self._zone_id)
        return effective_comfort_value(
            room,
            self.coordinator.config.global_options,
            self._field,
            zone=zone,
        )

    async def async_set_native_value(self, value: float) -> None:
        """Persist a custom room override for this comfort target."""
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(self._zone_id)
        global_options = self.coordinator.config.global_options
        comfort_errors = validate_room_comfort_override(
            room,
            global_options,
            self._field,
            float(value),
            zone=zone,
        )
        if comfort_errors:
            raise HomeAssistantError("Set-point must be between min and max.")
        previous = effective_comfort_value(room, global_options, self._field, zone=zone)
        if self._field == "set_point":
            runtime = self.coordinator.room_runtime.setdefault(
                self._room_id, RoomRuntimeState()
            )
            apply_user_set_point_change(
                room, runtime, float(value), coordinator=self.coordinator
            )
            events: FlairZoningEventDispatcher = self.coordinator.events
            events.fire_if_changed(
                "room_set_point_changed",
                ("room_set_point", self._room_id),
                float(value),
                {
                    "room_id": self._room_id,
                    "source": "user",
                    "set_point": float(value),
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
        if self._field == "set_point":
            runtime = self.coordinator.room_runtime.setdefault(
                self._room_id, RoomRuntimeState()
            )
            apply_user_set_point_change(
                room, runtime, float(value), coordinator=self.coordinator
            )
            events: FlairZoningEventDispatcher = self.coordinator.events
            events.fire_if_changed(
                "room_set_point_changed",
                ("room_set_point", self._room_id),
                float(value),
                {
                    "room_id": self._room_id,
                    "source": "user",
                    "set_point": float(value),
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
        else:
            set_comfort_override(room, self._field, float(value))
            runtime = self.coordinator.room_runtime.setdefault(
                self._room_id, RoomRuntimeState()
            )
            runtime.schedule_override_active = True
            from .control.eco_mode import sync_persisted_room_runtime

            sync_persisted_room_runtime(room, runtime)
        if self._field == "set_point" and zone is not None:
            from .control.thermostat_sync import resume_zone_from_scheduled_off

            await resume_zone_from_scheduled_off(self.coordinator, zone)
        await self.coordinator.async_save_config(room_id=self._room_id)


class RoomThresholdNumber(
    FlairZoningEntityMixin,
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    NumberEntity,
):
    """Room set-point threshold. Always editable; inherit until the value changes."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0.1
    _attr_native_max_value = 10.0
    _attr_native_step = 0.1
    _attr_available = True

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        *,
        inactive: bool = False,
    ) -> None:
        """Initialize room threshold number."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._zone_id = zone.zone_id
        self._inactive = inactive
        self._number_field = (
            INACTIVE_THRESHOLD_NUMBER_FIELD if inactive else THRESHOLD_NUMBER_FIELD
        )
        self._attr_unique_id = room_number_unique_id(room, self._number_field)
        self._assign_contract_entity_id("number", self._attr_unique_id)
        self._attr_name = room_number_display_name(self._number_field)
        self._attr_device_info = room_device_info(room, zone)
        self._attr_native_unit_of_measurement = integration_temperature_unit(
            coordinator.config.global_options.temperature_unit
        )
        self._attr_available = True
        self._attr_native_value = self._effective_value()

    def _effective_value(self) -> float:
        room = self.coordinator.config.rooms.get(self._room_id)
        global_options = self.coordinator.config.global_options
        if room is None:
            field = (
                "inactive_set_point_threshold"
                if self._inactive
                else "set_point_threshold"
            )
            return float(getattr(global_options, field))
        zone = self.coordinator.config.zones.get(self._zone_id)
        effective = (
            effective_inactive_set_point_threshold
            if self._inactive
            else effective_set_point_threshold
        )
        return float(effective(room, global_options, zone=zone))

    @property
    def available(self) -> bool:
        """Never disable this control; inherit is shown as the effective value."""
        return True

    @property
    def native_value(self) -> float:
        """Return effective threshold (room → zone → global)."""
        value = self._effective_value()
        self._attr_native_value = value
        self._attr_available = True
        return value

    async def async_set_native_value(self, value: float) -> None:
        """Keep inherit when unchanged; override when the number moves."""
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(self._zone_id)
        apply_threshold_number_change(
            room,
            self.coordinator.config.global_options,
            float(value),
            zone=zone,
            inactive=self._inactive,
        )
        await self.coordinator.async_save_config(room_id=self._room_id)
