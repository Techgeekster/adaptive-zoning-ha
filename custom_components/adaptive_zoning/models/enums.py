"""Enumerations for Flair Vent Zoning."""

from __future__ import annotations

from enum import StrEnum


class VentPosition(StrEnum):
    """Commanded or reported vent damper position."""

    OPEN = "open"
    HALF = "half"
    CLOSED = "closed"
    OBSTRUCTED = "obstructed"


class VentZoningType(StrEnum):
    """Whether a vent is Flair-smart or user-maintained manual."""

    SMART = "smart"
    MANUAL = "manual"


class RoomRole(StrEnum):
    """Derived room role for control prioritization."""

    ACTUATOR = "actuator"
    DEMAND = "demand"
    BALANCED = "balanced"
    MANUAL_ONLY = "manual_only"


class OpenResponse(StrEnum):
    """Window/door open response behavior."""

    NONE = "none"
    SUSPEND_ZONE = "suspend_zone"
    SUSPEND_ROOM = "suspend_room"
    FAN_ONLY = "fan_only"


class HvacMode(StrEnum):
    """Zone HVAC operating mode."""

    HEAT = "heat"
    COOL = "cool"
    HEAT_COOL = "heat_cool"
    OFF = "off"
    FAN = "fan"
    ECO = "eco"


class ActiveReason(StrEnum):
    """Why a room is in active mode."""

    SCHEDULE = "schedule"
    MOTION = "motion"
    USER = "user"
    USER_SET_POINT_CHANGE = "user_set_point_change"
    USER_HVAC_MODE_CHANGE = "user_hvac_mode_change"
    AUTOMATION = "automation"
    MANUAL_OVERRIDE = "manual_override"


class ComfortState(StrEnum):
    """Room comfort relative to set-point band and absolute min/max."""

    AT_TARGET = "at_target"
    ABOVE_TARGET = "above_target"
    UNDER_TARGET = "under_target"
    MIN_VIOLATION = "min_violation"
    MAX_VIOLATION = "max_violation"


class InheritTriState(StrEnum):
    """Inherit global default or explicit enabled/disabled."""

    INHERIT = "inherit"
    ENABLED = "enabled"
    DISABLED = "disabled"


class SuspendZoneThermostatMode(StrEnum):
    """Zone thermostat suspend behavior during open-response."""

    OFF = "off"
    FAN = "fan"


class HvacAction(StrEnum):
    """Observed HVAC action for runtime tracking."""

    OFF = "off"
    HEATING = "heating"
    COOLING = "cooling"
    FAN = "fan"
    IDLE = "idle"


class EcoStatus(StrEnum):
    """Eco-mode evaluation result."""

    ACTIVE = "active"
    SKIPPED = "skipped"
    UNAVAILABLE = "unavailable"


class UserThermostatOverrideTrigger(StrEnum):
    """What the user changed on the zone thermostat."""

    TEMPERATURE = "temperature"
    MODE = "mode"
    BOTH = "both"
