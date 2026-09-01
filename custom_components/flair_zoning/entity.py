"""Shared entity helpers for Flair Vent Zoning."""

from __future__ import annotations

import logging

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import SIGNAL_ROOM_COMFORT_CHANGED

_LOGGER = logging.getLogger(__name__)


class FlairZoningCoordinatorEntity(CoordinatorEntity):
    """Stay available when the control pipeline hiccups after reload."""

    @property
    def available(self) -> bool:
        return getattr(self, "coordinator", None) is not None


class FlairZoningEntityMixin(Entity):
    """Mixin enforcing contract entity_id slugs (FR-042).

    Home Assistant builds entity_id from device name + entity name when
    ``has_entity_name`` is true. We pin ``entity_id`` and ``suggested_object_id``
    to the contract slug while using short names under each room/zone device.
    """

    _attr_has_entity_name = True
    _contract_object_id: str | None = None

    def _assign_contract_entity_id(self, platform: str, object_id: str) -> None:
        """Pin entity_id and suggested_object_id to the FR-042 slug."""
        self._attr_has_entity_name = True
        self._contract_object_id = object_id
        self.entity_id = f"{platform}.{object_id}"
        _LOGGER.debug(
            "Contract entity id assigned: %s (has_entity_name=%s)",
            self.entity_id,
            self.has_entity_name,
        )

    @property
    def suggested_object_id(self) -> str | None:
        """Return contract slug so HA cannot prepend device names."""
        return self._contract_object_id


class FlairRoomComfortRefreshMixin:
    """Refresh room comfort entities when a paired control changes."""

    _room_id: str

    async def async_added_to_hass(self) -> None:
        """Subscribe to room comfort refresh signals."""
        await super().async_added_to_hass()

        @callback
        def _handle_room_comfort_changed(changed_room_id: str) -> None:
            if changed_room_id == self._room_id:
                self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_ROOM_COMFORT_CHANGED,
                _handle_room_comfort_changed,
            )
        )
