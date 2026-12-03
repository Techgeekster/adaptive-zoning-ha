"""Config validation helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..models import InheritTriState, ThermostatZone, VentZoningType, ZoningRoom
from .comfort import effective_comfort_targets, set_comfort_override

if TYPE_CHECKING:
    from ..models.global_options import GlobalOptions


def validate_comfort_band(
    set_point: float | None,
    minimum: float | None,
    maximum: float | None,
) -> str | None:
    """Return an error key when min <= set_point <= max is violated."""
    if set_point is None or minimum is None or maximum is None:
        return None
    if not minimum <= set_point <= maximum:
        return "comfort_band_invalid"
    return None


def validate_min_max_range(
    minimum: float | None,
    maximum: float | None,
) -> str | None:
    """Return an error key when min is greater than max."""
    if minimum is None or maximum is None:
        return None
    if minimum > maximum:
        return "comfort_range_invalid"
    return None


def validate_global_comfort_band(global_options: GlobalOptions) -> dict[str, str]:
    """Validate global default set_point, min, and max."""
    errors: dict[str, str] = {}
    range_error = validate_min_max_range(
        global_options.default_min,
        global_options.default_max,
    )
    if range_error:
        errors["default_min"] = range_error
        errors["default_max"] = range_error
    band_error = validate_comfort_band(
        global_options.default_set_point,
        global_options.default_min,
        global_options.default_max,
    )
    if band_error:
        errors["default_set_point"] = band_error
    if global_options.inactive_override_floor >= global_options.inactive_override_ceiling:
        errors["inactive_override_floor"] = "inactive_override_range_invalid"
        errors["inactive_override_ceiling"] = "inactive_override_range_invalid"
    errors.update(validate_max_restriction_ratio(global_options))
    retention = int(global_options.runtime_retention_days)
    if retention < 10 or retention > 730:
        errors["runtime_retention_days"] = "runtime_retention_days_invalid"
    return errors


def validate_max_restriction_ratio(global_options: GlobalOptions) -> dict[str, str]:
    """Validate configurable back-pressure ratio (FR-006)."""
    from ..const import (
        DEFAULT_MAX_RESTRICTION_RATIO,
        MAX_MAX_RESTRICTION_RATIO,
        MIN_MAX_RESTRICTION_RATIO,
    )

    errors: dict[str, str] = {}
    ratio = float(global_options.max_restriction_ratio)
    if ratio < MIN_MAX_RESTRICTION_RATIO or ratio > MAX_MAX_RESTRICTION_RATIO:
        errors["max_restriction_ratio"] = "max_restriction_ratio_invalid"
        return errors
    if (
        ratio > DEFAULT_MAX_RESTRICTION_RATIO + 1e-9
        and not global_options.max_restriction_ratio_risk_acked
    ):
        errors["max_restriction_ratio_risk_acked"] = (
            "max_restriction_ratio_ack_required"
        )
    return errors


def room_has_vent_or_sensor(room: ZoningRoom) -> bool:
    """Room must have at least one vent or a temperature sensor."""
    return bool(room.vents) or room.temperature_entity_id is not None


def validate_room_comfort_targets(
    set_point: float,
    minimum: float,
    maximum: float,
) -> dict[str, str]:
    """Validate effective set_point, min, and max for a room."""
    errors: dict[str, str] = {}
    range_error = validate_min_max_range(minimum, maximum)
    if range_error:
        errors["min"] = range_error
        errors["max"] = range_error
        return errors
    band_error = validate_comfort_band(set_point, minimum, maximum)
    if band_error:
        errors["set_point"] = band_error
        if set_point > maximum:
            errors["max"] = band_error
        elif set_point < minimum:
            errors["min"] = band_error
    return errors


def validate_room_comfort_override(
    room: ZoningRoom,
    global_options: GlobalOptions,
    field: str,
    value: float | InheritTriState,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Validate a room after applying one comfort override without persisting it.

    Min and max are checked against the field being written so a zone editor can
    widen the band one ``number.set_value`` at a time. Set-point still requires
    the full min ≤ set-point ≤ max band.
    """
    overrides = room.inheritable_overrides
    previous = getattr(overrides, field)
    set_comfort_override(room, field, value)
    try:
        targets = effective_comfort_targets(room, global_options, zone=zone)
        range_error = validate_min_max_range(targets["min"], targets["max"])
        if range_error:
            return {"min": range_error, "max": range_error}
        if field == "min":
            if targets["min"] > targets["set_point"]:
                return {
                    "set_point": "comfort_band_invalid",
                    "min": "comfort_band_invalid",
                }
            return {}
        if field == "max":
            if targets["max"] < targets["set_point"]:
                return {
                    "set_point": "comfort_band_invalid",
                    "max": "comfort_band_invalid",
                }
            return {}
        return validate_room_comfort_targets(
            targets["set_point"],
            targets["min"],
            targets["max"],
        )
    finally:
        setattr(overrides, field, previous)


