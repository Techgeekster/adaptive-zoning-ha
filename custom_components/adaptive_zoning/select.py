"""Select platform for Flair Vent Zoning."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import FlairZoningCoordinator
from .control.vent_override import (
    clear_pending_vent_write,
    mark_pending_vent_write,
    set_vent_position_override,
)
from .device_registry import (
    manual_vent_position_unique_id,
    room_device_info,
    room_select_unique_id,
    smart_vent_obstructed_unique_id,
    smart_vent_position_override_unique_id,
    window_door_sensor_open_response_unique_id,
    zone_device_info,
    zone_select_unique_id,
)
from .util.sensors import room_uses_custom_entry_entities
from .entity import FlairRoomComfortRefreshMixin, FlairZoningCoordinatorEntity, FlairZoningEntityMixin
from .entity_names import room_select_display_name, zone_select_display_name
from .events import FlairZoningEventDispatcher
from .models import HvacMode, InheritTriState, OpenResponse, SuspendZoneThermostatMode, VentPosition, VentZoningType
from .models.room_runtime import RoomRuntimeState
from .util.inherit import is_inherit
from .util.comfort import (
    apply_comfort_source_option,
    apply_threshold_source_option,
    comfort_override_is_custom,
)
from .util.select_labels import (
    COMFORT_SOURCE_FIELD_MAP,
    normalize_room_inherit_select_option,
    room_inherit_select_labels,
    room_inherit_select_options,
)

INHERIT_SELECTS: dict[str, list[str]] = {
    "set_point_source": ["inherit", "custom"],
    "min_source": ["inherit", "custom"],
    "max_source": ["inherit", "custom"],
    "sensor_fallback": [s.value for s in InheritTriState],
    "vent_fallback": [s.value for s in InheritTriState],
    "open_response": ["inherit", *[r.value for r in OpenResponse]],
    "set_point_threshold": ["inherit", "custom"],
    "inactive_set_point_threshold": ["inherit", "custom"],
    "motion_timeout": ["inherit", "15", "30", "45", "60", "90", "120"],
    "motion_entity_source": ["inherit", "custom"],
    "entry_entity_source": ["inherit", "custom"],
}

ZONE_INHERIT_SELECTS: dict[str, list[str]] = {
    "max_restriction_ratio_source": ["inherit", "custom"],
    "set_point_threshold_source": ["inherit", "custom"],
    "inactive_set_point_threshold_source": ["inherit", "custom"],
    "eco_adjustment_period_minutes_source": ["inherit", "custom"],
    "sensor_fallback": [s.value for s in InheritTriState],
    "vent_fallback": [s.value for s in InheritTriState],
    "open_response": ["inherit", *[r.value for r in OpenResponse]],
    "motion_entity_source": ["inherit", "custom"],
    "entry_entity_source": ["inherit", "custom"],
}

ZONE_HVAC_MODE_LABELS = {
    HvacMode.HEAT: "Heat",
    HvacMode.COOL: "Cool",
    HvacMode.HEAT_COOL: "Heat/Cool",
    HvacMode.FAN: "Fan",
    HvacMode.OFF: "Off",
    HvacMode.ECO: "Eco",
}
ZONE_HVAC_MODE_OPTIONS = list(ZONE_HVAC_MODE_LABELS.values())
ZONE_HVAC_MODE_BY_LABEL = {label: mode for mode, label in ZONE_HVAC_MODE_LABELS.items()}

MANUAL_VENT_POSITION_LABELS = {
    VentPosition.OPEN: "Open",
    VentPosition.HALF: "Half",
    VentPosition.CLOSED: "Closed",
    VentPosition.OBSTRUCTED: "Obstructed",
}
MANUAL_VENT_POSITION_OPTIONS = list(MANUAL_VENT_POSITION_LABELS.values())

SUSPEND_ZONE_MODE_LABELS = {
    SuspendZoneThermostatMode.OFF: "Off",
    SuspendZoneThermostatMode.FAN: "Fan",
}
SUSPEND_ZONE_MODE_OPTIONS = list(SUSPEND_ZONE_MODE_LABELS.values())
SUSPEND_ZONE_MODE_BY_LABEL = {
    label: mode for mode, label in SUSPEND_ZONE_MODE_LABELS.items()
}

SENSOR_OPEN_RESPONSE_LABELS = {
    "inherit_room": "Inherit room",
    OpenResponse.NONE: "None",
    OpenResponse.SUSPEND_ZONE: "Suspend zone",
    OpenResponse.SUSPEND_ROOM: "Suspend room",
    OpenResponse.FAN_ONLY: "Fan only",
}
SENSOR_OPEN_RESPONSE_OPTIONS = list(SENSOR_OPEN_RESPONSE_LABELS.values())
SENSOR_OPEN_RESPONSE_BY_LABEL = {
    label: key for key, label in SENSOR_OPEN_RESPONSE_LABELS.items()
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up select entities from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SelectEntity] = []
    for zone_id, zone in coordinator.config.zones.items():
        entities.append(
            ZoneHvacModeSelect(coordinator, entry.entry_id, zone_id, zone)
        )
        entities.append(
            ZoneFanModeSelect(coordinator, entry.entry_id, zone_id, zone)
        )
        for field in ZONE_INHERIT_SELECTS:
            entities.append(
                ZoneInheritSelect(
                    coordinator, entry.entry_id, zone_id, zone, field
                )
            )
        entities.append(
            ZoneSuspendZoneThermostatModeSelect(
                coordinator, entry.entry_id, zone_id, zone
            )
        )
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        for field in INHERIT_SELECTS:
            entities.append(
                RoomInheritSelect(
                    coordinator, entry.entry_id, room_id, room, zone, field
                )
            )
        for vent_index, vent in enumerate(room.vents):
            if vent.vent_zoning_type == VentZoningType.MANUAL:
                entities.append(
                    ManualVentPositionSelect(
                        coordinator,
                        entry.entry_id,
                        room_id,
                        room,
                        zone,
                        vent_index,
                        vent,
                    )
                )
            elif vent.vent_zoning_type == VentZoningType.SMART and vent.entity_id:
                entities.append(
                    SmartVentObstructedSelect(
                        coordinator,
                        entry.entry_id,
                        room_id,
                        room,
                        zone,
                        vent_index,
                        vent,
                    )
                )
                entities.append(
                    SmartVentPositionOverrideSelect(
                        coordinator,
                        entry.entry_id,
                        room_id,
                        room,
                        zone,
                        vent_index,
                        vent,
                    )
                )
        if room_uses_custom_entry_entities(room):
            for sensor_index, sensor in enumerate(room.window_door_sensors):
                if sensor.entity_id:
                    entities.append(
                        WindowDoorSensorOpenResponseSelect(
                            coordinator,
                            entry.entry_id,
                            room_id,
                            room,
                            zone,
                            sensor_index,
                            sensor,
                        )
                    )
    async_add_entities(entities)


class ZoneHvacModeSelect(FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SelectEntity):
    """Zone HVAC mode including zoning-only Eco (not read from thermostat)."""

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_select_unique_id(zone, "hvac_mode")
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = zone_select_display_name("hvac_mode")
        self._attr_device_info = zone_device_info(zone, entry_id)
        self._attr_options = ZONE_HVAC_MODE_OPTIONS

    @property
    def current_option(self) -> str | None:
        zone = self.coordinator.config.zones[self._zone_id]
        return ZONE_HVAC_MODE_LABELS.get(zone.hvac_mode, str(zone.hvac_mode))

    async def async_select_option(self, option: str) -> None:
        from .control.thermostat_sync import apply_zone_hvac_mode_selection

        mode = ZONE_HVAC_MODE_BY_LABEL.get(option)
        if mode is None:
            try:
                mode = HvacMode(option.lower().replace("/", "_").replace(" ", "_"))
            except ValueError:
                return
        zone = self.coordinator.config.zones[self._zone_id]
        await apply_zone_hvac_mode_selection(self.coordinator, zone, mode)


class ZoneFanModeSelect(FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SelectEntity):
    """Pass-through fan mode control for the zone's physical thermostat."""

    _attr_icon = "mdi:fan"

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._climate_entity_id = zone.climate_entity_id
        self._attr_unique_id = zone_select_unique_id(zone, "fan_mode")
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = "Fan mode"
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def available(self) -> bool:
        state = self.hass.states.get(self._climate_entity_id)
        if state is None:
            return False
        return bool(state.attributes.get("fan_modes"))

    @property
    def options(self) -> list[str]:
        state = self.hass.states.get(self._climate_entity_id)
        if state is None:
            return []
        return list(state.attributes.get("fan_modes") or [])

    @property
    def current_option(self) -> str | None:
        state = self.hass.states.get(self._climate_entity_id)
        if state is None:
            return None
        return state.attributes.get("fan_mode")

    async def async_select_option(self, option: str) -> None:
        from .control.thermostat_sync import mark_pending_write, set_user_fan_override

        zone = self.coordinator.config.zones.get(self._zone_id)
        if zone is not None:
            set_user_fan_override(zone)
        await self.hass.services.async_call(
            "climate",
            "set_fan_mode",
            {"entity_id": self._climate_entity_id, "fan_mode": option},
            blocking=True,
        )
        if self._climate_entity_id:
            mark_pending_write(
                self.coordinator,
                self._climate_entity_id,
                "fan_mode",
                option,
            )
        if zone is not None:
            await self.coordinator.async_save_config()
        self.async_write_ha_state()


