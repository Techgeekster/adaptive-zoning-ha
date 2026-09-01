"""Button platform for Flair Vent Zoning."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .control.room_auto import async_return_room_to_auto
from .coordinator import FlairZoningCoordinator
from .device_registry import room_device_info, room_entity_object_id
from .entity import FlairZoningCoordinatorEntity, FlairZoningEntityMixin
from .util.user_override import room_user_override_active


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up buttons from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[ButtonEntity] = []
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        entities.append(
            RoomReturnToAutoButton(
                coordinator, entry.entry_id, room_id, room, zone
            )
        )
    async_add_entities(entities)


class RoomReturnToAutoButton(
    FlairZoningEntityMixin,
    FlairZoningCoordinatorEntity,
    ButtonEntity,
):
    """Clear user overrides and restore schedule-driven room behavior."""

    _attr_icon = "mdi:restore"
    _attr_translation_key = "return_to_auto"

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
        self._zone_id = zone.zone_id
        self._attr_unique_id = room_entity_object_id(room, "return_to_auto")
        self._assign_contract_entity_id("button", self._attr_unique_id)
        self._attr_name = "Return to auto"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def available(self) -> bool:
        from .models.room_runtime import RoomRuntimeState

        room = self.coordinator.config.rooms.get(self._room_id)
        if room is None:
            return False
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        zone = self.coordinator.config.zones.get(self._zone_id)
        return room_user_override_active(room, runtime, zone=zone)

    async def async_press(self) -> None:
        await async_return_room_to_auto(self.coordinator, self._room_id)
