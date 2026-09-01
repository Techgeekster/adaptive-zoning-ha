"""Effective room comfort targets with Global → Zone → Room defaults."""

from __future__ import annotations

from ..models import InheritTriState, ZoningRoom
from ..models.global_options import GlobalOptions
from ..models.zone import ThermostatZone
from .inherit import (
    effective_comfort_targets as _effective_comfort_targets,
    effective_comfort_value as _effective_comfort_value,
    effective_inactive_set_point_threshold as _effective_inactive_set_point_threshold,
    effective_set_point_threshold as _effective_set_point_threshold,
    effective_zone_float,
)
from .temperature import format_comfort_temperature

COMFORT_FIELDS = ("set_point", "min", "max")


def comfort_global_display(global_options: GlobalOptions, field: str) -> str:
    """Format a global comfort default for UI labels."""
    value = getattr(global_options, f"default_{field}")
    return format_comfort_temperature(value, global_options.temperature_unit)


def comfort_zone_display(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
    field: str,
) -> str:
    """Format zone-effective comfort default for UI labels."""
    value = effective_zone_float(
        zone, global_options, field, f"default_{field}"
    )
    return format_comfort_temperature(value, global_options.temperature_unit)


def comfort_source_select_labels(
    global_options: GlobalOptions,
    field: str,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Inherit/custom option labels for comfort source selects."""
    parent_label = comfort_zone_display(zone, global_options, field)
    return {
        "inherit": f"Inherit from zone ({parent_label})",
        "custom": "Override",
    }


def resolve_inherit_float(
    value: InheritTriState | float,
    global_value: float,
) -> float:
    """Return the room override or the parent default (legacy two-arg helper)."""
    if value == InheritTriState.INHERIT:
        return global_value
    return float(value)


def effective_comfort_value(
    room: ZoningRoom,
    global_options: GlobalOptions,
    field: str,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Return effective set_point, min, or max for a room."""
    return _effective_comfort_value(room, global_options, field, zone=zone)


def effective_comfort_targets(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, float]:
    """Return effective set_point, min, and max for a room."""
    return _effective_comfort_targets(room, global_options, zone=zone)


def comfort_override_is_custom(
    room: ZoningRoom,
    field: str,
) -> bool:
    """Return True when the room uses a custom comfort override."""
    value = getattr(room.inheritable_overrides, field)
    return value != InheritTriState.INHERIT


def normalize_comfort_source_option(
    option: str,
    global_options: GlobalOptions,
    field: str,
    *,
    zone: ThermostatZone | None = None,
) -> str:
    """Map raw or translated inherit/custom options to canonical values."""
    labels = comfort_source_select_labels(global_options, field, zone=zone)
    if option in ("inherit", labels["inherit"]):
        return "inherit"
    if option in ("custom", labels["custom"]):
        return "custom"
    if isinstance(option, str):
        if option.startswith("Inherit from"):
            return "inherit"
        if option.startswith("Override"):
            return "custom"
    return option


def apply_comfort_source_option(
    room: ZoningRoom,
    global_options: GlobalOptions,
    field: str,
    option: str,
    *,
    zone: ThermostatZone | None = None,
) -> None:
    """Switch set_point/min/max between inherit and a frozen custom value."""
    choice = normalize_comfort_source_option(
        option, global_options, field, zone=zone
    )
    overrides = room.inheritable_overrides
    if choice == "inherit":
        setattr(overrides, field, InheritTriState.INHERIT)
        return
    if choice == "custom":
        setattr(
            overrides,
            field,
            float(effective_comfort_value(room, global_options, field, zone=zone)),
        )
        return


def effective_set_point_threshold(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Return effective active-room set-point threshold."""
    return _effective_set_point_threshold(room, global_options, zone=zone)


def effective_inactive_set_point_threshold(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Return effective inactive-room set-point threshold."""
    return _effective_inactive_set_point_threshold(room, global_options, zone=zone)


def threshold_source_select_labels(
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Inherit/custom option labels for active set-point threshold selects."""
    parent = effective_zone_float(
        zone, global_options, "set_point_threshold", "set_point_threshold"
    )
    return {
        "inherit": f"Inherit from zone ({parent:g})",
        "custom": "Override",
    }


def inactive_threshold_source_select_labels(
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Inherit/custom option labels for inactive set-point threshold selects."""
    parent = effective_zone_float(
        zone,
        global_options,
        "inactive_set_point_threshold",
        "inactive_set_point_threshold",
    )
    return {
        "inherit": f"Inherit from zone ({parent:g})",
        "custom": "Override",
    }


def normalize_threshold_source_option(
    option: str,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
    inactive: bool = False,
) -> str:
    """Map raw or translated threshold source options to canonical values."""
    labels = (
        inactive_threshold_source_select_labels(global_options, zone=zone)
        if inactive
        else threshold_source_select_labels(global_options, zone=zone)
    )
    if option in ("inherit", labels["inherit"]):
        return "inherit"
    if option in ("custom", labels["custom"]):
        return "custom"
    if isinstance(option, str):
        if option.startswith("Inherit from"):
            return "inherit"
        if option.startswith("Override"):
            return "custom"
    return option


def apply_threshold_source_option(
    room: ZoningRoom,
    global_options: GlobalOptions,
    option: str,
    *,
    zone: ThermostatZone | None = None,
    inactive: bool = False,
) -> None:
    """Switch set-point threshold between inherit and a frozen custom value."""
    choice = normalize_threshold_source_option(
        option, global_options, zone=zone, inactive=inactive
    )
    overrides = room.inheritable_overrides
    field = "inactive_set_point_threshold" if inactive else "set_point_threshold"
    if choice == "inherit":
        setattr(overrides, field, InheritTriState.INHERIT)
        return
    if choice == "custom":
        effective = (
            effective_inactive_set_point_threshold
            if inactive
            else effective_set_point_threshold
        )
        setattr(overrides, field, effective(room, global_options, zone=zone))


def set_comfort_override(
    room: ZoningRoom,
    field: str,
    value: float | InheritTriState,
) -> None:
    """Set a room comfort field to inherit or a custom value."""
    setattr(room.inheritable_overrides, field, value)


def set_threshold_override(room: ZoningRoom, value: float) -> None:
    """Set a custom active-room set-point threshold override."""
    room.inheritable_overrides.set_point_threshold = float(value)


def set_inactive_threshold_override(room: ZoningRoom, value: float) -> None:
    """Set a custom inactive-room set-point threshold override."""
    room.inheritable_overrides.inactive_set_point_threshold = float(value)


def apply_threshold_number_change(
    room: ZoningRoom,
    global_options: GlobalOptions,
    value: float,
    *,
    zone: ThermostatZone | None = None,
    inactive: bool = False,
) -> None:
    """Keep inherit when the number matches the parent; otherwise override."""
    field = "inactive_set_point_threshold" if inactive else "set_point_threshold"
    parent = effective_zone_float(zone, global_options, field, field)
    if abs(float(value) - float(parent)) < 1e-9:
        setattr(room.inheritable_overrides, field, InheritTriState.INHERIT)
        return
    if inactive:
        set_inactive_threshold_override(room, float(value))
    else:
        set_threshold_override(room, float(value))
