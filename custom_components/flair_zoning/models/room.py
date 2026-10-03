"""Zoning room models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .enums import (
    ActiveReason,
    ComfortState,
    InheritTriState,
    OpenResponse,
    RoomRole,
    VentPosition,
    VentZoningType,
)


@dataclass
class ZoningVent:
    """Registered supply vent on a room."""

    entity_id: str
    name: str | None = None
    vent_zoning_type: VentZoningType = VentZoningType.SMART
    position: VentPosition = VentPosition.OPEN
    obstructed_overlay: bool = False
    duct_pressure_entity_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "entity_id": self.entity_id,
            "name": self.name,
            "vent_zoning_type": str(self.vent_zoning_type),
            "position": str(self.position),
            "obstructed_overlay": self.obstructed_overlay,
            "duct_pressure_entity_id": self.duct_pressure_entity_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoningVent:
        """Deserialize from Store dict."""
        return cls(
            entity_id=data["entity_id"],
            name=data.get("name"),
            vent_zoning_type=VentZoningType(
                data.get("vent_zoning_type", VentZoningType.SMART)
            ),
            position=VentPosition(data.get("position", VentPosition.OPEN)),
            obstructed_overlay=bool(data.get("obstructed_overlay", False)),
            duct_pressure_entity_id=data.get("duct_pressure_entity_id"),
        )


@dataclass
class WindowDoorSensor:
    """Window or door sensor with optional open-response override."""

    entity_id: str
    open_response_override: OpenResponse | str = "inherit_room"

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "entity_id": self.entity_id,
            "open_response_override": str(self.open_response_override),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WindowDoorSensor:
        """Deserialize from Store dict."""
        override = data.get("open_response_override", "inherit_room")
        if override == "inherit_room":
            parsed: OpenResponse | str = "inherit_room"
        else:
            parsed = OpenResponse(override)
        return cls(entity_id=data["entity_id"], open_response_override=parsed)


@dataclass
class RoomInheritableOverrides:
    """Per-room inherit/custom overrides for global defaults."""

    set_point_threshold: InheritTriState | float = InheritTriState.INHERIT
    inactive_set_point_threshold: InheritTriState | float = InheritTriState.INHERIT
    set_point: InheritTriState | float = InheritTriState.INHERIT
    min: InheritTriState | float = InheritTriState.INHERIT
    max: InheritTriState | float = InheritTriState.INHERIT
    eco_mode: InheritTriState = InheritTriState.INHERIT
    sensor_fallback: InheritTriState = InheritTriState.INHERIT
    vent_fallback: InheritTriState = InheritTriState.INHERIT
    motion_timeout_minutes: InheritTriState | int = InheritTriState.INHERIT
    open_window_door_response: InheritTriState | OpenResponse = InheritTriState.INHERIT
    motion_entity_ids_source: str = "inherit"
    entry_entity_ids_source: str = "inherit"

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "set_point_threshold": (
                str(self.set_point_threshold)
                if isinstance(self.set_point_threshold, InheritTriState)
                else self.set_point_threshold
            ),
            "inactive_set_point_threshold": (
                str(self.inactive_set_point_threshold)
                if isinstance(self.inactive_set_point_threshold, InheritTriState)
                else self.inactive_set_point_threshold
            ),
            "set_point": (
                str(self.set_point)
                if isinstance(self.set_point, InheritTriState)
                else self.set_point
            ),
            "min": (
                str(self.min) if isinstance(self.min, InheritTriState) else self.min
            ),
            "max": (
                str(self.max) if isinstance(self.max, InheritTriState) else self.max
            ),
            "eco_mode": str(self.eco_mode),
            "sensor_fallback": str(self.sensor_fallback),
            "vent_fallback": str(self.vent_fallback),
            "motion_timeout_minutes": (
                str(self.motion_timeout_minutes)
                if isinstance(self.motion_timeout_minutes, InheritTriState)
                else self.motion_timeout_minutes
            ),
            "open_window_door_response": (
                str(self.open_window_door_response)
                if isinstance(self.open_window_door_response, InheritTriState)
                else str(self.open_window_door_response)
            ),
            "motion_entity_ids_source": self.motion_entity_ids_source,
            "entry_entity_ids_source": self.entry_entity_ids_source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoomInheritableOverrides:
        """Deserialize from Store dict."""

        def _inherit_or_value(
            raw: Any, enum_cls: type[InheritTriState]
        ) -> InheritTriState:
            if raw in (None, "inherit"):
                return InheritTriState.INHERIT
            return enum_cls(raw)

        threshold = data.get("set_point_threshold", "inherit")
        inactive_threshold = data.get("inactive_set_point_threshold", "inherit")
        set_point = data.get("set_point", "inherit")
        minimum = data.get("min", "inherit")
        maximum = data.get("max", "inherit")
        motion_timeout = data.get("motion_timeout_minutes", "inherit")
        open_response = data.get("open_window_door_response", "inherit")

        def _inherit_or_float(raw: Any) -> InheritTriState | float:
            if raw in (None, "inherit"):
                return InheritTriState.INHERIT
            if isinstance(raw, (int, float)):
                return float(raw)
            return InheritTriState.INHERIT

        return cls(
            set_point_threshold=(
                InheritTriState.INHERIT
                if threshold == "inherit"
                else float(threshold)
                if isinstance(threshold, (int, float))
                else _inherit_or_value(threshold, InheritTriState)
            ),
            inactive_set_point_threshold=(
                InheritTriState.INHERIT
                if inactive_threshold == "inherit"
                else float(inactive_threshold)
                if isinstance(inactive_threshold, (int, float))
                else _inherit_or_value(inactive_threshold, InheritTriState)
            ),
            set_point=_inherit_or_float(set_point),
            min=_inherit_or_float(minimum),
            max=_inherit_or_float(maximum),
            eco_mode=_inherit_or_value(data.get("eco_mode"), InheritTriState),
            sensor_fallback=_inherit_or_value(
                data.get("sensor_fallback"), InheritTriState
            ),
            vent_fallback=_inherit_or_value(data.get("vent_fallback"), InheritTriState),
            motion_timeout_minutes=(
                InheritTriState.INHERIT
                if motion_timeout == "inherit"
                else int(motion_timeout)
                if isinstance(motion_timeout, (int, float))
                else _inherit_or_value(motion_timeout, InheritTriState)
            ),
            open_window_door_response=(
                InheritTriState.INHERIT
                if open_response == "inherit"
                else OpenResponse(open_response)
            ),
            motion_entity_ids_source=str(
                data.get("motion_entity_ids_source", "inherit")
            ),
            entry_entity_ids_source=str(data.get("entry_entity_ids_source", "inherit")),
        )


@dataclass
class RoomPersistedRuntime:
    """Mid-cycle room flags Store-backed across restarts (FR-015g / FR-015j / FR-015l)."""

    schedule_override_active: bool = False
    override_eco_mode_active: bool = False
    # ISO timestamp when user Active / set-point hold started (timeout clock).
    active_hold_at: str | None = None
    # Last applied schedule block — avoids re-applying on HA restart (FR-015g).
    current_schedule_block_id: str | None = None
    # Room active snapshot — restored on startup before schedule runs.
    active: bool = False
    active_reason: str | None = None
    # Smart vent entity_id → locked position (open/half/closed).
    vent_position_overrides: dict[str, str] = field(default_factory=dict)
    # Smart vent entity_id → ISO start stamp for timeout.
    vent_position_override_at: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "schedule_override_active": self.schedule_override_active,
            "override_eco_mode_active": self.override_eco_mode_active,
            "active_hold_at": self.active_hold_at,
            "current_schedule_block_id": self.current_schedule_block_id,
            "active": self.active,
            "active_reason": self.active_reason,
            "vent_position_overrides": dict(self.vent_position_overrides),
            "vent_position_override_at": dict(self.vent_position_override_at),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> RoomPersistedRuntime:
        """Deserialize from Store dict."""
        raw = data or {}
        overrides_raw = raw.get("vent_position_overrides") or {}
        stamps_raw = raw.get("vent_position_override_at") or {}
        return cls(
            schedule_override_active=bool(raw.get("schedule_override_active", False)),
            override_eco_mode_active=bool(raw.get("override_eco_mode_active", False)),
            active_hold_at=raw.get("active_hold_at"),
            current_schedule_block_id=raw.get("current_schedule_block_id"),
            active=bool(raw.get("active", False)),
            active_reason=raw.get("active_reason"),
            vent_position_overrides={
                str(k): str(v) for k, v in overrides_raw.items() if v is not None
            },
            vent_position_override_at={
                str(k): str(v) for k, v in stamps_raw.items() if v is not None
            },
        )


@dataclass
class ZoningRoom:
    """Zoning room linked to a Home Assistant area."""

    room_id: str
    area_id: str
    zone_id: str
    name: str
    role: RoomRole = RoomRole.BALANCED
    vents: list[ZoningVent] = field(default_factory=list)
    temperature_entity_id: str | None = None
    set_point_source_entity_id: str | None = None
    humidity_entity_id: str | None = None
    motion_entity_ids: list[str] = field(default_factory=list)
    window_door_sensors: list[WindowDoorSensor] = field(default_factory=list)
    set_point: float | None = None
    min: float | None = None
    max: float | None = None
    schedule_id: str | None = None
    motion_enabled: bool = False
    connection_lost_script_entity_id: str | None = None
    active: bool = False
    active_reason: ActiveReason | None = None
    comfort_state: ComfortState = ComfortState.AT_TARGET
    inheritable_overrides: RoomInheritableOverrides = field(
        default_factory=RoomInheritableOverrides
    )
    runtime_state: RoomPersistedRuntime = field(default_factory=RoomPersistedRuntime)
    sort_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "room_id": self.room_id,
            "area_id": self.area_id,
            "zone_id": self.zone_id,
            "name": self.name,
            "role": str(self.role),
            "vents": [vent.to_dict() for vent in self.vents],
            "temperature_entity_id": self.temperature_entity_id,
            "set_point_source_entity_id": self.set_point_source_entity_id,
            "humidity_entity_id": self.humidity_entity_id,
            "motion_entity_ids": list(self.motion_entity_ids),
            "window_door_sensors": [
                sensor.to_dict() for sensor in self.window_door_sensors
            ],
            "set_point": self.set_point,
            "min": self.min,
            "max": self.max,
            "schedule_id": self.schedule_id,
            "motion_enabled": self.motion_enabled,
            "connection_lost_script_entity_id": self.connection_lost_script_entity_id,
            "active": self.active,
            "active_reason": (
                str(self.active_reason) if self.active_reason is not None else None
            ),
            "comfort_state": str(self.comfort_state),
            "inheritable_overrides": self.inheritable_overrides.to_dict(),
            "runtime_state": self.runtime_state.to_dict(),
            "sort_index": self.sort_index,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoningRoom:
        """Deserialize from Store dict."""
        overrides = RoomInheritableOverrides.from_dict(
            data.get("inheritable_overrides", {})
        )
        # Legacy rows stored comfort targets on the room root; treat as custom overrides.
        for field in ("set_point", "min", "max"):
            legacy = data.get(field)
            if (
                legacy is not None
                and getattr(overrides, field) == InheritTriState.INHERIT
            ):
                setattr(overrides, field, float(legacy))

        motion_entity_ids = list(data.get("motion_entity_ids", []))
        window_door_sensors = [
            WindowDoorSensor.from_dict(sensor)
            for sensor in data.get("window_door_sensors", [])
        ]
        if motion_entity_ids and overrides.motion_entity_ids_source == "inherit":
            overrides.motion_entity_ids_source = "custom"
        if window_door_sensors and overrides.entry_entity_ids_source == "inherit":
            overrides.entry_entity_ids_source = "custom"

        return cls(
            room_id=data["room_id"],
            area_id=data.get("area_id", ""),
            zone_id=data.get("zone_id", ""),
            name=data.get("name", ""),
            role=RoomRole(data.get("role", RoomRole.BALANCED)),
            vents=[ZoningVent.from_dict(vent) for vent in data.get("vents", [])],
            temperature_entity_id=data.get("temperature_entity_id"),
            set_point_source_entity_id=data.get("set_point_source_entity_id"),
            humidity_entity_id=data.get("humidity_entity_id"),
            motion_entity_ids=motion_entity_ids,
            window_door_sensors=window_door_sensors,
            set_point=data.get("set_point"),
            min=data.get("min"),
            max=data.get("max"),
            schedule_id=data.get("schedule_id"),
            motion_enabled=bool(data.get("motion_enabled", False)),
            connection_lost_script_entity_id=data.get(
                "connection_lost_script_entity_id"
            ),
            active=bool(data.get("active", False)),
            active_reason=(
                ActiveReason(data["active_reason"])
                if data.get("active_reason")
                else None
            ),
            comfort_state=ComfortState(
                data.get("comfort_state", ComfortState.AT_TARGET)
            ),
            inheritable_overrides=overrides,
            runtime_state=RoomPersistedRuntime.from_dict(data.get("runtime_state")),
            sort_index=int(data.get("sort_index", 0) or 0),
        )
