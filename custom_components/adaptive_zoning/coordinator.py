"""Data update coordinator for Flair Vent Zoning."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_CONTROL_INTERVAL_SECONDS, DOMAIN, SIGNAL_ROOM_COMFORT_CHANGED, SIGNAL_ZONE_HVAC_MODE_CHANGED
from .control.pipeline import ControlPipeline
from .control.safety import recompute_room_roles
from .entity_registry_fix import async_normalize_entity_ids
from .events import FlairZoningEventDispatcher
from .flair_bridge import FlairBridge
from .models import (
    GlobalOptions,
    ThermostatZone,
    VentPosition,
    VentZoningType,
    ZoningRoom,
)
from .models.room_runtime import RoomRuntimeState
from .repair import async_update_repairs
from .device_registry import integration_device_info, zone_device_info
from .history_sync import HistorySyncProgress, async_sync_zone_history
from .storage import (
    FlairZoningConfig,
    FlairZoningStorage,
    ensure_zone_records,
    iter_zone_payloads,
    recompute_zone_vent_counts,
)
from .util.sensors import (
    effective_motion_entity_ids,
    effective_window_door_sensors,
    zone_motion_entity_ids_raw,
    zone_window_door_sensors_raw,
)

_LOGGER = logging.getLogger(__name__)

# Platforms this integration must never register as generated automations/scripts.
_FORBIDDEN_PLATFORMS = frozenset({"automation", "script"})


class FlairZoningCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinate storage, Flair bridge access, and the control loop.

    Vent commands issued through :class:`FlairBridge` are blocked when the Flair
    structure system mode is not **Manual** (``manual_mode_ok`` is False). The
    control pipeline and comfort modules must consult ``manual_mode_ok`` before
    calling ``FlairBridge.async_set_vent_position``.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize coordinator."""
        self.entry = entry
        self.storage = FlairZoningStorage(hass, entry)
        self.bridge = FlairBridge(hass)
        self.events = FlairZoningEventDispatcher(hass)
        self.pipeline = ControlPipeline()
        self.config: FlairZoningConfig = FlairZoningConfig()
        self.zone_restrictions: dict[str, dict[str, Any]] = {}
        self.pressure_safety: dict[str, Any] = {
            "block_further_restriction": False,
            "force_open_entity_ids": [],
            "triggered": [],
        }
        self.room_runtime: dict[str, RoomRuntimeState] = {}
        self._remove_interval: Callable[[datetime], None] | None = None
        self._unsub_system_mode: Callable[[], None] | None = None
        self._unsub_control_entities: Callable[[], None] | None = None
        self._tracked_control_entities: set[str] = set()
        self._last_manual_mode_ok: bool | None = None
        self._config_revision = 0
        self._last_pipeline_error: str | None = None
        self._history_sync = HistorySyncProgress(status="idle")
        self.pending_thermostat_writes: dict[str, Any] = {}
        self.climate_last_extension_writes: dict[str, Any] = {}
        self.pending_vent_writes: dict[str, Any] = {}
        self._climate_entity_ids: set[str] = set()
        self._hvac_clash_opposing_since: datetime | None = None
        self._hvac_clash_active: bool = False

        interval_seconds = DEFAULT_CONTROL_INTERVAL_SECONDS
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval_seconds),
        )

    @property
    def flair_loaded(self) -> bool:
        """Whether Flair integration is loaded."""
        return self.bridge.is_flair_loaded()

    @property
    def manual_mode_ok(self) -> bool:
        """Whether Flair structure Manual mode precondition is satisfied.

        Only relevant if Flair is actually loaded. If Flair is not loaded,
        generic vent control proceeds without this check.
        """
        return self.bridge.is_structure_manual()

    @property
    def hvac_clash_active(self) -> bool:
        """True while opposing heat/cool zones are in an active clash episode."""
        return self._hvac_clash_active

    async def async_setup(self) -> None:
        """Load Store, verify integration guardrails, and start periodic backstop."""
        verify_no_generated_automations(self.hass, self.entry.entry_id)
        self.config = await self.storage.async_load()
        from .util.sensors import repair_sensor_model_fields

        repair_sensor_model_fields(self.config.zones, self.config.rooms)
        await self._async_import_entry_data()
        if ensure_zone_records(self.config, self.entry):
            await self.storage.async_save(self.config)
            _LOGGER.warning("Repaired missing thermostat zone records in storage")
        if recompute_room_roles(self.config):
            await self.storage.async_save(self.config)
        from .control.eco_mode import (
            hydrate_room_runtime_from_store,
            repair_spurious_schedule_overrides,
            sync_persisted_room_runtime,
        )

        for room_id, room in self.config.rooms.items():
            runtime = self.room_runtime.setdefault(room_id, RoomRuntimeState())
            hydrate_room_runtime_from_store(room, runtime)
            sync_persisted_room_runtime(room, runtime)
        if repair_spurious_schedule_overrides(self):
            await self.storage.async_save(self.config)
            _LOGGER.warning(
                "Cleared spurious schedule_override flags (custom set-points are not overrides)"
            )
        from .control.thermostat_sync import repair_stale_zone_thermostat_overrides

        if repair_stale_zone_thermostat_overrides(self):
            await self.storage.async_save(self.config)
            _LOGGER.warning(
                "Cleared legacy zone user thermostat override flags"
            )
        from .const import RECOMMENDED_HVAC_CLASH_SCRIPT_ENTITY_ID

        if (
            not self.config.global_options.hvac_clash_script_entity_id
            and self.hass.states.get(RECOMMENDED_HVAC_CLASH_SCRIPT_ENTITY_ID)
            is not None
        ):
            self.config.global_options.hvac_clash_script_entity_id = (
                RECOMMENDED_HVAC_CLASH_SCRIPT_ENTITY_ID
            )
            await self.storage.async_save(self.config)
            _LOGGER.info(
                "Linked HVAC clash script %s in global options",
                RECOMMENDED_HVAC_CLASH_SCRIPT_ENTITY_ID,
            )
        from .control.runtime_tracker import ensure_runtime_tracking_initialized

        now = datetime.now().astimezone()
        for zone in self.config.zones.values():
            ensure_runtime_tracking_initialized(zone, now)
        self._async_ensure_devices()
        await async_normalize_entity_ids(self.hass, self.entry, self)

        interval = timedelta(
            seconds=self.config.global_options.control_interval_seconds
        )
        self.update_interval = interval
        self._remove_interval = async_track_time_interval(
            self.hass,
            self._async_handle_interval,
            interval,
        )
        self._async_track_system_mode()
        self._async_track_control_entities()
        async_update_repairs(self.hass, self.entry, self)
        # Seed data so platform entities are available even if first pipeline run fails.
        self.async_set_updated_data(self._runtime_snapshot())
        for zone_id in self.config.zones:
            self.async_notify_zone_hvac_mode_changed(zone_id)

    async def _async_import_entry_data(self) -> None:
        """Migrate one-time setup payload from config entry into Store."""
        if not self.entry.data:
            return
        payload = self.entry.data
        if "global_options" in payload:
            self.config.global_options = GlobalOptions.from_dict(
                payload["global_options"]
            )
        from .control.runtime_tracker import merge_persisted_runtime_state

        for zone_data in iter_zone_payloads(payload):
            zone = ThermostatZone.from_dict(zone_data)
            existing = self.config.zones.get(zone.zone_id)
            if existing is not None:
                merge_persisted_runtime_state(
                    existing.runtime_state, zone.runtime_state
                )
                zone.runtime_state = existing.runtime_state
            self.config.zones[zone.zone_id] = zone
        for room_data in payload.get("rooms", []):
            room = ZoningRoom.from_dict(room_data)
            self.config.rooms[room.room_id] = room
        if self.config.rooms and not self.config.zones:
            _LOGGER.error(
                "Config entry has %d room(s) but imported 0 zones",
                len(self.config.rooms),
            )
            ensure_zone_records(self.config)
        recompute_zone_vent_counts(self.config)
        recompute_room_roles(self.config)
        await self.storage.async_save(self.config)
        self.hass.config_entries.async_update_entry(self.entry, data={})
        _LOGGER.info(
            "Imported config entry data: %d zone(s), %d room(s)",
            len(self.config.zones),
            len(self.config.rooms),
        )

    def _runtime_snapshot(self) -> dict[str, Any]:
        """Return coordinator data used to refresh platform entities."""
        return {
            "manual_mode_ok": self.manual_mode_ok,
            "zone_count": len(self.config.zones),
            "room_count": len(self.config.rooms),
            "config_revision": self._config_revision,
            "zone_restrictions": dict(self.zone_restrictions),
            "pipeline_error": self._last_pipeline_error,
        }

    @callback
    def async_notify_room_comfort_changed(self, room_id: str) -> None:
        """Refresh paired room number/select entities after comfort edits."""
        async_dispatcher_send(self.hass, SIGNAL_ROOM_COMFORT_CHANGED, room_id)

    @callback
    def async_notify_zone_hvac_mode_changed(self, zone_id: str) -> None:
        """Refresh room climate entities when a zone HVAC mode changes."""
        async_dispatcher_send(self.hass, SIGNAL_ZONE_HVAC_MODE_CHANGED, zone_id)

    async def async_reapply_globals(self) -> None:
        """Reset all zone/room policy inheritable overrides to inherit (FR-036b).

        Preserves comfort set-point/min/max and all transient user overrides.
        Effective values for remaining inherit fields resolve via ``util.inherit``.
        """
        from .util.inherit import reapply_globals_to_config

        reapply_globals_to_config(self.config.zones, self.config.rooms)
        await self.async_save_config()

    async def async_reapply_zone(self, zone_id: str) -> int:
        """Reset rooms in a zone to inherit (FR-036e). Return room count reset.

        Zone overrides and comfort set-point/min/max are unchanged; transient
        user overrides are preserved. Effective values resolve via ``util.inherit``.
        """
        from .util.inherit import reapply_zone_to_rooms

        count = reapply_zone_to_rooms(zone_id, self.config.rooms)
        await self.async_save_config()
        return count

    def sync_room_runtime_to_store(self) -> None:
        """Mirror ephemeral schedule/eco override flags into Store room.runtime_state."""
        from .control.eco_mode import sync_persisted_room_runtime

        for room_id, room in self.config.rooms.items():
            runtime = self.room_runtime.get(room_id)
            if runtime is None:
                continue
            sync_persisted_room_runtime(room, runtime)

    async def async_persist_runtime_checkpoint(self) -> None:
        """Persist zone HVAC runtime counters without a full config save cycle."""
        self.sync_room_runtime_to_store()
        await self.storage.async_save(self.config)

    async def async_flush_runtime(self) -> None:
        """Accrue pending runtime hours and write them to Store."""
        from .control.runtime_tracker import track_all_zones_hvac_runtime

        try:
            track_all_zones_hvac_runtime(self)
            await self.async_persist_runtime_checkpoint()
        except Exception:
            _LOGGER.exception("Failed to flush HVAC runtime to Store")

    async def async_save_config(self, *, room_id: str | None = None) -> None:
        """Persist configuration and refresh entities."""
        recompute_zone_vent_counts(self.config)
        recompute_room_roles(self.config)
        self.sync_room_runtime_to_store()
        await self.storage.async_save(self.config)
        async_update_repairs(self.hass, self.entry, self)
        self._config_revision += 1
        # Refresh UI entities immediately so paired number/select controls stay
        # in sync even when the control pipeline refresh fails or is slow.
        self.async_set_updated_data(self._runtime_snapshot())
        if room_id is not None:
            self.async_notify_room_comfort_changed(room_id)
        try:
            from .lovelace_generator import async_regenerate_lovelace

            await async_regenerate_lovelace(self)
        except OSError as err:
            _LOGGER.debug("Lovelace regenerate skipped after config save: %s", err)
        try:
            await self.async_request_refresh()
        except UpdateFailed as err:
            _LOGGER.debug(
                "Config saved; control pipeline refresh failed: %s", err
            )

    async def async_reload_entities(self) -> None:
        """Request platform entity reload after structural config changes."""
        await self.hass.config_entries.async_reload(self.entry.entry_id)

    def history_sync_status(self) -> dict[str, Any]:
        """Return the current async history sync job state."""
        return self._history_sync.to_dict()

    async def async_start_history_sync(self) -> dict[str, Any]:
        """Kick off a background climate history sync for runtime charts."""
        if self._history_sync.status == "running":
            raise ValueError("History sync is already running")
        self._history_sync = HistorySyncProgress(
            status="running",
            range_id="recorder",
            progress=0,
            message="Starting history sync…",
        )
        self.hass.async_create_task(self._async_run_history_sync())
        return self.history_sync_status()

    async def _async_run_history_sync(self) -> None:
        from .history_sync import async_resolve_ha_history_window, async_sync_zone_history

        zones = list(self.config.zones.items())
        total = max(len(zones), 1)
        retention_days = int(self.config.global_options.runtime_retention_days)
        try:
            start, end = await async_resolve_ha_history_window(
                self.hass,
                self.config.zones,
            )
            for index, (zone_id, zone) in enumerate(zones):
                name = zone.name or zone_id
                self._history_sync = HistorySyncProgress(
                    status="running",
                    range_id="recorder",
                    progress=int((index / total) * 100),
                    message=f"Syncing {name}…",
                )
                await async_sync_zone_history(
                    self.hass,
                    zone,
                    start=start,
                    end=end,
                    retention_days=retention_days,
                )
            await self.async_persist_runtime_checkpoint()
            self._history_sync = HistorySyncProgress(
                status="done",
                range_id="recorder",
                progress=100,
                message="History sync complete.",
                finished_at=datetime.now().astimezone().isoformat(),
            )
            self.async_set_updated_data(self._runtime_snapshot())
        except Exception as err:
            _LOGGER.exception("History sync failed")
            self._history_sync = HistorySyncProgress(
                status="error",
                range_id="recorder",
                progress=0,
                message=f"History sync failed: {err}",
                error=str(err),
                finished_at=datetime.now().astimezone().isoformat(),
            )

    def _async_ensure_devices(self) -> None:
        """Pre-create hub and zone devices before parallel entity platform setup."""
        if self.hass.config_entries.async_get_entry(self.entry.entry_id) is None:
            return

        from homeassistant.helpers import device_registry as dr

        device_registry = dr.async_get(self.hass)
        device_registry.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            **integration_device_info(self.entry.entry_id),
        )
        for zone in self.config.zones.values():
            device_registry.async_get_or_create(
                config_entry_id=self.entry.entry_id,
                **zone_device_info(zone, self.entry.entry_id),
            )

    def _async_track_system_mode(self) -> None:
        """Refresh repairs and entities when Flair structure mode changes."""
        entity_id = self.bridge.find_system_mode_entity_id()
        if entity_id is None:
            return

        if self._unsub_system_mode is not None:
            tracked = getattr(self, "_system_mode_entity_id", None)
            if tracked == entity_id:
                return
            self._unsub_system_mode()
            self._unsub_system_mode = None

        self._system_mode_entity_id = entity_id

        @callback
        def _on_system_mode_change(_event) -> None:
            async_update_repairs(self.hass, self.entry, self)
            self.async_set_updated_data(self._runtime_snapshot())

        self._unsub_system_mode = async_track_state_change_event(
            self.hass,
            [entity_id],
            _on_system_mode_change,
        )

    def _collect_climate_entity_ids(self) -> set[str]:
        """Zone and room set-point climate entities for user-attribution handling."""
        entity_ids = {
            zone.climate_entity_id
            for zone in self.config.zones.values()
            if zone.climate_entity_id
        }
        for room in self.config.rooms.values():
            if room.set_point_source_entity_id:
                entity_ids.add(room.set_point_source_entity_id)
        return entity_ids

    def _collect_control_entity_ids(self) -> set[str]:
        """Entity ids that should trigger an event-driven control cycle."""
        entity_ids: set[str] = set()
        entity_ids.update(self._collect_climate_entity_ids())
        for zone in self.config.zones.values():
            if zone.zone_static_pressure_entity_id:
                entity_ids.add(zone.zone_static_pressure_entity_id)
            if getattr(zone.inheritable_overrides, "motion_entity_ids_source", "inherit") == "custom":
                entity_ids.update(zone_motion_entity_ids_raw(zone))
            if getattr(zone.inheritable_overrides, "entry_entity_ids_source", "inherit") == "custom":
                for sensor in zone_window_door_sensors_raw(zone):
                    if sensor.entity_id:
                        entity_ids.add(sensor.entity_id)
        for room in self.config.rooms.values():
            if room.temperature_entity_id:
                entity_ids.add(room.temperature_entity_id)
            zone = self.config.zones.get(room.zone_id)
            entity_ids.update(effective_motion_entity_ids(room, zone))
            for sensor in effective_window_door_sensors(room, zone):
                if sensor.entity_id:
                    entity_ids.add(sensor.entity_id)
            for vent in room.vents:
                if (
                    vent.vent_zoning_type == VentZoningType.SMART
                    and vent.entity_id
                ):
                    entity_ids.add(vent.entity_id)
                    if vent.duct_pressure_entity_id:
                        entity_ids.add(vent.duct_pressure_entity_id)
        return entity_ids

    async def _async_handle_climate_change(self, event) -> None:
        """Attribute zone climate changes before running the control pipeline."""
        from .control.thermostat_sync import handle_climate_state_change

        entity_id = event.data.get("entity_id")
        if not entity_id:
            return
        dirty = handle_climate_state_change(
            self,
            entity_id,
            event.data.get("old_state"),
            event.data.get("new_state"),
        )
        if dirty:
            await self.async_save_config()
        else:
            await self.async_request_refresh()

    def _find_smart_vent(
        self, entity_id: str
    ) -> tuple[ZoningRoom, Any] | None:
        """Return the configured room and smart vent for a cover entity."""
        for room in self.config.rooms.values():
            for vent in room.vents:
                if (
                    vent.vent_zoning_type == VentZoningType.SMART
                    and vent.entity_id == entity_id
                ):
                    return room, vent
        return None

    async def _async_handle_smart_vent_change(self, event) -> None:
        """Sync live vent position and attribute external cover moves as overrides."""
        from .control.vent_override import (
            consume_matching_pending_vent_write,
            set_vent_position_override,
        )

        entity_id = event.data.get("entity_id")
        if not entity_id:
            return
        match = self._find_smart_vent(entity_id)
        if match is None:
            await self.async_request_refresh()
            return
        room, vent = match
        reported = self.bridge.read_cover_reported_position(entity_id)
        if reported not in (
            VentPosition.OPEN,
            VentPosition.HALF,
            VentPosition.CLOSED,
        ):
            await self.async_request_refresh()
            return

        vent.position = reported
        runtime = self.room_runtime.setdefault(room.room_id, RoomRuntimeState())
        integration_echo = consume_matching_pending_vent_write(
            self, entity_id, reported
        )
        if not integration_echo and set_vent_position_override(
            runtime, entity_id, reported
        ):
            self.events.fire_if_changed(
                "vent_position_override_changed",
                ("vent_position_override", room.room_id, entity_id),
                str(reported),
                {
                    "room_id": room.room_id,
                    "vent_entity_id": entity_id,
                    "active": True,
                    "position": str(reported),
                },
            )
            await self.async_persist_runtime_checkpoint()
        await self.async_request_refresh()

    def _async_track_control_entities(self) -> None:
        """Subscribe to climate/temp/motion/vent state changes for the control loop."""
        entity_ids = self._collect_control_entity_ids()
        climate_ids = self._collect_climate_entity_ids()
        if (
            entity_ids == self._tracked_control_entities
            and climate_ids == self._climate_entity_ids
            and self._unsub_control_entities
        ):
            return
        if self._unsub_control_entities:
            self._unsub_control_entities()
            self._unsub_control_entities = None
        self._tracked_control_entities = set(entity_ids)
        self._climate_entity_ids = set(climate_ids)
        if not entity_ids:
            return

        @callback
        def _on_control_entity_change(event) -> None:
            entity_id = event.data.get("entity_id")
            if entity_id in self._climate_entity_ids:
                self.hass.async_create_task(
                    self._async_handle_climate_change(event)
                )
                return
            if entity_id and self._find_smart_vent(entity_id) is not None:
                self.hass.async_create_task(
                    self._async_handle_smart_vent_change(event)
                )
                return
            self.hass.async_create_task(self.async_request_refresh())

        self._unsub_control_entities = async_track_state_change_event(
            self.hass,
            list(entity_ids),
            _on_control_entity_change,
        )

    async def async_shutdown(self) -> None:
        """Cancel listeners."""
        if self._unsub_control_entities:
            self._unsub_control_entities()
            self._unsub_control_entities = None
        if self._unsub_system_mode:
            self._unsub_system_mode()
            self._unsub_system_mode = None
        if self._remove_interval:
            self._remove_interval()
            self._remove_interval = None

    @callback
    def _async_handle_interval(self, _now: datetime) -> None:
        """Periodic backstop control cycle (FR-023a)."""
        self.hass.async_create_task(self.async_request_refresh())

    async def _async_update_data(self) -> dict[str, Any]:
        """Refresh runtime state and run the control pipeline.

        Pipeline errors are logged but MUST NOT raise UpdateFailed: that would
        set ``last_update_success`` False and mark every CoordinatorEntity
        (sensors, switches, selects, numbers) as unavailable without a UI crash.
        """
        if self.flair_loaded and not self.manual_mode_ok:
            _LOGGER.debug(
                "Skipping vent command path: Flair structure not in Manual mode"
            )
            return

        try:
            await self.pipeline.async_run(self)
            self._last_pipeline_error = None
        except Exception as err:
            self._last_pipeline_error = str(err)
            _LOGGER.exception(
                "Control pipeline failed (entities stay available): %s", err
            )

        try:
            self._async_track_system_mode()
            self._async_track_control_entities()
            async_update_repairs(self.hass, self.entry, self)
        except Exception as err:
            _LOGGER.exception(
                "Post-pipeline bookkeeping failed (entities stay available): %s",
                err,
            )

        return self._runtime_snapshot()


def verify_no_generated_automations(hass: HomeAssistant, entry_id: str) -> None:
    """Verify this integration did not create automation/script entities."""
    registry = er.async_get(hass)
    for entity in registry.entities.values():
        if entity.config_entry_id != entry_id:
            continue
        if entity.platform in _FORBIDDEN_PLATFORMS:
            msg = (
                f"Integration guard violated: unexpected {entity.platform} entity "
                f"{entity.entity_id} owned by config entry {entry_id}"
            )
            raise RuntimeError(msg)

    _LOGGER.debug(
        "Verified zero automation/script entities for config entry %s", entry_id
    )
