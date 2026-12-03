"""Display labels for room inherit/custom select entities."""

from __future__ import annotations

from ..models import InheritTriState, OpenResponse, ThermostatZone
from ..models.global_options import GlobalOptions
from .comfort import (
    comfort_source_select_labels,
    inactive_threshold_source_select_labels,
    threshold_source_select_labels,
)
from .inherit import resolve_tri_chain, zone_overrides

COMFORT_SOURCE_FIELD_MAP = {
    "set_point_source": "set_point",
    "min_source": "min",
    "max_source": "max",
}

CONFIG_FLOW_INHERIT_FIELD_MAP = {
    "sensor_fallback": "sensor_fallback",
    "vent_fallback": "vent_fallback",
    "open_window_door_response": "open_response",
    "motion_timeout_minutes": "motion_timeout",
    "eco_mode": "eco_mode",
}


def _select_label_field(field: str) -> str:
    """Map config-flow or entity field names to label helpers."""
    return CONFIG_FLOW_INHERIT_FIELD_MAP.get(field, field)


def _tri_state_inherit_labels(
    global_options: GlobalOptions,
    default_attr: str,
    *,
    zone: ThermostatZone | None = None,
    zone_field: str | None = None,
    value_labels: dict[str, str] | None = None,
) -> dict[str, str]:
    zone_val = (
        getattr(zone_overrides(zone), zone_field or default_attr)
        if zone_field
        else InheritTriState.INHERIT
    )
    parent = resolve_tri_chain(
        InheritTriState.INHERIT,
        InheritTriState(zone_val)
        if zone_val in {state.value for state in InheritTriState}
        else InheritTriState.INHERIT,
        getattr(global_options, default_attr),
    )
    labels = value_labels or {"enabled": "enabled", "disabled": "disabled"}
    parent_label = labels.get(str(parent), str(parent))
    return {
        "inherit": f"Inherit from zone ({parent_label})",
        "enabled": labels["enabled"],
        "disabled": labels["disabled"],
    }


def room_inherit_select_labels(
    field: str,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, str]:
    """Map canonical select values to user-facing option labels."""
    label_field = _select_label_field(field)
    if label_field in COMFORT_SOURCE_FIELD_MAP:
        return comfort_source_select_labels(
            global_options,
            COMFORT_SOURCE_FIELD_MAP[label_field],
            zone=zone,
        )
    if label_field == "set_point_threshold":
        return threshold_source_select_labels(global_options, zone=zone)
    if label_field == "inactive_set_point_threshold":
        return inactive_threshold_source_select_labels(global_options, zone=zone)
    if label_field == "sensor_fallback":
        return _tri_state_inherit_labels(
            global_options,
            "sensor_fallback_default",
            zone=zone,
            zone_field="sensor_fallback",
            value_labels={
                "enabled": "Open vents",
                "disabled": "Half-open vents",
            },
        )
    if label_field == "vent_fallback":
        return _tri_state_inherit_labels(
            global_options,
            "vent_fallback_default",
            zone=zone,
            zone_field="vent_fallback",
            value_labels={
                "enabled": "Open remaining vents",
                "disabled": "Half-open remaining vents",
            },
        )
    if label_field == "eco_mode":
        return _tri_state_inherit_labels(
            global_options,
            "eco_mode_default",
            zone=zone,
            zone_field="eco_mode",
        )
    if label_field == "open_response":
        from .inherit import is_inherit

        zone_val = zone_overrides(zone).open_window_door_response
        if not is_inherit(zone_val) and isinstance(zone_val, OpenResponse):
            parent = zone_val
        else:
            parent = global_options.open_window_door_response_default
        labels = {"inherit": f"Inherit from zone ({parent})"}
        labels.update({response.value: response.value for response in OpenResponse})
        return labels
    if label_field == "motion_timeout":
        from .inherit import is_inherit

        zone_val = zone_overrides(zone).motion_timeout_minutes
        if not is_inherit(zone_val) and isinstance(zone_val, int):
            parent_minutes = zone_val
        else:
            parent_minutes = global_options.motion_timeout_minutes_default
        labels = {"inherit": f"Inherit from zone ({parent_minutes} min)"}
        for minutes in ("15", "30", "45", "60", "90", "120"):
            labels[minutes] = f"{minutes} minutes"
        return labels
    if label_field in ("motion_entity_source", "entry_entity_source"):
        from .sensors import _zone_motion_entity_ids, _zone_window_door_sensors

        if label_field == "motion_entity_source":
            count = len(_zone_motion_entity_ids(zone))
        else:
            count = len(_zone_window_door_sensors(zone))
        parent = f"{count} sensor{'s' if count != 1 else ''}" if count else "none"
        return {
            "inherit": f"Inherit from zone ({parent})",
            "custom": "Override",
        }
    raise ValueError(f"Unknown inherit select field: {field}")


def room_inherit_select_options(
    field: str,
    global_options: GlobalOptions,
    *,
    canonical_order: list[str],
    zone: ThermostatZone | None = None,
) -> list[str]:
    """Ordered display labels for a room inherit select."""
    labels = room_inherit_select_labels(field, global_options, zone=zone)
    return [labels[canonical] for canonical in canonical_order]


def normalize_room_inherit_select_option(
    field: str,
    option: str,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> str:
    """Map a display label (or canonical value) back to canonical storage."""
    labels = room_inherit_select_labels(field, global_options, zone=zone)
    if option in labels:
        return option
    for canonical, label in labels.items():
        if option == label:
            return canonical
    return option


def config_flow_inherit_select_selector(
    field: str,
    global_options: GlobalOptions,
    *,
    canonical_order: list[str],
    zone: ThermostatZone | None = None,
):
    """Build a config-flow inherit select with zone/global default labels."""
    from homeassistant.helpers.selector import (
        SelectOptionDict,
        SelectSelector,
        SelectSelectorConfig,
        SelectSelectorMode,
    )

    labels = room_inherit_select_labels(field, global_options, zone=zone)
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=canonical, label=labels[canonical])
                for canonical in canonical_order
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )
