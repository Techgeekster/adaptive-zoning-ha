"""Integration-wide global options persisted in Store."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..const import (
    DEFAULT_CONNECTION_ALERT_GRACE_MINUTES,
    DEFAULT_CONTROL_INTERVAL_SECONDS,
    DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA,
    DEFAULT_ECO_COOLING_DELTA,
    DEFAULT_ECO_MODE_DEFAULT,
    DEFAULT_ECO_MODE_ENABLED,
    DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES,
    DEFAULT_MANUAL_OVERRIDE_TIMEOUT_HOURS,
    DEFAULT_MAX_RESTRICTION_RATIO,
    DEFAULT_MOTION_TIMEOUT_MINUTES,
    DEFAULT_ECO_ADJUSTMENT_PERIOD_MINUTES,
    DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT,
    DEFAULT_OPEN_WINDOW_DOOR_RESPONSE,
    DEFAULT_RUNTIME_RETENTION_DAYS,
    DEFAULT_SENSOR_FALLBACK,
    DEFAULT_SET_POINT,
    DEFAULT_MIN,
    DEFAULT_MAX,
    DEFAULT_SET_POINT_THRESHOLD,
    DEFAULT_INACTIVE_OVERRIDE_CEILING,
    DEFAULT_INACTIVE_OVERRIDE_FLOOR,
    DEFAULT_INACTIVE_SET_POINT_THRESHOLD,
    DEFAULT_TEMPERATURE_UNIT,
    DEFAULT_VENT_FALLBACK,
)
from .enums import InheritTriState, OpenResponse


@dataclass
class GlobalOptions:
    """Persisted global integration options."""

    temperature_unit: str = DEFAULT_TEMPERATURE_UNIT
    default_set_point: float = DEFAULT_SET_POINT
    default_min: float = DEFAULT_MIN
    default_max: float = DEFAULT_MAX
    set_point_threshold: float = DEFAULT_SET_POINT_THRESHOLD
    inactive_set_point_threshold: float = DEFAULT_INACTIVE_SET_POINT_THRESHOLD
    inactive_override_floor: float = DEFAULT_INACTIVE_OVERRIDE_FLOOR
    inactive_override_ceiling: float = DEFAULT_INACTIVE_OVERRIDE_CEILING
    connection_alert_grace_minutes: int = DEFAULT_CONNECTION_ALERT_GRACE_MINUTES
    hvac_clash_debounce_minutes: int = DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES
    duct_pressure_threshold_kpa: float = DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA
    obstructed_back_pressure_weight: float = DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT
    eco_mode_enabled: bool = DEFAULT_ECO_MODE_ENABLED
    outdoor_temperature_entity_id: str | None = None
    eco_cooling_delta: float = DEFAULT_ECO_COOLING_DELTA
    runtime_retention_days: int = DEFAULT_RUNTIME_RETENTION_DAYS
    control_interval_seconds: int = DEFAULT_CONTROL_INTERVAL_SECONDS
    open_window_door_response_default: OpenResponse = field(
        default_factory=lambda: OpenResponse(DEFAULT_OPEN_WINDOW_DOOR_RESPONSE)
    )
    sensor_fallback_default: InheritTriState = field(
        default_factory=lambda: InheritTriState(DEFAULT_SENSOR_FALLBACK)
    )
    vent_fallback_default: InheritTriState = field(
        default_factory=lambda: InheritTriState(DEFAULT_VENT_FALLBACK)
    )
    motion_timeout_minutes_default: int = DEFAULT_MOTION_TIMEOUT_MINUTES
    eco_mode_default: InheritTriState = field(
        default_factory=lambda: InheritTriState(DEFAULT_ECO_MODE_DEFAULT)
    )
    hvac_clash_script_entity_id: str | None = None
    max_restriction_ratio: float = DEFAULT_MAX_RESTRICTION_RATIO
    max_restriction_ratio_risk_acked: bool = False
    schedule_default_inactive: bool = True
    schedule_active_preset_id: str | None = None
    manual_override_timeout_hours: int = DEFAULT_MANUAL_OVERRIDE_TIMEOUT_HOURS
    eco_adjustment_period_minutes: float = DEFAULT_ECO_ADJUSTMENT_PERIOD_MINUTES

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "temperature_unit": self.temperature_unit,
            "default_set_point": self.default_set_point,
            "default_min": self.default_min,
            "default_max": self.default_max,
            "set_point_threshold": self.set_point_threshold,
            "inactive_set_point_threshold": self.inactive_set_point_threshold,
            "inactive_override_floor": self.inactive_override_floor,
            "inactive_override_ceiling": self.inactive_override_ceiling,
            "connection_alert_grace_minutes": self.connection_alert_grace_minutes,
            "hvac_clash_debounce_minutes": self.hvac_clash_debounce_minutes,
            "duct_pressure_threshold_kpa": self.duct_pressure_threshold_kpa,
            "obstructed_back_pressure_weight": self.obstructed_back_pressure_weight,
            "eco_mode_enabled": self.eco_mode_enabled,
            "outdoor_temperature_entity_id": self.outdoor_temperature_entity_id,
            "eco_cooling_delta": self.eco_cooling_delta,
            "runtime_retention_days": self.runtime_retention_days,
            "control_interval_seconds": self.control_interval_seconds,
            "open_window_door_response_default": str(
                self.open_window_door_response_default
            ),
            "sensor_fallback_default": str(self.sensor_fallback_default),
            "vent_fallback_default": str(self.vent_fallback_default),
            "motion_timeout_minutes_default": self.motion_timeout_minutes_default,
            "eco_mode_default": str(self.eco_mode_default),
            "hvac_clash_script_entity_id": self.hvac_clash_script_entity_id,
            "max_restriction_ratio": self.max_restriction_ratio,
            "max_restriction_ratio_risk_acked": self.max_restriction_ratio_risk_acked,
            "schedule_default_inactive": bool(self.schedule_default_inactive),
            "schedule_active_preset_id": self.schedule_active_preset_id,
            "manual_override_timeout_hours": self.manual_override_timeout_hours,
            "eco_adjustment_period_minutes": self.eco_adjustment_period_minutes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GlobalOptions:
        """Deserialize from Store dict."""
        return cls(
            temperature_unit=data.get("temperature_unit", DEFAULT_TEMPERATURE_UNIT),
            default_set_point=float(data.get("default_set_point", DEFAULT_SET_POINT)),
            default_min=float(data.get("default_min", DEFAULT_MIN)),
            default_max=float(data.get("default_max", DEFAULT_MAX)),
            set_point_threshold=float(
                data.get("set_point_threshold", DEFAULT_SET_POINT_THRESHOLD)
            ),
            inactive_set_point_threshold=float(
                data.get(
                    "inactive_set_point_threshold",
                    DEFAULT_INACTIVE_SET_POINT_THRESHOLD,
                )
            ),
            inactive_override_floor=float(
                data.get("inactive_override_floor", DEFAULT_INACTIVE_OVERRIDE_FLOOR)
            ),
            inactive_override_ceiling=float(
                data.get("inactive_override_ceiling", DEFAULT_INACTIVE_OVERRIDE_CEILING)
            ),
            connection_alert_grace_minutes=int(
                data.get(
                    "connection_alert_grace_minutes",
                    DEFAULT_CONNECTION_ALERT_GRACE_MINUTES,
                )
            ),
            hvac_clash_debounce_minutes=int(
                data.get(
                    "hvac_clash_debounce_minutes",
                    DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES,
                )
            ),
            duct_pressure_threshold_kpa=float(
                data.get(
                    "duct_pressure_threshold_kpa",
                    DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA,
                )
            ),
            obstructed_back_pressure_weight=float(
                data.get(
                    "obstructed_back_pressure_weight",
                    DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT,
                )
            ),
            eco_mode_enabled=bool(
                data.get("eco_mode_enabled", DEFAULT_ECO_MODE_ENABLED)
            ),
            outdoor_temperature_entity_id=data.get("outdoor_temperature_entity_id"),
            eco_cooling_delta=float(
                data.get("eco_cooling_delta", DEFAULT_ECO_COOLING_DELTA)
            ),
            runtime_retention_days=int(
                data.get("runtime_retention_days", DEFAULT_RUNTIME_RETENTION_DAYS)
            ),
            control_interval_seconds=int(
                data.get("control_interval_seconds", DEFAULT_CONTROL_INTERVAL_SECONDS)
            ),
            open_window_door_response_default=OpenResponse(
                data.get(
                    "open_window_door_response_default",
                    DEFAULT_OPEN_WINDOW_DOOR_RESPONSE,
                )
            ),
            sensor_fallback_default=InheritTriState(
                data.get("sensor_fallback_default", DEFAULT_SENSOR_FALLBACK)
            ),
            vent_fallback_default=InheritTriState(
                data.get("vent_fallback_default", DEFAULT_VENT_FALLBACK)
            ),
            motion_timeout_minutes_default=int(
                data.get(
                    "motion_timeout_minutes_default",
                    DEFAULT_MOTION_TIMEOUT_MINUTES,
                )
            ),
            eco_mode_default=InheritTriState(
                data.get("eco_mode_default", DEFAULT_ECO_MODE_DEFAULT)
            ),
            hvac_clash_script_entity_id=data.get("hvac_clash_script_entity_id"),
            max_restriction_ratio=float(
                data.get("max_restriction_ratio", DEFAULT_MAX_RESTRICTION_RATIO)
            ),
            max_restriction_ratio_risk_acked=bool(
                data.get("max_restriction_ratio_risk_acked", False)
            ),
            schedule_default_inactive=bool(data.get("schedule_default_inactive", True)),
            schedule_active_preset_id=data.get("schedule_active_preset_id") or None,
            manual_override_timeout_hours=int(
                data.get(
                    "manual_override_timeout_hours",
                    DEFAULT_MANUAL_OVERRIDE_TIMEOUT_HOURS,
                )
            ),
            eco_adjustment_period_minutes=_migrate_eco_adjustment_minutes(data),
        )


def _migrate_eco_adjustment_minutes(data: dict[str, Any]) -> float:
    """Prefer minutes; convert legacy hours when present."""
    if (
        "eco_adjustment_period_minutes" in data
        and data.get("eco_adjustment_period_minutes") is not None
    ):
        return float(data["eco_adjustment_period_minutes"])
    if (
        "eco_adjustment_period_hours" in data
        and data.get("eco_adjustment_period_hours") is not None
    ):
        return float(data["eco_adjustment_period_hours"]) * 60.0
    return float(DEFAULT_ECO_ADJUSTMENT_PERIOD_MINUTES)