class ZoneInheritSelect(FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SelectEntity):
    """Zone inheritable setting select (inherit global or override)."""

    def __init__(self, coordinator, entry_id, zone_id, zone, field: str) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._field = field
        self._attr_unique_id = zone_select_unique_id(zone, field)
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = zone_select_display_name(field)
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def options(self) -> list[str]:
        global_options = self.coordinator.config.global_options
        order = ZONE_INHERIT_SELECTS[self._field]
        if self._field == "max_restriction_ratio_source":
            g = f"{global_options.max_restriction_ratio:g}"
            return [f"Inherit from global ({g})", "Override"]
        if self._field == "set_point_threshold_source":
            g = f"{global_options.set_point_threshold:g}"
            return [f"Inherit from global ({g})", "Override"]
        if self._field == "inactive_set_point_threshold_source":
            g = f"{global_options.inactive_set_point_threshold:g}"
            return [f"Inherit from global ({g})", "Override"]
        if self._field == "eco_adjustment_period_minutes_source":
            g = f"{global_options.eco_adjustment_period_minutes:g}"
            return [f"Inherit from global ({g} min)", "Override"]
        if self._field in ("sensor_fallback", "vent_fallback"):
            attr = {
                "sensor_fallback": "sensor_fallback_default",
                "vent_fallback": "vent_fallback_default",
            }[self._field]
            g = str(getattr(global_options, attr))
            return [f"Inherit from global ({g})", "enabled", "disabled"]
        if self._field == "open_response":
            g = str(global_options.open_window_door_response_default)
            return [
                f"Inherit from global ({g})",
                *[r.value for r in OpenResponse],
            ]
        if self._field == "motion_entity_source":
            return ["Inherit from global (none)", "Override"]
        if self._field == "entry_entity_source":
            return ["Inherit from global (none)", "Override"]
        return order

    def _canonical(self) -> str:
        zone = self.coordinator.config.zones[self._zone_id]
        ov = zone.inheritable_overrides
        if self._field == "max_restriction_ratio_source":
            return "custom" if not is_inherit(ov.max_restriction_ratio) else "inherit"
        if self._field == "set_point_threshold_source":
            return "custom" if not is_inherit(ov.set_point_threshold) else "inherit"
        if self._field == "inactive_set_point_threshold_source":
            return (
                "custom"
                if not is_inherit(ov.inactive_set_point_threshold)
                else "inherit"
            )
        if self._field == "eco_adjustment_period_minutes_source":
            return (
                "custom"
                if not is_inherit(ov.eco_adjustment_period_minutes)
                else "inherit"
            )
        if self._field == "sensor_fallback":
            return str(ov.sensor_fallback)
        if self._field == "vent_fallback":
            return str(ov.vent_fallback)
        if self._field == "open_response":
            value = ov.open_window_door_response
            return "inherit" if is_inherit(value) else str(value)
        if self._field == "motion_entity_source":
            return (
                "custom"
                if not is_inherit(ov.motion_entity_ids_source)
                else "inherit"
            )
        if self._field == "entry_entity_source":
            return (
                "custom"
                if not is_inherit(ov.entry_entity_ids_source)
                else "inherit"
            )
        return "inherit"

    @property
    def current_option(self) -> str | None:
        canonical = self._canonical()
        opts = self.options
        if canonical == "inherit":
            return opts[0]
        if canonical == "custom":
            return "Override"
        for opt in opts:
            if opt == canonical:
                return opt
        return canonical

    async def async_select_option(self, option: str) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        ov = zone.inheritable_overrides
        global_options = self.coordinator.config.global_options
        if option.startswith("Inherit from global"):
            canonical = "inherit"
        elif option == "Override":
            canonical = "custom"
        else:
            canonical = option
        if self._field == "max_restriction_ratio_source":
            if canonical == "inherit":
                ov.max_restriction_ratio = InheritTriState.INHERIT
                ov.max_restriction_ratio_risk_acked = False
            else:
                ov.max_restriction_ratio = float(global_options.max_restriction_ratio)
        elif self._field == "set_point_threshold_source":
            if canonical == "inherit":
                ov.set_point_threshold = InheritTriState.INHERIT
            else:
                ov.set_point_threshold = float(global_options.set_point_threshold)
        elif self._field == "inactive_set_point_threshold_source":
            if canonical == "inherit":
                ov.inactive_set_point_threshold = InheritTriState.INHERIT
            else:
                ov.inactive_set_point_threshold = float(
                    global_options.inactive_set_point_threshold
                )
        elif self._field == "eco_adjustment_period_minutes_source":
            if canonical == "inherit":
                ov.eco_adjustment_period_minutes = InheritTriState.INHERIT
            else:
                ov.eco_adjustment_period_minutes = float(
                    global_options.eco_adjustment_period_minutes
                )
        elif self._field == "sensor_fallback":
            ov.sensor_fallback = InheritTriState(canonical)
        elif self._field == "vent_fallback":
            ov.vent_fallback = InheritTriState(canonical)
        elif self._field == "open_response":
            ov.open_window_door_response = (
                InheritTriState.INHERIT
                if canonical == "inherit"
                else OpenResponse(canonical)
            )
        elif self._field == "motion_entity_source":
            ov.motion_entity_ids_source = canonical
        elif self._field == "entry_entity_source":
            ov.entry_entity_ids_source = canonical
        await self.coordinator.async_save_config()


