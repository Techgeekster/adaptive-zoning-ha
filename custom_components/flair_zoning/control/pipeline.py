"""Ordered control evaluation pipeline."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification

from ..models import VentPosition, VentZoningType
from ..models.room_runtime import RoomRuntimeState
from .comfort import async_run_comfort_stage
from .fallback import async_run_fallback_stage
from .hvac_clash import async_run_hvac_clash_stage
from .open_response import async_run_open_response_stage
from .safety import (
    async_apply_inactive_room_safety_modes,
    async_apply_pressure_safety,
    evaluate_pressure_safety,
    zone_restriction_summaries,
)
from ..flair_bridge import (
    sync_zone_hvac_mode_from_climate,
)
from .schedule_engine import async_run_schedule_stage
from .runtime_tracker import track_all_zones_hvac_runtime
from .thermostat_sync import (
    async_run_demand_call_stage,
    async_run_fan_hold_stage,
    is_pending_write,
)
from .vent_control import (
    async_apply_zone_vent_plans,
    clamp_plans_to_back_pressure,
    plan_zone_vent_targets,
)

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator

_LOGGER = logging.getLogger(__name__)

# How long a reported≠commanded mismatch must persist before safe fallback (US3).
MISMATCH_VERIFY_SECONDS = 45


class ControlPipeline:
    """Run safety checks before comfort, vent control, and fallback logic."""

    async def async_run(self, coordinator: FlairZoningCoordinator) -> None:
        """Evaluate safety → comfort → vent targets → fallback."""
        mode_dirty = self._sync_zone_hvac_modes(coordinator)
        action_dirty = track_all_zones_hvac_runtime(coordinator)
        if mode_dirty or action_dirty:
            try:
                await coordinator.async_persist_runtime_checkpoint()
            except Exception:
                _LOGGER.exception("Runtime checkpoint save failed")
        safety_dirty = await self._async_run_safety(coordinator)
        schedule_dirty = await async_run_schedule_stage(coordinator)
        comfort_dirty = await async_run_comfort_stage(coordinator)
        open_response_dirty = await async_run_open_response_stage(coordinator)
        inactive_safety_mode_dirty = await async_apply_inactive_room_safety_modes(
            coordinator
        )
        fan_hold_dirty = await async_run_fan_hold_stage(coordinator)
        demand_dirty = await async_run_demand_call_stage(coordinator)
        vent_dirty = await self._async_run_vent_control(coordinator)
        mismatch_dirty = await self._async_verify_vent_commands(coordinator)
        fallback_dirty = await async_run_fallback_stage(coordinator)
        clash_dirty = await async_run_hvac_clash_stage(coordinator)
        if (
            mode_dirty
            or action_dirty
            or safety_dirty
            or schedule_dirty
            or comfort_dirty
            or inactive_safety_mode_dirty
            or open_response_dirty
            or fan_hold_dirty
            or demand_dirty
            or vent_dirty
            or mismatch_dirty
            or fallback_dirty
            or clash_dirty
        ):
            coordinator.sync_room_runtime_to_store()
            await coordinator.storage.async_save(coordinator.config)

    def _sync_zone_hvac_modes(self, coordinator: FlairZoningCoordinator) -> bool:
        """Pull live climate hvac_mode into each zone before comfort/vents."""
        dirty = False
        for zone_id, zone in coordinator.config.zones.items():
            if zone.climate_entity_id and is_pending_write(
                coordinator, zone.climate_entity_id
            ):
                continue
            previous = zone.hvac_mode
            if not sync_zone_hvac_mode_from_climate(coordinator.hass, zone):
                continue
            dirty = True
            coordinator.events.fire_if_changed(
                "zone_hvac_mode_changed",
                ("zone_hvac_mode", zone_id),
                str(zone.hvac_mode),
                {
                    "zone_id": zone_id,
                    "mode": str(zone.hvac_mode),
                    "previous_mode": str(previous),
                    "source": "climate",
                },
            )
            _LOGGER.debug(
                "Zone %s hvac_mode synced from climate: %s → %s",
                zone_id,
                previous,
                zone.hvac_mode,
            )
            coordinator.async_notify_zone_hvac_mode_changed(zone_id)
        return dirty

    async def _async_run_safety(self, coordinator: FlairZoningCoordinator) -> bool:
        """Duct/static pressure override, then zone restriction accounting."""
        dirty = False
        pressure = evaluate_pressure_safety(
            coordinator.hass, coordinator.config, coordinator.bridge
        )
        coordinator.pressure_safety = {
            "block_further_restriction": pressure.block_further_restriction,
            "force_open_entity_ids": sorted(pressure.force_open_entity_ids),
            "triggered": [
                {
                    "zone_id": zone_id,
                    "vent_entity_id": entity_id,
                    "pressure": value,
                }
                for zone_id, entity_id, value in pressure.triggered_vents
            ],
        }
        if pressure.force_open_entity_ids:
            dirty = await async_apply_pressure_safety(coordinator, pressure)

        summaries = zone_restriction_summaries(coordinator.config)
        coordinator.zone_restrictions = {
            zone_id: {
                "vent_count": summary.vent_count,
                "weight_sum": summary.weight_sum,
                "max_allowed_weight": summary.max_allowed_weight,
                "at_or_over_limit": summary.at_or_over_limit,
                "block_further_restriction": (
                    pressure.block_further_restriction or summary.at_or_over_limit
                ),
            }
            for zone_id, summary in summaries.items()
        }
        for zone_id, summary in summaries.items():
            if summary.at_or_over_limit:
                coordinator.events.fire_if_changed(
                    "safety_override",
                    ("back_pressure", zone_id),
                    True,
                    {
                        "zone_id": zone_id,
                        "safety_type": "back_pressure",
                        "vent_entity_id": None,
                        "action_taken": "block_further_closed",
                    },
                )
            _LOGGER.debug(
                "Zone %s restriction sum=%.2f / limit=%.2f (vents=%d, over=%s)",
                zone_id,
                summary.weight_sum,
                summary.max_allowed_weight,
                summary.vent_count,
                summary.at_or_over_limit,
            )
        return dirty

    async def _async_run_vent_control(
        self, coordinator: FlairZoningCoordinator
    ) -> bool:
        """Apply FR-016 comfort vent plans with back-pressure clamping."""
        dirty = False
        global_options = coordinator.config.global_options
        force_open = set(coordinator.pressure_safety.get("force_open_entity_ids", []))
        pressure_block = bool(
            coordinator.pressure_safety.get("block_further_restriction", False)
        )

        from ..util.inherit import (
            effective_zone_max_restriction_ratio,
            effective_zone_obstructed_weight,
        )
        from .open_response import room_open_response_suspend_blocks_conditioning

        rooms_by_zone: dict[str, list] = {}
        for room in coordinator.config.rooms.values():
            rooms_by_zone.setdefault(room.zone_id, []).append(room)

        for zone_id, zone in coordinator.config.zones.items():
            rooms = rooms_by_zone.get(zone_id, [])
            if not rooms:
                continue
            plans = plan_zone_vent_targets(
                coordinator.hass,
                zone,
                rooms,
                global_options,
                room_runtimes=coordinator.room_runtime,
                open_response_suspended_rooms={
                    room.room_id
                    for room in rooms
                    if room_open_response_suspend_blocks_conditioning(coordinator, room)
                },
            )
            if not plans:
                continue
            restriction = coordinator.zone_restrictions.get(zone_id, {})
            vent_count = int(restriction.get("vent_count", zone.total_vent_count or 0))
            block = pressure_block or bool(
                restriction.get("block_further_restriction", False)
            )
            final = clamp_plans_to_back_pressure(
                rooms,
                plans,
                vent_count=vent_count,
                obstructed_weight=effective_zone_obstructed_weight(
                    zone, global_options
                ),
                block_further_restriction=block,
                max_restriction_ratio=effective_zone_max_restriction_ratio(
                    zone, global_options
                ),
            )
            # Pressure safety: forced vents stay Open.
            for room in rooms:
                for vent in room.vents:
                    if vent.entity_id and vent.entity_id in force_open:
                        final[vent.entity_id] = VentPosition.OPEN
            if await async_apply_zone_vent_plans(
                coordinator, rooms, final, skip_entity_ids=force_open
            ):
                dirty = True
        return dirty

    async def _async_verify_vent_commands(
        self, coordinator: FlairZoningCoordinator
    ) -> bool:
        """Detect persistent command≠reported mismatch; safe fallback Half (T135)."""
        dirty = False
        now = datetime.now().astimezone()
        verify_after = timedelta(seconds=MISMATCH_VERIFY_SECONDS)

        for room_id, room in coordinator.config.rooms.items():
            runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
            mismatched: set[str] = set()
            for vent in room.vents:
                if vent.vent_zoning_type != VentZoningType.SMART or not vent.entity_id:
                    continue
                commanded = runtime.last_commanded_positions.get(vent.entity_id)
                if commanded is None:
                    continue
                reported = coordinator.bridge.read_cover_reported_position(
                    vent.entity_id
                )
                if reported is None or reported == commanded:
                    runtime.mismatch_detected_at.pop(vent.entity_id, None)
                    continue
                first_seen = runtime.mismatch_detected_at.get(vent.entity_id)
                if first_seen is None:
                    runtime.mismatch_detected_at[vent.entity_id] = now
                    continue
                if now - first_seen < verify_after:
                    continue
                mismatched.add(vent.entity_id)
                fallback = VentPosition.HALF
                ok = await coordinator.bridge.async_set_vent_position(
                    vent.entity_id,
                    fallback,
                    manual_mode_ok=coordinator.manual_mode_ok,
                )
                if ok and vent.position != fallback:
                    vent.position = fallback
                    runtime.last_commanded_positions[vent.entity_id] = fallback
                    dirty = True
                coordinator.events.fire_if_changed(
                    "vent_command_mismatch",
                    ("vent_mismatch", vent.entity_id),
                    f"{commanded}:{reported}",
                    {
                        "room_id": room_id,
                        "zone_id": room.zone_id,
                        "vent_entity_id": vent.entity_id,
                        "commanded_position": str(commanded),
                        "reported_position": str(reported),
                        "fallback_position": str(fallback),
                        "cleared": False,
                    },
                )
                persistent_notification.async_create(
                    coordinator.hass,
                    (
                        f"Flair Zoning: vent {vent.entity_id} reported "
                        f"{reported} after command {commanded}; commanded {fallback}."
                    ),
                    title="Flair Zoning vent mismatch",
                    notification_id=f"flair_zoning_mismatch_{vent.entity_id}",
                )

            prev = runtime.vent_command_mismatch
            runtime.mismatch_entity_ids = mismatched
            runtime.vent_command_mismatch = bool(mismatched)
            if prev and not mismatched:
                for entity_id in list(runtime.last_commanded_positions):
                    coordinator.events.fire_if_changed(
                        "vent_command_mismatch",
                        ("vent_mismatch", entity_id),
                        "cleared",
                        {
                            "room_id": room_id,
                            "zone_id": room.zone_id,
                            "vent_entity_id": entity_id,
                            "cleared": True,
                        },
                    )
        return dirty
