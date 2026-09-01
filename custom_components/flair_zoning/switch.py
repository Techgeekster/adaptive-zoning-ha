"""Switch platform for Flair Vent Zoning."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .control.comfort import set_room_active_manual
from .coordinator import FlairZoningCoordinator
from .device_registry import (
    room_device_info,
    room_entity_object_id,
    zone_device_info,
    zone_entity_object_id,
)
from .entity import FlairZoningCoordinatorEntity, FlairZoningEntityMixin
from .util.sensors import effective_motion_entity_ids


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = []
    for zone_id, zone in coordinator.config.zones.items():
        entities.append(
            ZoneRestrictionRiskAckSwitch(
                coordinator, entry.entry_id, zone_id, zone
            )
        )
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        entities.append(
            RoomActiveSwitch(coordinator, entry.entry_id, room_id, room, zone)
        )
        entities.append(
            RoomBypassEcoSwitch(coordinator, entry.entry_id, room_id, room, zone)
        )
        entities.append(
            RoomMotionEnabledSwitch(coordinator, entry.entry_id, room_id, room, zone)
        )
    async_add_entities(entities)


class ZoneRestrictionRiskAckSwitch(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, SwitchEntity
):
    """Ack HVAC risk when zone max restriction ratio is above 1/3."""

    def __init__(self, coordinator, entry_id, zone_id, zone) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = zone_entity_object_id(
            zone, "restriction_ratio_risk_acked"
        )
        self._assign_contract_entity_id("switch", self._attr_unique_id)
        self._attr_name = "Acknowledge restriction ratio risk"
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def is_on(self) -> bool:
        zone = self.coordinator.config.zones[self._zone_id]
        return bool(zone.inheritable_overrides.max_restriction_ratio_risk_acked)

    async def async_turn_on(self, **kwargs) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        zone.inheritable_overrides.max_restriction_ratio_risk_acked = True
        await self.coordinator.async_save_config()

    async def async_turn_off(self, **kwargs) -> None:
        zone = self.coordinator.config.zones[self._zone_id]
        zone.inheritable_overrides.max_restriction_ratio_risk_acked = False
        await self.coordinator.async_save_config()


class RoomActiveSwitch(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SwitchEntity,
):
    """Local Active / Inactive control for a zoning room (FR-012d)."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        """Initialize room active switch."""
        super().__init__(coordinator)
        self._room_id = room_id
        self._attr_unique_id = room_entity_object_id(room, "active")
        self._assign_contract_entity_id("switch", self._attr_unique_id)
        self._attr_name = "Active"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def is_on(self) -> bool:
        """Return whether the room is Active."""
        return bool(self.coordinator.config.rooms[self._room_id].active)

    async def async_turn_on(self, **kwargs) -> None:
        """Mark the room Active with reason manual_override."""
        await self._async_set_active(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Mark the room Inactive via manual override."""
        await self._async_set_active(False)

    async def _async_set_active(self, active: bool) -> None:
        from .models.room_runtime import RoomRuntimeState

        room = self.coordinator.config.rooms[self._room_id]
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        previous = room.active
        zone = self.coordinator.config.zones.get(room.zone_id)
        set_room_active_manual(
            room,
            active,
            runtime=runtime,
            zone=zone,
            global_options=self.coordinator.config.global_options,
        )
        self.coordinator.events.fire_room_active_changed(
            room,
            previous_active=previous,
            zone=zone,
        )
        await self.coordinator.async_save_config(room_id=self._room_id)


class RoomBypassEcoSwitch(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SwitchEntity,
):
    """Bypass Eco: force heat/cool for this room until at target."""

    _attr_icon = "mdi:leaf-off"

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
        self._attr_unique_id = room_entity_object_id(room, "override_eco_mode")
        self._assign_contract_entity_id("switch", self._attr_unique_id)
        self._attr_name = "Bypass eco"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def is_on(self) -> bool:
        runtime = self.coordinator.room_runtime.get(self._room_id)
        if runtime is not None:
            return bool(runtime.override_eco_mode_active)
        room = self.coordinator.config.rooms[self._room_id]
        return bool(room.runtime_state.override_eco_mode_active)

    async def async_turn_on(self, **kwargs) -> None:
        from .control.eco_mode import set_room_bypass_eco

        if set_room_bypass_eco(self.coordinator, self._room_id, True):
            await self.coordinator.async_save_config(room_id=self._room_id)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        from .control.eco_mode import set_room_bypass_eco

        if set_room_bypass_eco(self.coordinator, self._room_id, False):
            await self.coordinator.async_save_config(room_id=self._room_id)
        self.async_write_ha_state()


class RoomMotionEnabledSwitch(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    SwitchEntity,
):
    """Toggle motion-based active mode for a room (FR-013)."""

    _attr_icon = "mdi:motion-sensor"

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
        self._attr_unique_id = room_entity_object_id(room, "motion_enabled")
        self._assign_contract_entity_id("switch", self._attr_unique_id)
        self._attr_name = "Motion-based active mode"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def available(self) -> bool:
        room = self.coordinator.config.rooms.get(self._room_id)
        if not room:
            return False
        zone = self.coordinator.config.zones.get(room.zone_id)
        return bool(effective_motion_entity_ids(room, zone))

    @property
    def is_on(self) -> bool:
        room = self.coordinator.config.rooms[self._room_id]
        return bool(room.motion_enabled)

    async def async_turn_on(self, **kwargs) -> None:
        room = self.coordinator.config.rooms[self._room_id]
        zone = self.coordinator.config.zones.get(room.zone_id)
        if not effective_motion_entity_ids(room, zone):
            return
        room.motion_enabled = True
        await self.coordinator.async_save_config(room_id=self._room_id)

    async def async_turn_off(self, **kwargs) -> None:
        room = self.coordinator.config.rooms[self._room_id]
        room.motion_enabled = False
        await self.coordinator.async_save_config(room_id=self._room_id)
