"""Repair entity registry ids to match FR-042 contract."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, ENTITY_PREFIX
from .device_registry import (
    async_cleanup_orphan_zone_room_registry,
    integration_entity_object_id,
    manual_vent_position_unique_id,
    room_climate_unique_id,
    room_entity_object_id,
    room_number_unique_id,
    room_select_unique_id,
    smart_vent_obstructed_unique_id,
    smart_vent_position_override_unique_id,
    zone_entity_object_id,
    zone_number_unique_id,
    zone_select_unique_id,
    zone_hvac_action_unique_id,
    zone_runtime_unique_id,
    zone_status_unique_id,
)
from .control.runtime_tracker import RUNTIME_SENSOR_MODES
from .models import VentZoningType

if TYPE_CHECKING:
    from .coordinator import FlairZoningCoordinator

_LOGGER = logging.getLogger(__name__)

_LEGACY_PREFIX = "flair_vent_zoning_"

ROOM_NUMBER_FIELDS = (
    "set_point",
    "min",
    "max",
    "set_point_threshold_custom",
    "inactive_set_point_threshold_custom",
)
ZONE_NUMBER_FIELDS = (
    "max_restriction_ratio",
    "set_point_threshold",
    "inactive_set_point_threshold",
    "eco_adjustment_period_minutes",
)
ZONE_SELECT_FIELDS = (
    "hvac_mode",
    "max_restriction_ratio_source",
    "set_point_threshold_source",
    "inactive_set_point_threshold_source",
    "eco_adjustment_period_minutes_source",
    "sensor_fallback",
    "vent_fallback",
    "open_response",
    "suspend_zone_mode",
    "motion_entity_source",
    "entry_entity_source",
)
ROOM_SELECT_FIELDS = (
    "set_point_source",
    "min_source",
    "max_source",
    "sensor_fallback",
    "vent_fallback",
    "open_response",
    "set_point_threshold",
    "inactive_set_point_threshold",
    "motion_timeout",
    "motion_entity_source",
    "entry_entity_source",
)


def iter_expected_contract_entities(
    coordinator: FlairZoningCoordinator,
) -> Iterator[tuple[str, str, str]]:
    """Yield (entity_domain, unique_id, entity_id) triples for this config."""
    structure_uid = integration_entity_object_id("structure_manual_ok")
    yield (
        "binary_sensor",
        structure_uid,
        f"binary_sensor.{structure_uid}",
    )
    clash_uid = integration_entity_object_id("hvac_clash")
    yield (
        "binary_sensor",
        clash_uid,
        f"binary_sensor.{clash_uid}",
    )

    for zone in coordinator.config.zones.values():
        uid = zone_status_unique_id(zone)
        yield ("sensor", uid, f"sensor.{uid}")
        action_uid = zone_hvac_action_unique_id(zone)
        yield ("sensor", action_uid, f"sensor.{action_uid}")
        for mode in RUNTIME_SENSOR_MODES:
            runtime_uid = zone_runtime_unique_id(zone, mode)
            yield ("sensor", runtime_uid, f"sensor.{runtime_uid}")
        for field in ZONE_NUMBER_FIELDS:
            zuid = zone_number_unique_id(zone, field)
            yield ("number", zuid, f"number.{zuid}")
        for field in ZONE_SELECT_FIELDS:
            zuid = zone_select_unique_id(zone, field)
            yield ("select", zuid, f"select.{zuid}")
        risk_uid = zone_entity_object_id(zone, "restriction_ratio_risk_acked")
        yield ("switch", risk_uid, f"switch.{risk_uid}")
        override_uid = zone_entity_object_id(zone, "user_thermostat_override")
        yield ("binary_sensor", override_uid, f"binary_sensor.{override_uid}")

    for room in coordinator.config.rooms.values():
        for field in ROOM_NUMBER_FIELDS:
            uid = room_number_unique_id(room, field)
            yield ("number", uid, f"number.{uid}")
        for field in ROOM_SELECT_FIELDS:
            uid = room_select_unique_id(room, field)
            yield ("select", uid, f"select.{uid}")
        active_uid = room_entity_object_id(room, "active")
        yield ("switch", active_uid, f"switch.{active_uid}")
        motion_uid = room_entity_object_id(room, "motion_enabled")
        yield ("switch", motion_uid, f"switch.{motion_uid}")
        bypass_uid = room_entity_object_id(room, "override_eco_mode")
        yield ("switch", bypass_uid, f"switch.{bypass_uid}")
        override_uid = room_entity_object_id(room, "user_override")
        yield ("binary_sensor", override_uid, f"binary_sensor.{override_uid}")
        auto_uid = room_entity_object_id(room, "return_to_auto")
        yield ("button", auto_uid, f"button.{auto_uid}")
        for sensor_field in (
            "active_reason",
            "comfort_state",
            "temperature",
            "status",
            "holding_until",
        ):
            uid = room_entity_object_id(room, sensor_field)
            yield ("sensor", uid, f"sensor.{uid}")
        climate_uid = room_climate_unique_id(room)
        yield ("climate", climate_uid, f"climate.{climate_uid}")
        for vent in room.vents:
            if vent.vent_zoning_type == VentZoningType.MANUAL:
                uid = manual_vent_position_unique_id(vent)
                yield ("select", uid, f"select.{uid}")
            elif vent.vent_zoning_type == VentZoningType.SMART and vent.entity_id:
                uid = smart_vent_obstructed_unique_id(vent)
                yield ("select", uid, f"select.{uid}")
                uid = smart_vent_position_override_unique_id(vent)
                yield ("select", uid, f"select.{uid}")


def _recover_contract_unique_id(
    reg_entity: er.RegistryEntry,
) -> str | None:
    """Derive the FR-042 unique_id slug from registry metadata."""
    unique_id = reg_entity.unique_id or ""
    if unique_id.startswith(ENTITY_PREFIX):
        return unique_id
    if unique_id.startswith(_LEGACY_PREFIX):
        return ENTITY_PREFIX + unique_id.removeprefix(_LEGACY_PREFIX)

    object_id = reg_entity.entity_id.split(".", 1)[-1]
    if ENTITY_PREFIX in object_id:
        return object_id[object_id.index(ENTITY_PREFIX) :]
    if object_id.startswith(_LEGACY_PREFIX):
        return ENTITY_PREFIX + object_id.removeprefix(_LEGACY_PREFIX)
    return None


def _enforce_expected_entity(
    registry: er.EntityRegistry,
    entry: ConfigEntry,
    entity_domain: str,
    unique_id: str,
    expected_entity_id: str,
    *,
    fixed: set[tuple[str, str]] | None = None,
) -> None:
    """Rename or remove registry rows blocking the contract entity_id."""
    key = (entity_domain, unique_id)
    if fixed is not None:
        if key in fixed:
            return
        fixed.add(key)

    existing_id = registry.async_get_entity_id(entity_domain, DOMAIN, unique_id)
    if existing_id is None:
        return

    reg_entity = registry.entities.get(existing_id)
    if reg_entity is None:
        return

    if existing_id == expected_entity_id:
        needs_fix = (
            reg_entity.config_entry_id != entry.entry_id
            or not reg_entity.has_entity_name
            or reg_entity.name is not None
        )
        if needs_fix:
            registry.async_update_entity(
                existing_id,
                config_entry_id=entry.entry_id,
                has_entity_name=True,
                name=None,
            )
        return

    if registry._entity_id_available(expected_entity_id, None):  # noqa: SLF001
        _LOGGER.warning(
            "Renaming %s -> %s (unique_id=%s)",
            existing_id,
            expected_entity_id,
            unique_id,
        )
        registry.async_update_entity(
            existing_id,
            new_entity_id=expected_entity_id,
            config_entry_id=entry.entry_id,
            has_entity_name=True,
            name=None,
        )
        return

    _LOGGER.warning(
        "Removing stale entity %s so %s can be registered (unique_id=%s)",
        existing_id,
        expected_entity_id,
        unique_id,
    )
    registry.async_remove(existing_id)


def _normalize_orphaned_platform_entities(
    registry: er.EntityRegistry,
    entry: ConfigEntry,
    fixed: set[tuple[str, str]],
) -> None:
    """Fix any flair_zoning platform row with a recoverable contract slug."""
    for reg_entity in list(registry.entities.values()):
        if reg_entity.platform != DOMAIN:
            continue

        contract_unique_id = _recover_contract_unique_id(reg_entity)
        if contract_unique_id is None:
            continue

        expected_entity_id = f"{reg_entity.domain}.{contract_unique_id}"
        if reg_entity.entity_id == expected_entity_id:
            needs_fix = (
                reg_entity.config_entry_id != entry.entry_id
                or not reg_entity.has_entity_name
                or reg_entity.name is not None
            )
            if needs_fix:
                registry.async_update_entity(
                    reg_entity.entity_id,
                    config_entry_id=entry.entry_id,
                    has_entity_name=True,
                    name=None,
                )
            continue

        _enforce_expected_entity(
            registry,
            entry,
            reg_entity.domain,
            contract_unique_id,
            expected_entity_id,
            fixed=fixed,
        )


async def async_normalize_entity_ids(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: FlairZoningCoordinator,
) -> None:
    """Force registry entity_ids to match unique_id slugs before platform setup.

    Home Assistant reuses an existing registry ``entity_id`` whenever
    ``unique_id`` matches, even if integration code sets ``entity_id`` in Python.
    Rows created while ``has_entity_name`` was true keep ids like
    ``master_bedroom_flair_zoning_room_*`` until renamed here.
    """
    from .sensor import clear_zone_status_registration_blockers

    clear_zone_status_registration_blockers(hass, entry, coordinator)
    registry = er.async_get(hass)
    fixed: set[tuple[str, str]] = set()

    for entity_domain, unique_id, expected_entity_id in iter_expected_contract_entities(
        coordinator
    ):
        _enforce_expected_entity(
            registry,
            entry,
            entity_domain,
            unique_id,
            expected_entity_id,
            fixed=fixed,
        )

    _normalize_orphaned_platform_entities(registry, entry, fixed)

    # Drop retired zone eco_mode selects and legacy vent *_obstructed rows
    # (replaced by *_obstruction_state). Bypass eco switches are expected again.
    async_cleanup_orphan_zone_room_registry(hass, entry, coordinator.config)
