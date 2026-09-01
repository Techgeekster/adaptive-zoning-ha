"""Short display names for entities shown under room/zone devices."""

from __future__ import annotations

ROOM_NUMBER_NAMES = {
    "set_point": "Set point",
    "min": "Min",
    "max": "Max",
    "set_point_threshold_custom": "Active set point threshold",
    "inactive_set_point_threshold_custom": "Inactive set point threshold",
}

ROOM_SELECT_NAMES = {
    "set_point_source": "Set point source",
    "min_source": "Min source",
    "max_source": "Max source",
    "sensor_fallback": "Sensor fallback",
    "vent_fallback": "Vent fallback",
    "open_response": "Open response",
    "set_point_threshold": "Active set point threshold source",
    "inactive_set_point_threshold": "Inactive set point threshold source",
    "motion_timeout": "Motion timeout",
    "motion_entity_source": "Motion sensors source",
    "entry_entity_source": "Entry sensors source",
}


def room_number_display_name(field: str) -> str:
    """Return the entity name shown under a room device."""
    return ROOM_NUMBER_NAMES[field]


def room_select_display_name(field: str) -> str:
    """Return the entity name shown under a room device."""
    return ROOM_SELECT_NAMES[field]


ZONE_NUMBER_NAMES = {
    "max_restriction_ratio": "Max restriction ratio",
    "set_point_threshold": "Active set point threshold",
    "inactive_set_point_threshold": "Inactive set point threshold",
    "eco_adjustment_period_minutes": "Eco adjustment period",
    "default_set_point": "Default set point",
    "default_min": "Default min",
    "default_max": "Default max",
}

ZONE_SELECT_NAMES = {
    "hvac_mode": "HVAC mode",
    "max_restriction_ratio_source": "Max restriction ratio source",
    "set_point_threshold_source": "Active set point threshold source",
    "inactive_set_point_threshold_source": "Inactive set point threshold source",
    "eco_adjustment_period_minutes_source": "Eco adjustment period source",
    "sensor_fallback": "Sensor fallback",
    "vent_fallback": "Vent fallback",
    "open_response": "Open response",
    "suspend_zone_mode": "Suspend zone thermostat mode",
    "motion_entity_source": "Motion sensors source",
    "entry_entity_source": "Entry sensors source",
}


def zone_number_display_name(field: str) -> str:
    """Return the entity name shown under a zone device."""
    return ZONE_NUMBER_NAMES[field]


def zone_select_display_name(field: str) -> str:
    """Return the entity name shown under a zone device."""
    return ZONE_SELECT_NAMES[field]
