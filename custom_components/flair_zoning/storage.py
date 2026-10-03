"""Persisted configuration via Home Assistant Store."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY, STORAGE_VERSION
from .models import (
    GlobalOptions,
    InheritTriState,
    RoomInheritableOverrides,
    RoomSchedule,
    ScheduleBlock,
    SchedulePreset,
    ThermostatZone,
    VentPosition,
    VentZoningType,
    ZoningRoom,
    ZoningVent,
)


@dataclass
class FlairZoningConfig:
    """Root Store document (schema v1)."""

    version: int = STORAGE_VERSION
    global_options: GlobalOptions = field(default_factory=GlobalOptions)
    zones: dict[str, ThermostatZone] = field(default_factory=dict)
    rooms: dict[str, ZoningRoom] = field(default_factory=dict)
    schedules: dict[str, RoomSchedule] = field(default_factory=dict)
    schedule_presets: dict[str, SchedulePreset] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "version": self.version,
            "global_options": self.global_options.to_dict(),
            "zones": {zone_id: zone.to_dict() for zone_id, zone in self.zones.items()},
            "rooms": {room_id: room.to_dict() for room_id, room in self.rooms.items()},
            "schedules": {
                schedule_id: schedule.to_dict()
                for schedule_id, schedule in self.schedules.items()
            },
            "schedule_presets": {
                preset_id: preset.to_dict()
                for preset_id, preset in self.schedule_presets.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FlairZoningConfig:
        """Deserialize from Store dict."""
        return cls(
            version=int(data.get("version", STORAGE_VERSION)),
            global_options=GlobalOptions.from_dict(data.get("global_options", {})),
            zones={
                zone_id: ThermostatZone.from_dict(zone)
                for zone_id, zone in data.get("zones", {}).items()
            },
            rooms={
                room_id: ZoningRoom.from_dict(room)
                for room_id, room in data.get("rooms", {}).items()
            },
            schedules={
                schedule_id: RoomSchedule.from_dict(schedule)
                for schedule_id, schedule in data.get("schedules", {}).items()
            },
            schedule_presets={
                preset_id: SchedulePreset.from_dict(preset)
                for preset_id, preset in data.get("schedule_presets", {}).items()
            },
        )


_LOGGER = logging.getLogger(__name__)


def recompute_zone_vent_counts(config: FlairZoningConfig) -> None:
    """Recompute derived vent counts for all zones (FR-005)."""
    for zone in config.zones.values():
        zone.total_vent_count = sum(
            len(room.vents)
            for room in config.rooms.values()
            if room.zone_id == zone.zone_id
        )


def iter_zone_payloads(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Return zone dicts from a config-entry or Store payload."""
    zones = payload.get("zones")
    if not zones:
        return []
    if isinstance(zones, dict):
        return [zone for zone in zones.values() if isinstance(zone, dict)]
    return [zone for zone in zones if isinstance(zone, dict)]


def ensure_zone_records(
    config: FlairZoningConfig,
    entry: ConfigEntry | None = None,
) -> bool:
    """Ensure zone records exist for every room zone_id (and config entry data)."""
    changed = False

    if entry and entry.data:
        for zone_data in iter_zone_payloads(entry.data):
            zone = ThermostatZone.from_dict(zone_data)
            if zone.zone_id not in config.zones:
                config.zones[zone.zone_id] = zone
                changed = True

    for zone_id in {room.zone_id for room in config.rooms.values()}:
        if zone_id in config.zones:
            continue
        config.zones[zone_id] = ThermostatZone(
            zone_id=zone_id,
            name="Thermostat Zone",
            climate_entity_id="",
        )
        _LOGGER.error(
            "Recovered missing thermostat zone record %s required by rooms; "
            "edit the zone in integration Configure to set name and climate",
            zone_id,
        )
        changed = True

    if changed:
        recompute_zone_vent_counts(config)
    return changed


def new_room_with_inherit_defaults(**kwargs: Any) -> ZoningRoom:
    """Create a room with all inheritable settings set to inherit (FR-036a)."""
    return ZoningRoom(
        inheritable_overrides=RoomInheritableOverrides(
            set_point_threshold=InheritTriState.INHERIT,
            inactive_set_point_threshold=InheritTriState.INHERIT,
            eco_mode=InheritTriState.INHERIT,
            sensor_fallback=InheritTriState.INHERIT,
            vent_fallback=InheritTriState.INHERIT,
            motion_timeout_minutes=InheritTriState.INHERIT,
            open_window_door_response=InheritTriState.INHERIT,
        ),
        **kwargs,
    )


def _copy_blocks(blocks: list[ScheduleBlock]) -> list[ScheduleBlock]:
    return [ScheduleBlock.from_dict(block.to_dict()) for block in blocks]


