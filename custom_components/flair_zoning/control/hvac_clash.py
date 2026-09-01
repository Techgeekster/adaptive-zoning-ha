"""Multi-zone HVAC clash detection and bus events (FR-004a–c, FR-041b)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from ..models.enums import HvacAction

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator


def _effective_clash_debounce_minutes(coordinator: FlairZoningCoordinator) -> int:
    options = coordinator.config.global_options
    return max(1, int(options.hvac_clash_debounce_minutes))


def _clash_zones(coordinator: FlairZoningCoordinator) -> tuple[list[str], list[str]]:
    heating: list[str] = []
    cooling: list[str] = []
    for zone in coordinator.config.zones.values():
        action = zone.runtime_state.hvac_action
        if action == HvacAction.HEATING:
            heating.append(zone.zone_id)
        elif action == HvacAction.COOLING:
            cooling.append(zone.zone_id)
    return heating, cooling


def _zone_names(coordinator: FlairZoningCoordinator, zone_ids: list[str]) -> list[str]:
    zones = coordinator.config.zones
    return [zones[zid].name for zid in zone_ids if zid in zones]


async def _async_invoke_hvac_clash_script(
    coordinator: FlairZoningCoordinator,
    *,
    heating: list[str],
    cooling: list[str],
    debounce_minutes: int,
) -> None:
    """Call the optional global HVAC clash script once per episode."""
    script_id = coordinator.config.global_options.hvac_clash_script_entity_id
    if not script_id:
        return
    zones = coordinator.config.zones
    object_id = script_id.removeprefix("script.")
    try:
        await coordinator.hass.services.async_call(
            "script",
            object_id,
            {
                "heating_zones": heating,
                "cooling_zones": cooling,
                "heating_zone_names": _zone_names(coordinator, heating),
                "cooling_zone_names": _zone_names(coordinator, cooling),
                "thermostat_entities": [
                    zones[zid].climate_entity_id
                    for zid in heating + cooling
                    if zones.get(zid) and zones[zid].climate_entity_id
                ],
                "clash_duration_minutes": debounce_minutes,
            },
            blocking=False,
        )
    except Exception:  # noqa: BLE001 — script failures must not break control
        import logging

        logging.getLogger(__name__).exception(
            "HVAC clash script %s failed", script_id
        )


async def async_run_hvac_clash_stage(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Detect opposing heat/cool across zones; fire ``hvac_clash_changed`` once per episode."""
    zones = coordinator.config.zones
    if len(zones) < 2:
        heating: list[str] = []
        cooling: list[str] = []
        opposing = False
    else:
        heating, cooling = _clash_zones(coordinator)
        opposing = bool(heating and cooling)

    now = datetime.now().astimezone()
    debounce = timedelta(minutes=_effective_clash_debounce_minutes(coordinator))
    since = coordinator._hvac_clash_opposing_since
    active = coordinator._hvac_clash_active

    if not opposing:
        coordinator._hvac_clash_opposing_since = None
        if active:
            coordinator._hvac_clash_active = False
            coordinator.events.fire_hvac_clash_changed(
                active=False,
                heating_zones=[],
                cooling_zones=[],
            )
            for zone in zones.values():
                zone.runtime_state.hvac_clash_active = False
            return True
        return False

    if since is None:
        coordinator._hvac_clash_opposing_since = now
        return False

    if now - since < debounce:
        return False

    if active:
        return False

    coordinator._hvac_clash_active = True
    coordinator.events.fire_hvac_clash_changed(
        active=True,
        heating_zones=heating,
        cooling_zones=cooling,
    )
    for zone in zones.values():
        zone.runtime_state.hvac_clash_active = (
            zone.zone_id in heating or zone.zone_id in cooling
        )

    await _async_invoke_hvac_clash_script(
        coordinator,
        heating=heating,
        cooling=cooling,
        debounce_minutes=int(debounce.total_seconds() // 60),
    )
    return True