class ManualVentPositionSelect(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """User-maintained position for a manual zoning vent."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        vent_index: int,
        vent,
    ) -> None:
        """Initialize manual vent position select."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._vent_index = vent_index
        self._attr_unique_id = manual_vent_position_unique_id(vent)
        self._assign_contract_entity_id("select", self._attr_unique_id)
        vent_name = vent.name or f"Vent {vent_index + 1}"
        self._attr_name = f"{vent_name} position"
        self._attr_device_info = room_device_info(room, zone)
        self._attr_options = MANUAL_VENT_POSITION_OPTIONS

    def _vent(self):
        """Return the current vent model from coordinator config."""
        room = self.coordinator.config.rooms[self._room_id]
        return room.vents[self._vent_index]

    @property
    def current_option(self) -> str:
        """Return the friendly position label (default Open if unknown)."""
        label = MANUAL_VENT_POSITION_LABELS.get(self._vent().position)
        if label is None:
            self._vent().position = VentPosition.OPEN
            return MANUAL_VENT_POSITION_LABELS[VentPosition.OPEN]
        return label

    async def async_select_option(self, option: str) -> None:
        """Persist the user-selected manual vent position."""
        label_to_position = {
            label: position for position, label in MANUAL_VENT_POSITION_LABELS.items()
        }
        position = label_to_position.get(option)
        if position is None:
            try:
                position = VentPosition(option.lower())
            except ValueError:
                return
        self._vent().position = position
        await self.coordinator.async_save_config(room_id=self._room_id)


class SmartVentObstructedSelect(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """User toggle for smart vent obstruction overlay (FR-003-manual-a)."""

    _OPTIONS = ["Clear", "Obstructed"]

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        vent_index: int,
        vent,
    ) -> None:
        """Initialize obstructed overlay select."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._vent_index = vent_index
        self._attr_unique_id = smart_vent_obstructed_unique_id(vent)
        self._assign_contract_entity_id("select", self._attr_unique_id)
        vent_name = vent.name or f"Vent {vent_index + 1}"
        self._attr_name = f"{vent_name} obstruction state"
        self._attr_device_info = room_device_info(room, zone)
        self._attr_options = list(self._OPTIONS)

    def _vent(self):
        """Return the current vent model from coordinator config."""
        return self.coordinator.config.rooms[self._room_id].vents[self._vent_index]

    @property
    def current_option(self) -> str:
        """Return Clear or Obstructed."""
        return "Obstructed" if self._vent().obstructed_overlay else "Clear"

    async def async_select_option(self, option: str) -> None:
        """Persist obstructed overlay flag."""
        self._vent().obstructed_overlay = option.lower().startswith("obstruct")
        await self.coordinator.async_save_config(room_id=self._room_id)


class SmartVentPositionOverrideSelect(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """Transient Open/Half/Closed lock for a smart vent (FR-015l)."""

    _OPTION_AUTO = "Auto"
    _OPTION_MAP = {
        "Auto": None,
        "Open": VentPosition.OPEN,
        "Half": VentPosition.HALF,
        "Closed": VentPosition.CLOSED,
    }

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        vent_index: int,
        vent,
    ) -> None:
        """Initialize position override select."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._vent_index = vent_index
        self._attr_unique_id = smart_vent_position_override_unique_id(vent)
        self._assign_contract_entity_id("select", self._attr_unique_id)
        vent_name = vent.name or f"Vent {vent_index + 1}"
        self._attr_name = f"{vent_name} position override"
        self._attr_device_info = room_device_info(room, zone)
        self._attr_options = list(self._OPTION_MAP)

    def _vent(self):
        """Return the current vent model from coordinator config."""
        return self.coordinator.config.rooms[self._room_id].vents[self._vent_index]

    def _runtime(self) -> RoomRuntimeState:
        return self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )

    @property
    def current_option(self) -> str:
        """Return Auto or the locked position label."""
        vent = self._vent()
        if not vent.entity_id:
            return self._OPTION_AUTO
        override = self._runtime().vent_position_overrides.get(vent.entity_id)
        if override is None:
            return self._OPTION_AUTO
        for label, position in self._OPTION_MAP.items():
            if position == override:
                return label
        return self._OPTION_AUTO

    async def async_select_option(self, option: str) -> None:
        """Set or clear the transient vent position override."""
        vent = self._vent()
        if not vent.entity_id:
            return
        runtime = self._runtime()
        lowered = option.strip().lower()
        if lowered == "auto":
            position = None
        else:
            label_map = {k.lower(): v for k, v in self._OPTION_MAP.items()}
            position = label_map.get(lowered)
            if position is None:
                try:
                    position = VentPosition(lowered)
                except ValueError:
                    return
                if position not in (
                    VentPosition.OPEN,
                    VentPosition.HALF,
                    VentPosition.CLOSED,
                ):
                    return

        if not set_vent_position_override(runtime, vent.entity_id, position):
            return

        events: FlairZoningEventDispatcher = self.coordinator.events
        active = position is not None
        events.fire_if_changed(
            "vent_position_override_changed",
            ("vent_position_override", self._room_id, vent.entity_id),
            str(position) if position is not None else "off",
            {
                "room_id": self._room_id,
                "vent_entity_id": vent.entity_id,
                "active": active,
                "position": str(position) if position is not None else None,
            },
        )

        if position is not None and self.coordinator.manual_mode_ok:
            mark_pending_vent_write(
                self.coordinator, vent.entity_id, position
            )
            ok = await self.coordinator.bridge.async_set_vent_position(
                vent.entity_id,
                position,
                manual_mode_ok=True,
            )
            if ok:
                vent.position = position
                runtime.last_commanded_positions[vent.entity_id] = position
            else:
                clear_pending_vent_write(self.coordinator, vent.entity_id)

        await self.coordinator.async_save_config(room_id=self._room_id)
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()


