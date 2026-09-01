"""Schedule models for Flair Vent Zoning."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .enums import HvacMode


@dataclass
class ScheduleBlock:
    """One schedule time block."""

    block_id: str
    days: list[int] = field(default_factory=list)
    start_time: str = "00:00:00"
    end_time: str = "23:59:59"
    active: str = "inactive"
    set_point: float | None = None
    set_point_heat: float | None = None
    set_point_cool: float | None = None
    min: float | None = None
    max: float | None = None
    fan_preference: bool = False
    zone_hvac_mode: HvacMode | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "block_id": self.block_id,
            "days": list(self.days),
            "start_time": self.start_time,
            "end_time": self.end_time,
            "active": self.active,
            "set_point": self.set_point,
            "set_point_heat": self.set_point_heat,
            "set_point_cool": self.set_point_cool,
            "min": self.min,
            "max": self.max,
            "fan_preference": self.fan_preference,
            "zone_hvac_mode": str(self.zone_hvac_mode) if self.zone_hvac_mode else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduleBlock:
        """Deserialize from Store dict."""
        zone_mode = data.get("zone_hvac_mode")
        return cls(
            block_id=data["block_id"],
            days=list(data.get("days", [])),
            start_time=data.get("start_time", "00:00:00"),
            end_time=data.get("end_time", "23:59:59"),
            active=data.get("active", "inactive"),
            set_point=data.get("set_point"),
            set_point_heat=data.get("set_point_heat"),
            set_point_cool=data.get("set_point_cool"),
            min=data.get("min"),
            max=data.get("max"),
            fan_preference=bool(data.get("fan_preference", False)),
            zone_hvac_mode=HvacMode(zone_mode) if zone_mode else None,
        )


@dataclass
class RoomSchedule:
    """Room-level schedule reference."""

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
    def from_dict(cls, data: dict[str, Any]) -> RoomSchedule:
        """Deserialize from Store dict."""
        return cls(
            schedule_id=data["schedule_id"],
            name=data.get("name", ""),
            blocks=[ScheduleBlock.from_dict(block) for block in data.get("blocks", [])],
        )


@dataclass
class SchedulePreset:
    """Named reusable schedule preset."""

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
    def from_dict(cls, data: dict[str, Any]) -> SchedulePreset:
        """Deserialize from Store dict."""
        return cls(
            schedule_id=data["schedule_id"],
            name=data.get("name", ""),
            blocks=[ScheduleBlock.from_dict(block) for block in data.get("blocks", [])],
        )
