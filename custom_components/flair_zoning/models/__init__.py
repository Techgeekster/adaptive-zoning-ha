"""Domain models for Flair Vent Zoning."""

from __future__ import annotations

from .enums import (
    ActiveReason,
    ComfortState,
    EcoStatus,
    HvacAction,
    HvacMode,
    InheritTriState,
    OpenResponse,
    RoomRole,
    SuspendZoneThermostatMode,
    UserThermostatOverrideTrigger,
    VentPosition,
    VentZoningType,
)
from .global_options import GlobalOptions
from .room import (
    RoomInheritableOverrides,
    RoomPersistedRuntime,
    WindowDoorSensor,
    ZoningRoom,
    ZoningVent,
)
from .room_runtime import RoomRuntimeState
from .schedule import RoomSchedule, ScheduleBlock, SchedulePreset
from .zone import RuntimeState, ThermostatZone, ZoneSchedule
from .zone_overrides import ZoneInheritableOverrides

__all__ = [
    "ActiveReason",
    "ComfortState",
    "EcoStatus",
    "GlobalOptions",
    "HvacAction",
    "HvacMode",
    "InheritTriState",
    "OpenResponse",
    "RoomInheritableOverrides",
    "RoomPersistedRuntime",
    "RoomRole",
    "RoomRuntimeState",
    "RoomSchedule",
    "RuntimeState",
    "ScheduleBlock",
    "SchedulePreset",
    "SuspendZoneThermostatMode",
    "ThermostatZone",
    "UserThermostatOverrideTrigger",
    "VentPosition",
    "VentZoningType",
    "WindowDoorSensor",
    "ZoneInheritableOverrides",
    "ZoneSchedule",
    "ZoningRoom",
    "ZoningVent",
]