def _preset_name_taken(
    config: FlairZoningConfig, name: str, *, ignore_id: str | None = None
) -> bool:
    wanted = name.strip().casefold()
    if not wanted:
        return False
    for preset in config.schedule_presets.values():
        if ignore_id and preset.schedule_id == ignore_id:
            continue
        if str(preset.name).strip().casefold() == wanted:
            return True
    return False


def _ensure_room_schedule(
    config: FlairZoningConfig, room: ZoningRoom, *, name: str | None = None
) -> RoomSchedule:
    """Return the room's schedule, creating an empty one when missing."""
    if room.schedule_id and room.schedule_id in config.schedules:
        return config.schedules[room.schedule_id]
    schedule_id = room.schedule_id or FlairZoningStorage.new_schedule_id()
    schedule = RoomSchedule(
        schedule_id=schedule_id,
        name=name or f"{room.name} schedule",
        blocks=[],
    )
    config.schedules[schedule_id] = schedule
    room.schedule_id = schedule_id
    return schedule


class FlairZoningStorage:
    """Load and save extension-owned configuration per config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize Store for the config entry."""
        self._hass = hass
        self._entry = entry
        self._store = Store[dict[str, Any]](
            hass,
            STORAGE_VERSION,
            STORAGE_KEY.format(entry_id=entry.entry_id),
        )

    async def async_load(self) -> FlairZoningConfig:
        """Load configuration or return defaults."""
        data = await self._store.async_load()
        if not data:
            return FlairZoningConfig()
        config = FlairZoningConfig.from_dict(data)
        recompute_zone_vent_counts(config)
        return config

    async def async_save(self, config: FlairZoningConfig) -> None:
        """Persist configuration."""
        recompute_zone_vent_counts(config)
        await self._store.async_save(config.to_dict())

    async def async_upsert_zone(
        self, config: FlairZoningConfig, zone: ThermostatZone
    ) -> FlairZoningConfig:
        """Create or update a thermostat zone."""
        config.zones[zone.zone_id] = zone
        await self.async_save(config)
        return config

    async def async_delete_zone(
        self, config: FlairZoningConfig, zone_id: str
    ) -> FlairZoningConfig:
        """Delete a zone and unlink its rooms."""
        config.zones.pop(zone_id, None)
        for room in list(config.rooms.values()):
            if room.zone_id == zone_id:
                config.rooms.pop(room.room_id, None)
        await self.async_save(config)
        return config

    async def async_upsert_room(
        self, config: FlairZoningConfig, room: ZoningRoom
    ) -> FlairZoningConfig:
        """Create or update a zoning room."""
        config.rooms[room.room_id] = room
        await self.async_save(config)
        return config

    async def async_delete_room(
        self, config: FlairZoningConfig, room_id: str
    ) -> FlairZoningConfig:
        """Delete a zoning room."""
        config.rooms.pop(room_id, None)
        await self.async_save(config)
        return config

    async def async_save_schedule(
        self, config: FlairZoningConfig, schedule: RoomSchedule
    ) -> FlairZoningConfig:
        """Create or update an extension-owned room schedule (FR-019)."""
        config.schedules[schedule.schedule_id] = schedule
        await self.async_save(config)
        return config

    async def async_save_preset(
        self,
        config: FlairZoningConfig,
        *,
        name: str,
        schedule_id: str | None = None,
        room_id: str | None = None,
        preset_id: str | None = None,
    ) -> tuple[FlairZoningConfig, SchedulePreset]:
        """Save a named preset from a schedule or room (FR-021)."""
        name = str(name or "").strip()
        if not name:
            raise ValueError("Preset name is required")
        if preset_id and preset_id not in config.schedule_presets:
            raise ValueError(f"Unknown preset_id: {preset_id}")
        if _preset_name_taken(config, name, ignore_id=preset_id):
            raise ValueError(f'A preset named "{name}" already exists')
        source: RoomSchedule | None = None
        if schedule_id and schedule_id in config.schedules:
            source = config.schedules[schedule_id]
        elif room_id and room_id in config.rooms:
            room = config.rooms[room_id]
            if room.schedule_id and room.schedule_id in config.schedules:
                source = config.schedules[room.schedule_id]
        if source is None:
            source = RoomSchedule(schedule_id="", name=name, blocks=[])
        pid = preset_id or self.new_schedule_id()
        preset = SchedulePreset(
            schedule_id=pid,
            name=name,
            blocks=_copy_blocks(source.blocks),
        )
        config.schedule_presets[pid] = preset
        await self.async_save(config)
        return config, preset

    async def async_delete_preset(
        self,
        config: FlairZoningConfig,
        *,
        preset_id: str,
    ) -> FlairZoningConfig:
        """Remove a named preset."""
        if preset_id not in config.schedule_presets:
            raise ValueError(f"Unknown preset_id: {preset_id}")
        del config.schedule_presets[preset_id]
        if (
            getattr(config.global_options, "schedule_active_preset_id", None)
            == preset_id
        ):
            config.global_options.schedule_active_preset_id = None
        await self.async_save(config)
        return config

    async def async_apply_preset(
        self,
        config: FlairZoningConfig,
        *,
        preset_id: str,
        room_id: str,
    ) -> FlairZoningConfig:
        """Apply a named preset to a room (FR-021)."""
        preset = config.schedule_presets.get(preset_id)
        room = config.rooms.get(room_id)
        if preset is None:
            raise ValueError(f"Unknown preset_id: {preset_id}")
        if room is None:
            raise ValueError(f"Unknown room_id: {room_id}")
        schedule = _ensure_room_schedule(config, room, name=preset.name)
        schedule.name = preset.name
        schedule.blocks = _copy_blocks(preset.blocks)
        config.schedules[schedule.schedule_id] = schedule
        config.global_options.schedule_active_preset_id = preset_id
        await self.async_save(config)
        return config

    async def async_duplicate_schedule_to_room(
        self,
        config: FlairZoningConfig,
        *,
        source_room_id: str,
        target_room_id: str,
    ) -> FlairZoningConfig:
        """Copy a room schedule onto another room (FR-020)."""
        source = config.rooms.get(source_room_id)
        target = config.rooms.get(target_room_id)
        if source is None:
            raise ValueError(f"Unknown source room: {source_room_id}")
        if target is None:
            raise ValueError(f"Unknown target room: {target_room_id}")
        source_schedule = _ensure_room_schedule(config, source)
        target_schedule = _ensure_room_schedule(
            config, target, name=f"{target.name} schedule"
        )
        target_schedule.blocks = _copy_blocks(source_schedule.blocks)
        target_schedule.name = source_schedule.name or target_schedule.name
        config.schedules[target_schedule.schedule_id] = target_schedule
        await self.async_save(config)
        return config

    async def async_duplicate_blocks_to_day(
        self,
        config: FlairZoningConfig,
        *,
        schedule_id: str | None = None,
        room_id: str | None = None,
        source_day: int,
        target_day: int,
    ) -> FlairZoningConfig:
        """Duplicate blocks from one weekday onto another (FR-020)."""
        if source_day == target_day:
            return config
        schedule: RoomSchedule | None = None
        if schedule_id and schedule_id in config.schedules:
            schedule = config.schedules[schedule_id]
        elif room_id and room_id in config.rooms:
            room = config.rooms[room_id]
            schedule = _ensure_room_schedule(config, room)
        if schedule is None:
            raise ValueError("No schedule found for duplicate-to-day")

        new_blocks: list[ScheduleBlock] = []
        for block in schedule.blocks:
            if source_day not in block.days:
                continue
            if target_day in block.days:
                continue
            copied = ScheduleBlock.from_dict(block.to_dict())
            copied.block_id = self.new_block_id()
            copied.days = [target_day]
            new_blocks.append(copied)
        schedule.blocks.extend(new_blocks)
        config.schedules[schedule.schedule_id] = schedule
        await self.async_save(config)
        return config

    @staticmethod
    def build_vents(
        vent_rows: list[dict[str, str]],
        bridge_suggest_duct_pressure,
        *,
        room_name: str = "Room",
    ) -> list[ZoningVent]:
        """Build ZoningVent models from config flow vent rows."""
        from .device_registry import allocate_manual_vent_entity_id

        vents: list[ZoningVent] = []
        used_entity_ids: set[str] = set()
        for index, row in enumerate(vent_rows):
            vent_type = VentZoningType(row["vent_zoning_type"])
            name = f"vent_{index + 1}"
            entity_id = (row.get("entity_id") or "").strip()
            duct_pressure_entity_id = None
            if vent_type == VentZoningType.MANUAL and not entity_id:
                entity_id = allocate_manual_vent_entity_id(
                    room_name, name, used_entity_ids
                )
            elif entity_id:
                used_entity_ids.add(entity_id)
            if vent_type == VentZoningType.SMART:
                duct_pressure_entity_id = bridge_suggest_duct_pressure(entity_id)
            vents.append(
                ZoningVent(
                    entity_id=entity_id,
                    name=name,
                    vent_zoning_type=vent_type,
                    position=VentPosition.OPEN,
                    duct_pressure_entity_id=duct_pressure_entity_id,
                )
            )
        return vents

    @staticmethod
    def new_zone_id() -> str:
        """Return a new zone identifier."""
        return str(uuid.uuid4())

    @staticmethod
    def new_room_id() -> str:
        """Return a new room identifier."""
        return str(uuid.uuid4())

    @staticmethod
    def new_schedule_id() -> str:
        """Return a new schedule / preset identifier."""
        return str(uuid.uuid4())

    @staticmethod
    def new_block_id() -> str:
        """Return a new schedule block identifier."""
        return str(uuid.uuid4())