def validate_room_config(
    room: ZoningRoom,
    global_options: GlobalOptions | None = None,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Validate a room configuration."""
    errors: dict[str, str] = {}
    if not room_has_vent_or_sensor(room):
        errors["base"] = "room_needs_vent_or_sensor"

    if global_options is None:
        return errors

    targets = effective_comfort_targets(room, global_options, zone=zone)
    errors.update(
        validate_room_comfort_targets(
            targets["set_point"],
            targets["min"],
            targets["max"],
        )
    )
    return errors


def parse_vent_rows(user_input: dict[str, Any]) -> list[dict[str, str]]:
    """Parse vent registration rows from config flow input."""
    from .vent_fields import (
        MAX_VENTS_PER_ROOM,
        read_vent_entity,
        read_vent_type,
    )

    vents: list[dict[str, str]] = []
    vent_count = int(user_input.get("vent_count", 0) or 0)
    for index in range(min(vent_count, MAX_VENTS_PER_ROOM)):
        entity_id = read_vent_entity(user_input, index) or ""
        vent_type = read_vent_type(user_input, index) or "smart"
        if vent_type != "manual" and not entity_id:
            continue
        if vent_type == "manual" and not entity_id:
            # Manual vents are auto-named; still register a row.
            pass
        row: dict[str, str] = {
            "entity_id": entity_id,
            "vent_zoning_type": vent_type,
            "name": f"vent_{index + 1}",
        }
        vents.append(row)
    single_entity = user_input.get("vent_entity_id")
    if single_entity:
        single_type = user_input.get("vent_zoning_type") or "smart"
        row = {
            "entity_id": single_entity,
            "vent_zoning_type": single_type,
            "name": f"vent_{len(vents) + 1}",
        }
        vents.append(row)
    return vents


def uniqueness_errors_for_zone(
    *,
    area_id: str | None,
    climate_entity_id: str | None,
    zones: dict[str, ThermostatZone],
    exclude_zone_id: str | None = None,
) -> dict[str, str]:
    """Reject duplicate zone area or climate among zones."""
    errors: dict[str, str] = {}
    for zone_id, zone in zones.items():
        if exclude_zone_id and zone_id == exclude_zone_id:
            continue
        if area_id and zone.area_id and zone.area_id == area_id:
            errors["Home Assistant area"] = "already_in_use"
        if (
            climate_entity_id
            and zone.climate_entity_id
            and zone.climate_entity_id == climate_entity_id
        ):
            errors["climate_entity"] = "already_in_use"
    return errors


def uniqueness_errors_for_room(
    room: ZoningRoom,
    *,
    rooms: dict[str, ZoningRoom],
    exclude_room_id: str | None = None,
) -> dict[str, str]:
    """Reject duplicate room area, temp, set-point climate, or vent entities."""
    errors: dict[str, str] = {}
    for room_id, other in rooms.items():
        if exclude_room_id and room_id == exclude_room_id:
            continue
        if room.area_id and other.area_id and room.area_id == other.area_id:
            errors["Home Assistant area"] = "already_in_use"
        if (
            room.temperature_entity_id
            and other.temperature_entity_id
            and room.temperature_entity_id == other.temperature_entity_id
        ):
            errors["temperature_entity_id"] = "already_in_use"
        if (
            room.set_point_source_entity_id
            and other.set_point_source_entity_id
            and room.set_point_source_entity_id == other.set_point_source_entity_id
        ):
            errors["set_point_source_entity_id"] = "already_in_use"
        other_vents = {
            vent.entity_id
            for vent in other.vents
            if vent.entity_id and vent.vent_zoning_type != VentZoningType.MANUAL
        }
        for vent in room.vents:
            if (
                vent.entity_id
                and vent.vent_zoning_type != VentZoningType.MANUAL
                and vent.entity_id in other_vents
            ):
                errors["base"] = "vent_already_in_use"
                break
    # Within-room vent duplicates
    seen: set[str] = set()
    for vent in room.vents:
        if not vent.entity_id or vent.vent_zoning_type == VentZoningType.MANUAL:
            continue
        if vent.entity_id in seen:
            errors["base"] = "vent_already_in_use"
            break
        seen.add(vent.entity_id)
    return errors
