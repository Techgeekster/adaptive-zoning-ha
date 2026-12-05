"""Per-room control-cycle runtime.

Most fields are ephemeral. ``schedule_override_active`` and
``override_eco_mode_active`` are mirrored to ``ZoningRoom.runtime_state`` for
Store persistence across restarts (FR-015g / FR-015j).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .enums import VentPosition


@dataclass
class RoomRuntimeState:
    """Ephemeral control-cycle state for a zoning room."""

    last_motion_at: datetime | None = None
    sensor_unavailable_since: datetime | None = None
    vent_unavailable_since: datetime | None = None
    sensor_fallback_active: bool = False
    vent_fallback_active: bool = False
    connection_lost_script_fired: bool = False
    active_outage_entity_ids: set[str] = field(default_factory=set)
    last_commanded_positions: dict[str, VentPosition] = field(default_factory=dict)
    vent_command_mismatch: bool = False
    mismatch_entity_ids: set[str] = field(default_factory=set)
    mismatch_detected_at: dict[str, datetime] = field(default_factory=dict)
    last_smart_command_at: datetime | None = None
    schedule_override_active: bool = False
    override_eco_mode_active: bool = False
    # Eco fan watch (equalize / set-point drift) — ephemeral.
    eco_watch_started_at: datetime | None = None
    eco_watch_baseline_temp: float | None = None
    eco_watch_kind: str | None = None
    eco_period_escalate: bool = False
    # Smart vent entity_id → locked Open/Half/Closed (FR-015l).
    vent_position_overrides: dict[str, VentPosition] = field(default_factory=dict)
    # When each vent override started (timeout clock; mirrored to Store).
    vent_position_override_at: dict[str, datetime] = field(default_factory=dict)
    # Current extension-owned schedule block (ephemeral; FR-018).
    current_schedule_block_id: str | None = None
    # Fingerprint of the applied block's own fields (set_point/min/max/etc.),
    # so editing the *currently active* block is detected even though its
    # block_id does not change.
    current_schedule_block_signature: tuple | None = None
    schedule_fan_preference: bool = False
    # When manual override was set (for timeout expiry); runtime-only.
    manual_override_at: datetime | None = None
