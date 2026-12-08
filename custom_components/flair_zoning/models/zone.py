"""Thermostat zone models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .enums import EcoStatus, HvacAction, HvacMode, SuspendZoneThermostatMode
from .room import WindowDoorSensor
from .schedule import ScheduleBlock
from .zone_overrides import ZoneInheritableOverrides


@dataclass
class RuntimeState:
    """Transient zone runtime mirrored to entities."""

    user_thermostat_override_active: bool = False
    user_thermostat_override_trigger: str | None = None
    user_thermostat_override_at: str | None = None
    hvac_action: HvacAction = HvacAction.IDLE
    hvac_action_tracked_at: str | None = None
    runtime_heating_hours: float = 0.0
    runtime_cooling_hours: float = 0.0
    runtime_fan_hours: float = 0.0
    runtime_eco_hours: float = 0.0
    runtime_idle_hours: float = 0.0
    runtime_off_hours: float = 0.0
    eco_status: EcoStatus = EcoStatus.SKIPPED
    open_response_active: bool = False
    open_response_saved_hvac_mode: str | None = None
    open_response_applied_mode: str | None = None
    hvac_clash_active: bool = False
    safety_status: str | None = None
    demand_call_active: bool = False
    saved_target_temperature: float | None = None
    saved_target_temp_high: float | None = None
    saved_target_temp_low: float | None = None
    fan_hold_until: str | None = None
    fan_hold_previous_mode: str | None = None
    user_fan_override_active: bool = False
    schedule_fan_active: bool = False
    schedule_fan_previous_mode: str | None = None
    schedule_off_active: bool = False
    schedule_off_previous_mode: str | None = None
    history_sync_at: str | None = None
    history_sync_range: str | None = None
    history_daily_hours: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "user_thermostat_override_active": self.user_thermostat_override_active,
            "user_thermostat_override_trigger": self.user_thermostat_override_trigger,
            "user_thermostat_override_at": self.user_thermostat_override_at,
            "hvac_action": str(self.hvac_action),
            "hvac_action_tracked_at": self.hvac_action_tracked_at,
            "runtime_heating_hours": self.runtime_heating_hours,
            "runtime_cooling_hours": self.runtime_cooling_hours,
            "runtime_fan_hours": self.runtime_fan_hours,
            "runtime_eco_hours": self.runtime_eco_hours,
            "runtime_idle_hours": self.runtime_idle_hours,
            "runtime_off_hours": self.runtime_off_hours,
            "eco_status": str(self.eco_status),
            "open_response_active": self.open_response_active,
            "open_response_saved_hvac_mode": self.open_response_saved_hvac_mode,
            "open_response_applied_mode": self.open_response_applied_mode,
            "hvac_clash_active": self.hvac_clash_active,
            "safety_status": self.safety_status,
            "demand_call_active": self.demand_call_active,
            "saved_target_temperature": self.saved_target_temperature,
            "saved_target_temp_high": self.saved_target_temp_high,
            "saved_target_temp_low": self.saved_target_temp_low,
            "fan_hold_until": self.fan_hold_until,
            "fan_hold_previous_mode": self.fan_hold_previous_mode,
            "user_fan_override_active": self.user_fan_override_active,
            "schedule_fan_active": self.schedule_fan_active,
            "schedule_fan_previous_mode": self.schedule_fan_previous_mode,
            "schedule_off_active": self.schedule_off_active,
            "schedule_off_previous_mode": self.schedule_off_previous_mode,
            "history_sync_at": self.history_sync_at,
            "history_sync_range": self.history_sync_range,
            "history_daily_hours": self.history_daily_hours,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuntimeState:
        """Deserialize from Store dict."""
        return cls(
            user_thermostat_override_active=bool(
                data.get("user_thermostat_override_active", False)
            ),
            user_thermostat_override_trigger=data.get(
                "user_thermostat_override_trigger"
            ),
            user_thermostat_override_at=data.get("user_thermostat_override_at"),
            hvac_action=HvacAction(data.get("hvac_action", HvacAction.IDLE)),
            hvac_action_tracked_at=data.get("hvac_action_tracked_at"),
            runtime_heating_hours=float(data.get("runtime_heating_hours", 0.0)),
            runtime_cooling_hours=float(data.get("runtime_cooling_hours", 0.0)),
            runtime_fan_hours=float(data.get("runtime_fan_hours", 0.0)),
            runtime_eco_hours=float(data.get("runtime_eco_hours", 0.0)),
            runtime_idle_hours=float(data.get("runtime_idle_hours", 0.0)),
            runtime_off_hours=float(data.get("runtime_off_hours", 0.0)),
            eco_status=EcoStatus(data.get("eco_status", EcoStatus.SKIPPED)),
            open_response_active=bool(data.get("open_response_active", False)),
            open_response_saved_hvac_mode=data.get("open_response_saved_hvac_mode"),
            open_response_applied_mode=data.get("open_response_applied_mode"),
            hvac_clash_active=bool(data.get("hvac_clash_active", False)),
            safety_status=data.get("safety_status"),
            demand_call_active=bool(data.get("demand_call_active", False)),
            saved_target_temperature=data.get("saved_target_temperature"),
            saved_target_temp_high=data.get("saved_target_temp_high"),
            saved_target_temp_low=data.get("saved_target_temp_low"),
            fan_hold_until=data.get("fan_hold_until"),
            fan_hold_previous_mode=data.get("fan_hold_previous_mode"),
            user_fan_override_active=bool(data.get("user_fan_override_active", False)),
            schedule_fan_active=bool(data.get("schedule_fan_active", False)),
            schedule_fan_previous_mode=data.get("schedule_fan_previous_mode"),
            schedule_off_active=bool(data.get("schedule_off_active", False)),
            schedule_off_previous_mode=data.get("schedule_off_previous_mode"),
            history_sync_at=data.get("history_sync_at"),
            history_sync_range=data.get("history_sync_range"),
            history_daily_hours={
                str(day): {
                    str(mode): float(hours) for mode, hours in (values or {}).items()
                }
                for day, values in (data.get("history_daily_hours") or {}).items()
            },
        )


@dataclass
class ZoneSchedule:
    """Zone-level HVAC mode and fan schedule blocks."""

    schedule_id: str
    name: str
    blocks: list[ScheduleBlock] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "schedule_id": self.schedule_id,
            "name": self.name,
            "blocks": [block.to_dict() for block in self.blocks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoneSchedule:
        """Deserialize from Store dict."""
        return cls(
            schedule_id=data["schedule_id"],
            name=data.get("name", ""),
            blocks=[ScheduleBlock.from_dict(block) for block in data.get("blocks", [])],
        )


@dataclass
class ThermostatZone:
    """Thermostat zone grouping rooms under one climate entity."""

    zone_id: str
    name: str
    climate_entity_id: str
    area_id: str = ""
    hvac_mode: HvacMode = HvacMode.HEAT_COOL
    suspend_zone_thermostat_mode: SuspendZoneThermostatMode = (
        SuspendZoneThermostatMode.OFF
    )
    total_vent_count: int = 0
    zone_static_pressure_entity_id: str | None = None
    zone_schedule: ZoneSchedule | None = None
    schedule_mode_restore: HvacMode | None = None
    inactive_safety_mode_restore: HvacMode | None = None
    motion_entity_ids: list[str] = field(default_factory=list)
    window_door_sensors: list[WindowDoorSensor] = field(default_factory=list)
    runtime_state: RuntimeState = field(default_factory=RuntimeState)
    inheritable_overrides: ZoneInheritableOverrides = field(
        default_factory=ZoneInheritableOverrides
    )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "zone_id": self.zone_id,
            "name": self.name,
            "climate_entity_id": self.climate_entity_id,
            "area_id": self.area_id,
            "hvac_mode": str(self.hvac_mode),
            "suspend_zone_thermostat_mode": str(self.suspend_zone_thermostat_mode),
            "total_vent_count": self.total_vent_count,
            "zone_static_pressure_entity_id": self.zone_static_pressure_entity_id,
            "zone_schedule": (
                self.zone_schedule.to_dict() if self.zone_schedule else None
            ),
            "schedule_mode_restore": (
                str(self.schedule_mode_restore) if self.schedule_mode_restore else None
            ),
            "inactive_safety_mode_restore": (
                str(self.inactive_safety_mode_restore)
                if self.inactive_safety_mode_restore
                else None
            ),
            "motion_entity_ids": list(getattr(self, "motion_entity_ids", None) or []),
            "window_door_sensors": [
                sensor.to_dict()
                for sensor in getattr(self, "window_door_sensors", None) or []
            ],
            "runtime_state": self.runtime_state.to_dict(),
            "inheritable_overrides": self.inheritable_overrides.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ThermostatZone:
        """Deserialize from Store dict."""
        zone_schedule = data.get("zone_schedule")
        motion_entity_ids = list(data.get("motion_entity_ids", []))
        window_door_sensors = [
            WindowDoorSensor.from_dict(sensor)
            for sensor in data.get("window_door_sensors", [])
        ]
        inheritable_overrides = ZoneInheritableOverrides.from_dict(
            data.get("inheritable_overrides", {})
        )
        if (
            motion_entity_ids
            and inheritable_overrides.motion_entity_ids_source == "inherit"
        ):
            inheritable_overrides.motion_entity_ids_source = "custom"
        if (
            window_door_sensors
            and inheritable_overrides.entry_entity_ids_source == "inherit"
        ):
            inheritable_overrides.entry_entity_ids_source = "custom"
        return cls(
            zone_id=data["zone_id"],
            name=data.get("name", ""),
            climate_entity_id=data.get("climate_entity_id", ""),
            area_id=data.get("area_id", "") or "",
            hvac_mode=HvacMode(data.get("hvac_mode", HvacMode.HEAT_COOL)),
            suspend_zone_thermostat_mode=SuspendZoneThermostatMode(
                data.get("suspend_zone_thermostat_mode", SuspendZoneThermostatMode.OFF)
            ),
            total_vent_count=int(data.get("total_vent_count", 0)),
            zone_static_pressure_entity_id=data.get("zone_static_pressure_entity_id"),
            zone_schedule=(
                ZoneSchedule.from_dict(zone_schedule) if zone_schedule else None
            ),
            schedule_mode_restore=(
                HvacMode(data["schedule_mode_restore"])
                if data.get("schedule_mode_restore")
                else None
            ),
            inactive_safety_mode_restore=(
                HvacMode(data["inactive_safety_mode_restore"])
                if data.get("inactive_safety_mode_restore")
                else None
            ),
            motion_entity_ids=motion_entity_ids,
            window_door_sensors=window_door_sensors,
            runtime_state=RuntimeState.from_dict(data.get("runtime_state", {})),
            inheritable_overrides=inheritable_overrides,
        )