class RoomInheritSelect(
    FlairZoningEntityMixin,
    FlairRoomComfortRefreshMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """Room inheritable setting select entity."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
        field: str,
    ) -> None:
        """Initialize inherit select."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._zone_id = zone.zone_id
        self._field = field
        self._attr_unique_id = room_select_unique_id(room, field)
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = room_select_display_name(field)
        self._attr_device_info = room_device_info(room, zone)

    def _zone(self):
        return self.coordinator.config.zones.get(self._zone_id)

    @property
    def options(self) -> list[str]:
        """Return user-facing select options with zone inherit hints."""
        return room_inherit_select_options(
            self._field,
            self.coordinator.config.global_options,
            canonical_order=INHERIT_SELECTS[self._field],
            zone=self._zone(),
        )

    def _canonical_current_option(self) -> str | None:
        """Return the stored inherit/custom or tri-state value."""
        room = self.coordinator.config.rooms[self._room_id]
        overrides = room.inheritable_overrides
        if self._field in COMFORT_SOURCE_FIELD_MAP:
            target = COMFORT_SOURCE_FIELD_MAP[self._field]
            return (
                "custom"
                if comfort_override_is_custom(room, target)
                else "inherit"
            )
        if self._field == "sensor_fallback":
            return str(overrides.sensor_fallback)
        if self._field == "vent_fallback":
            return str(overrides.vent_fallback)
        if self._field == "open_response":
            value = overrides.open_window_door_response
            return "inherit" if isinstance(value, InheritTriState) else str(value)
        if self._field == "set_point_threshold":
            value = overrides.set_point_threshold
            return "custom" if isinstance(value, (int, float)) else "inherit"
        if self._field == "inactive_set_point_threshold":
            value = overrides.inactive_set_point_threshold
            return "custom" if isinstance(value, (int, float)) else "inherit"
        if self._field == "motion_timeout":
            value = overrides.motion_timeout_minutes
            if isinstance(value, InheritTriState):
                return "inherit"
            return str(int(value))
        if self._field == "motion_entity_source":
            return overrides.motion_entity_ids_source
        if self._field == "entry_entity_source":
            return overrides.entry_entity_ids_source
        return None

    @property
    def current_option(self) -> str | None:
        """Return the selected option label shown in the UI."""
        canonical = self._canonical_current_option()
        if canonical is None:
            return None
        labels = room_inherit_select_labels(
            self._field,
            self.coordinator.config.global_options,
            zone=self._zone(),
        )
        return labels.get(canonical, canonical)

    async def async_select_option(self, option: str) -> None:
        """Persist selected option."""
        room = self.coordinator.config.rooms[self._room_id]
        overrides = room.inheritable_overrides
        global_options = self.coordinator.config.global_options
        zone = self._zone()
        canonical = normalize_room_inherit_select_option(
            self._field,
            option,
            global_options,
            zone=zone,
        )
        if self._field in COMFORT_SOURCE_FIELD_MAP:
            target = COMFORT_SOURCE_FIELD_MAP[self._field]
            apply_comfort_source_option(
                room, global_options, target, canonical, zone=zone
            )
        elif self._field == "sensor_fallback":
            overrides.sensor_fallback = InheritTriState(canonical)
        elif self._field == "vent_fallback":
            overrides.vent_fallback = InheritTriState(canonical)
        elif self._field == "open_response":
            overrides.open_window_door_response = (
                InheritTriState.INHERIT
                if canonical == "inherit"
                else OpenResponse(canonical)
            )
        elif self._field == "set_point_threshold":
            apply_threshold_source_option(
                room, global_options, canonical, zone=zone
            )
        elif self._field == "inactive_set_point_threshold":
            apply_threshold_source_option(
                room, global_options, canonical, zone=zone, inactive=True
            )
        elif self._field == "motion_timeout":
            if canonical == "inherit":
                overrides.motion_timeout_minutes = InheritTriState.INHERIT
            else:
                overrides.motion_timeout_minutes = int(canonical)
        elif self._field == "motion_entity_source":
            overrides.motion_entity_ids_source = canonical
        elif self._field == "entry_entity_source":
            overrides.entry_entity_ids_source = canonical
        await self.coordinator.async_save_config(room_id=self._room_id)


class ZoneSuspendZoneThermostatModeSelect(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """Thermostat mode applied during suspend-zone open-response (off or fan)."""

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_select_unique_id(zone, "suspend_zone_mode")
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = "Suspend zone thermostat mode"
        self._attr_device_info = zone_device_info(zone, entry_id)
        self._attr_options = SUSPEND_ZONE_MODE_OPTIONS

    @property
    def current_option(self) -> str | None:
        zone = self.coordinator.config.zones[self._zone_id]
        return SUSPEND_ZONE_MODE_LABELS.get(
            zone.suspend_zone_thermostat_mode,
            str(zone.suspend_zone_thermostat_mode),
        )

    async def async_select_option(self, option: str) -> None:
        mode = SUSPEND_ZONE_MODE_BY_LABEL.get(option)
        if mode is None:
            return
        zone = self.coordinator.config.zones[self._zone_id]
        zone.suspend_zone_thermostat_mode = mode
        await self.coordinator.async_save_config(zone_id=self._zone_id)


class WindowDoorSensorOpenResponseSelect(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SelectEntity,
):
    """Per-sensor open-response override (inherit room or explicit action)."""

    def __init__(
        self,
        coordinator,
        entry_id,
        room_id,
        room,
        zone,
        sensor_index: int,
        sensor,
    ) -> None:
        super().__init__(coordinator)
        self._room_id = room_id
        self._sensor_index = sensor_index
        self._sensor_entity_id = sensor.entity_id
        self._attr_unique_id = window_door_sensor_open_response_unique_id(
            sensor.entity_id or f"sensor_{sensor_index}"
        )
        self._assign_contract_entity_id("select", self._attr_unique_id)
        self._attr_name = "Open response"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def current_option(self) -> str | None:
        room = self.coordinator.config.rooms[self._room_id]
        sensor = room.window_door_sensors[self._sensor_index]
        override = sensor.open_response_override
        key = (
            "inherit_room"
            if override in (None, "inherit_room")
            else (
                override
                if isinstance(override, OpenResponse)
                else OpenResponse(str(override))
            )
        )
        return SENSOR_OPEN_RESPONSE_LABELS.get(key, str(key))

    async def async_select_option(self, option: str) -> None:
        key = SENSOR_OPEN_RESPONSE_BY_LABEL.get(option)
        if key is None:
            return
        room = self.coordinator.config.rooms[self._room_id]
        sensor = room.window_door_sensors[self._sensor_index]
        sensor.open_response_override = (
            "inherit_room" if key == "inherit_room" else key
        )
        await self.coordinator.async_save_config(room_id=self._room_id)
