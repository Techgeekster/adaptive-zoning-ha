"""Zone-level inheritable overrides (Global → Zone → Room)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .enums import InheritTriState, OpenResponse


@dataclass
class ZoneInheritableOverrides:
    """Per-zone inherit/custom overrides for global defaults."""

    set_point_threshold: InheritTriState | float = InheritTriState.INHERIT
    inactive_set_point_threshold: InheritTriState | float = InheritTriState.INHERIT
    set_point: InheritTriState | float = InheritTriState.INHERIT
    min: InheritTriState | float = InheritTriState.INHERIT
    max: InheritTriState | float = InheritTriState.INHERIT
    eco_mode: InheritTriState = InheritTriState.INHERIT
    eco_mode_enabled: InheritTriState | bool = InheritTriState.INHERIT
    eco_cooling_delta: InheritTriState | float = InheritTriState.INHERIT
    sensor_fallback: InheritTriState = InheritTriState.INHERIT
    vent_fallback: InheritTriState = InheritTriState.INHERIT
    motion_timeout_minutes: InheritTriState | int = InheritTriState.INHERIT
    open_window_door_response: InheritTriState | OpenResponse = InheritTriState.INHERIT
    max_restriction_ratio: InheritTriState | float = InheritTriState.INHERIT
    max_restriction_ratio_risk_acked: bool = False
    connection_alert_grace_minutes: InheritTriState | int = InheritTriState.INHERIT
    hvac_clash_debounce_minutes: InheritTriState | int = InheritTriState.INHERIT
    duct_pressure_threshold_kpa: InheritTriState | float = InheritTriState.INHERIT
    obstructed_back_pressure_weight: InheritTriState | float = InheritTriState.INHERIT
    eco_adjustment_period_minutes: InheritTriState | float = InheritTriState.INHERIT
    motion_entity_ids_source: str = "inherit"
    entry_entity_ids_source: str = "inherit"

    def reset_to_inherit(self, *, preserve_comfort: bool = True) -> None:
        """Clear policy overrides back to inherit.

        When ``preserve_comfort`` is True (default), leave zone default
        ``set_point`` / ``min`` / ``max`` unchanged (SC-027 / FR-036b).
        """
        self.set_point_threshold = InheritTriState.INHERIT
        self.inactive_set_point_threshold = InheritTriState.INHERIT
        if not preserve_comfort:
            self.set_point = InheritTriState.INHERIT
            self.min = InheritTriState.INHERIT
            self.max = InheritTriState.INHERIT
        self.eco_mode = InheritTriState.INHERIT
        self.eco_mode_enabled = InheritTriState.INHERIT
        self.eco_cooling_delta = InheritTriState.INHERIT
        self.sensor_fallback = InheritTriState.INHERIT
        self.vent_fallback = InheritTriState.INHERIT
        self.motion_timeout_minutes = InheritTriState.INHERIT
        self.open_window_door_response = InheritTriState.INHERIT
        self.max_restriction_ratio = InheritTriState.INHERIT
        self.max_restriction_ratio_risk_acked = False
        self.connection_alert_grace_minutes = InheritTriState.INHERIT
        self.hvac_clash_debounce_minutes = InheritTriState.INHERIT
        self.duct_pressure_threshold_kpa = InheritTriState.INHERIT
        self.obstructed_back_pressure_weight = InheritTriState.INHERIT
        self.eco_adjustment_period_minutes = InheritTriState.INHERIT
        self.motion_entity_ids_source = "inherit"
        self.entry_entity_ids_source = "inherit"

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""

        def _ser(value: Any) -> Any:
            if isinstance(value, (InheritTriState, OpenResponse)):
                return str(value)
            return value

        return {
            "set_point_threshold": _ser(self.set_point_threshold),
            "inactive_set_point_threshold": _ser(self.inactive_set_point_threshold),
            "set_point": _ser(self.set_point),
            "min": _ser(self.min),
            "max": _ser(self.max),
            "eco_mode": _ser(self.eco_mode),
            "eco_mode_enabled": _ser(self.eco_mode_enabled),
            "eco_cooling_delta": _ser(self.eco_cooling_delta),
            "sensor_fallback": _ser(self.sensor_fallback),
            "vent_fallback": _ser(self.vent_fallback),
            "motion_timeout_minutes": _ser(self.motion_timeout_minutes),
            "open_window_door_response": _ser(self.open_window_door_response),
            "max_restriction_ratio": _ser(self.max_restriction_ratio),
            "max_restriction_ratio_risk_acked": self.max_restriction_ratio_risk_acked,
            "connection_alert_grace_minutes": _ser(
                self.connection_alert_grace_minutes
            ),
            "hvac_clash_debounce_minutes": _ser(self.hvac_clash_debounce_minutes),
            "duct_pressure_threshold_kpa": _ser(self.duct_pressure_threshold_kpa),
            "obstructed_back_pressure_weight": _ser(
                self.obstructed_back_pressure_weight
            ),
            "eco_adjustment_period_minutes": _ser(self.eco_adjustment_period_minutes),
            "motion_entity_ids_source": _ser(self.motion_entity_ids_source),
            "entry_entity_ids_source": _ser(self.entry_entity_ids_source),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoneInheritableOverrides:
        """Deserialize from Store dict."""

        def _inherit_or_float(raw: Any) -> InheritTriState | float:
            if raw in (None, "inherit", InheritTriState.INHERIT):
                return InheritTriState.INHERIT
            if isinstance(raw, (int, float)):
                return float(raw)
            try:
                return float(raw)
            except (TypeError, ValueError):
                return InheritTriState.INHERIT

        def _inherit_or_int(raw: Any) -> InheritTriState | int:
            if raw in (None, "inherit", InheritTriState.INHERIT):
                return InheritTriState.INHERIT
            if isinstance(raw, bool):
                return InheritTriState.INHERIT
            try:
                return int(raw)
            except (TypeError, ValueError):
                return InheritTriState.INHERIT

        def _inherit_or_bool(raw: Any) -> InheritTriState | bool:
            if raw in (None, "inherit", InheritTriState.INHERIT):
                return InheritTriState.INHERIT
            if isinstance(raw, bool):
                return raw
            if raw in ("enabled", "true", "True", "1"):
                return True
            if raw in ("disabled", "false", "False", "0"):
                return False
            return InheritTriState.INHERIT

        def _tri(raw: Any) -> InheritTriState:
            if raw in (None, "inherit"):
                return InheritTriState.INHERIT
            try:
                return InheritTriState(raw)
            except ValueError:
                return InheritTriState.INHERIT

        def _sensor_source(raw: Any) -> str:
            if raw in (None, "inherit", InheritTriState.INHERIT):
                return "inherit"
            return "custom"

        open_raw = data.get("open_window_door_response", "inherit")
        if open_raw in (None, "inherit"):
            open_val: InheritTriState | OpenResponse = InheritTriState.INHERIT
        else:
            try:
                open_val = OpenResponse(open_raw)
            except ValueError:
                open_val = InheritTriState.INHERIT

        return cls(
            set_point_threshold=_inherit_or_float(data.get("set_point_threshold")),
            inactive_set_point_threshold=_inherit_or_float(
                data.get("inactive_set_point_threshold")
            ),
            set_point=_inherit_or_float(data.get("set_point")),
            min=_inherit_or_float(data.get("min")),
            max=_inherit_or_float(data.get("max")),
            eco_mode=_tri(data.get("eco_mode")),
            eco_mode_enabled=_inherit_or_bool(data.get("eco_mode_enabled")),
            eco_cooling_delta=_inherit_or_float(data.get("eco_cooling_delta")),
            sensor_fallback=_tri(data.get("sensor_fallback")),
            vent_fallback=_tri(data.get("vent_fallback")),
            motion_timeout_minutes=_inherit_or_int(
                data.get("motion_timeout_minutes")
            ),
            open_window_door_response=open_val,
            max_restriction_ratio=_inherit_or_float(
                data.get("max_restriction_ratio")
            ),
            max_restriction_ratio_risk_acked=bool(
                data.get("max_restriction_ratio_risk_acked", False)
            ),
            connection_alert_grace_minutes=_inherit_or_int(
                data.get("connection_alert_grace_minutes")
            ),
            hvac_clash_debounce_minutes=_inherit_or_int(
                data.get("hvac_clash_debounce_minutes")
            ),
            duct_pressure_threshold_kpa=_inherit_or_float(
                data.get("duct_pressure_threshold_kpa")
            ),
            obstructed_back_pressure_weight=_inherit_or_float(
                data.get("obstructed_back_pressure_weight")
            ),
            eco_adjustment_period_minutes=(
                _inherit_or_float(data.get("eco_adjustment_period_minutes"))
                if "eco_adjustment_period_minutes" in data
                else (
                    InheritTriState.INHERIT
                    if data.get("eco_adjustment_period_hours") is None
                    else (
                        _inherit_or_float(data.get("eco_adjustment_period_hours"))
                        if isinstance(
                            _inherit_or_float(data.get("eco_adjustment_period_hours")),
                            InheritTriState,
                        )
                        else float(
                            _inherit_or_float(data.get("eco_adjustment_period_hours"))
                        )
                        * 60.0
                    )
                )
            ),
            motion_entity_ids_source=_sensor_source(
                data.get("motion_entity_ids_source")
            ),
            entry_entity_ids_source=_sensor_source(
                data.get("entry_entity_ids_source")
            ),
        )