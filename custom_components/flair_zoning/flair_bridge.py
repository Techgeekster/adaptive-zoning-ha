"""Bridge to the existing Flair integration entities."""

from __future__ import annotations

import logging
import time

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from .models import HvacAction, HvacMode, VentPosition
from .models.zone import ThermostatZone

_LOGGER = logging.getLogger(__name__)

FLAIR_DOMAIN = "flair"
MANUAL_MODE_STATE = "manual"
SYSTEM_MODE_SUFFIX = "_system_mode"

# Flair vents are tilt dampers: use set_cover_tilt_position (0/50/100).
VENT_POSITION_TO_TILT_PERCENT: dict[VentPosition, int] = {
    VentPosition.OPEN: 100,
    VentPosition.HALF: 50,
    VentPosition.CLOSED: 0,
}

# Map HA climate.hvac_mode (and common aliases) → zoning HvacMode.
# Eco is zoning-only and never mapped from climate.
_CLIMATE_MODE_MAP: dict[str, HvacMode] = {
    "off": HvacMode.OFF,
    "cool": HvacMode.COOL,
    "heat": HvacMode.HEAT,
    "heat_cool": HvacMode.HEAT_COOL,
    "auto": HvacMode.HEAT_COOL,
    "fan_only": HvacMode.FAN,
    "fan": HvacMode.FAN,
    "dry": HvacMode.FAN,
}

_HVAC_MODE_TO_CLIMATE: dict[HvacMode, str] = {
    HvacMode.OFF: "off",
    HvacMode.COOL: "cool",
    HvacMode.HEAT: "heat",
    HvacMode.HEAT_COOL: "heat_cool",
    HvacMode.FAN: "fan_only",
}

# Preferred write aliases when the climate entity does not list the primary value.
_HVAC_MODE_WRITE_ALIASES: dict[HvacMode, tuple[str, ...]] = {
    HvacMode.OFF: ("off",),
    HvacMode.COOL: ("cool",),
    HvacMode.HEAT: ("heat",),
    HvacMode.HEAT_COOL: ("heat_cool", "auto"),
    HvacMode.FAN: ("fan_only", "fan"),
}

# Zone modes chosen in Flair Zoning must not be replaced by linked climate auto/heat_cool.
_STICKY_ZONE_HVAC_MODES = frozenset(
    {HvacMode.COOL, HvacMode.HEAT, HvacMode.OFF, HvacMode.FAN}
)


def map_climate_hvac_mode(raw: str | None) -> HvacMode | None:
    """Map a climate entity hvac_mode string to HvacMode, or None if unknown."""
    if raw is None:
        return None
    return _CLIMATE_MODE_MAP.get(str(raw).strip().lower())


def climate_hvac_mode_for_zone(mode: HvacMode) -> str | None:
    """HA climate.set_hvac_mode service value for a non-Eco zone mode."""
    return _HVAC_MODE_TO_CLIMATE.get(mode)


def resolve_climate_hvac_mode_for_write(
    mode: HvacMode,
    supported_modes: list[str] | None,
) -> str | None:
    """Pick a climate.set_hvac_mode value supported by the target entity."""
    aliases = _HVAC_MODE_WRITE_ALIASES.get(mode)
    if not aliases:
        return None
    if not supported_modes:
        return aliases[0]
    supported = {str(item).strip().lower() for item in supported_modes}
    for alias in aliases:
        if alias in supported:
            return alias
    return None


def map_climate_hvac_action(raw: str | None) -> HvacAction | None:
    """Map a linked climate ``hvac_action`` attribute to zoning runtime."""
    if raw is None:
        return None
    key = str(raw).strip().lower()
    return {
        "off": HvacAction.OFF,
        "heating": HvacAction.HEATING,
        "cooling": HvacAction.COOLING,
        "preheating": HvacAction.HEATING,
        "defrosting": HvacAction.HEATING,
        "fan": HvacAction.FAN,
        "fan_only": HvacAction.FAN,
        "idle": HvacAction.IDLE,
        "dry": HvacAction.IDLE,
        "drying": HvacAction.IDLE,
    }.get(key)


def sync_zone_hvac_action_from_climate(
    hass: HomeAssistant, zone: ThermostatZone
) -> bool:
    """Pull linked climate ``hvac_action`` into zone runtime state."""
    if not zone.climate_entity_id:
        return False
    state = hass.states.get(zone.climate_entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return False
    mapped = map_climate_hvac_action(state.attributes.get("hvac_action"))
    if mapped is None or mapped == zone.runtime_state.hvac_action:
        return False
    zone.runtime_state.hvac_action = mapped
    return True


def sync_zone_hvac_mode_from_climate(
    hass: HomeAssistant,
    zone: ThermostatZone,
) -> bool:
    """Update zone.hvac_mode from the linked climate entity. Return True if changed.

    When the zone is in Eco, climate mode must not overwrite the zoning Eco mode.
    """
    if zone.hvac_mode == HvacMode.ECO:
        return False
    entity_id = zone.climate_entity_id
    if not entity_id:
        return False
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return False
    mapped = map_climate_hvac_mode(state.state)
    if mapped is None:
        # Some climates report mode in attributes when state is a temperature.
        mapped = map_climate_hvac_mode(state.attributes.get("hvac_mode"))
    if mapped is None or mapped == zone.hvac_mode:
        return False
    # Linked thermostats often stay on auto/heat_cool while actively cooling/heating.
    # Do not downgrade an explicit zoning Cool/Heat/Off/Fan selection.
    # Zone Cool must never become Heat (or vice versa) just because the
    # physical thermostat reports a different mode after a demand-call or echo.
    # Exception: an Off caused by the schedule (not a user's explicit Off pick)
    # is a manual override opportunity, same as a room set-point change already
    # gets in resume_zone_from_scheduled_off — a direct thermostat mode change
    # should resume the zone too, using the mode the thermostat now reports.
    schedule_caused_off = (
        zone.hvac_mode == HvacMode.OFF
        and zone.runtime_state.schedule_off_active
        and not zone.runtime_state.demand_call_active
    )
    if zone.hvac_mode in _STICKY_ZONE_HVAC_MODES and not schedule_caused_off:
        return False
    zone.hvac_mode = mapped
    # The physical thermostat is now the source of truth for this mode; a
    # stale schedule-off resume point no longer applies.
    zone.runtime_state.schedule_off_active = False
    zone.runtime_state.schedule_off_previous_mode = None
    return True


def _percent_to_vent_position(percent: int) -> VentPosition:
    """Map 0–100 percent to Open / Half / Closed."""
    if percent >= 75:
        return VentPosition.OPEN
    if percent <= 25:
        return VentPosition.CLOSED
    return VentPosition.HALF


class FlairBridge:
    """Read Flair entities and issue vent cover commands."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize bridge."""
        self.hass = hass
        self._system_mode_entity_id: str | None = None
        self._hvac_write_retry_after: dict[str, float] = {}

    def suggest_duct_pressure_entity_id(self, cover_entity_id: str) -> str:
        """Return the conventional Flair duct pressure sensor for a vent cover."""
        object_id = cover_entity_id.split(".", 1)[-1]
        return f"sensor.{object_id}_duct_pressure"

    def find_system_mode_entity_id(self) -> str | None:
        """Locate the Flair structure system mode select entity."""
        if self._system_mode_entity_id:
            state = self.hass.states.get(self._system_mode_entity_id)
            if state is not None:
                return self._system_mode_entity_id

        registry = er.async_get(self.hass)
        for entity in registry.entities.values():
            if entity.platform != FLAIR_DOMAIN:
                continue
            if entity.entity_id.endswith(SYSTEM_MODE_SUFFIX):
                self._system_mode_entity_id = entity.entity_id
                return entity.entity_id

        for state in self.hass.states.async_all("select"):
            if state.entity_id.endswith(SYSTEM_MODE_SUFFIX):
                entry = registry.async_get(state.entity_id)
                if entry and entry.platform == FLAIR_DOMAIN:
                    self._system_mode_entity_id = state.entity_id
                    return state.entity_id

        return None

    def is_structure_manual(self) -> bool:
        """Return True when the Flair structure is in Manual system mode."""
        entity_id = self.find_system_mode_entity_id()
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return False
        return state.state.lower() == MANUAL_MODE_STATE

    def read_duct_pressure_kpa(self, entity_id: str) -> float | None:
        """Read a duct pressure sensor value in kPa."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            _LOGGER.debug(
                "Invalid duct pressure state for %s: %s", entity_id, state.state
            )
            return None

    def read_cover_reported_position(self, entity_id: str) -> VentPosition | None:
        """Map a Flair cover state to a vent position when possible.

        Prefer ``current_tilt_position`` (Flair vent dampers), then
        ``current_position``, then open/closed state.
        """
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None

        for attr in ("current_tilt_position", "current_position"):
            raw = state.attributes.get(attr)
            if raw is None:
                continue
            try:
                return _percent_to_vent_position(int(raw))
            except (TypeError, ValueError):
                continue

        if state.state == "closed":
            return VentPosition.CLOSED
        if state.state == "open":
            return VentPosition.OPEN
        return None

    def read_climate_snapshot(
        self, entity_id: str | None
    ) -> dict[str, float | str | None] | None:
        """Read current temp, targets, and hvac_action from a climate entity."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        attrs = state.attributes

        def _float(key: str) -> float | None:
            raw = attrs.get(key)
            if raw is None:
                return None
            try:
                return float(raw)
            except (TypeError, ValueError):
                return None

        return {
            "current_temperature": _float("current_temperature"),
            "temperature": _float("temperature"),
            "target_temp_high": _float("target_temp_high"),
            "target_temp_low": _float("target_temp_low"),
            "hvac_action": attrs.get("hvac_action"),
            "state": state.state,
        }

    async def async_set_climate_temperature(
        self,
        entity_id: str | None,
        *,
        temperature: float | None = None,
        target_temp_high: float | None = None,
        target_temp_low: float | None = None,
    ) -> bool:
        """Write climate temperature target(s). Return True on success."""
        if not entity_id:
            return False
        data: dict[str, object] = {"entity_id": entity_id}
        if temperature is not None:
            data["temperature"] = temperature
        if target_temp_high is not None:
            data["target_temp_high"] = target_temp_high
        if target_temp_low is not None:
            data["target_temp_low"] = target_temp_low
        if len(data) == 1:
            return False
        try:
            await self.hass.services.async_call(
                "climate",
                "set_temperature",
                data,
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 — never abort control pipeline
            _LOGGER.warning(
                "Failed climate set_temperature for %s (%s): %s",
                entity_id,
                data,
                err,
            )
            return False
        return True

    async def async_set_climate_hvac_mode(
        self,
        entity_id: str | None,
        mode: HvacMode | str,
    ) -> bool:
        """Write climate HVAC mode. Eco is zoning-only and must not be written."""
        if not entity_id:
            return False
        if isinstance(mode, HvacMode):
            if mode == HvacMode.ECO:
                return False
            state = self.hass.states.get(entity_id)
            supported = None
            if state is not None:
                raw_modes = state.attributes.get("hvac_modes")
                if isinstance(raw_modes, (list, tuple)):
                    supported = [str(item) for item in raw_modes]
            climate_mode = resolve_climate_hvac_mode_for_write(mode, supported)
            if climate_mode is None and supported is not None:
                _LOGGER.warning(
                    "No supported climate hvac_mode for zone mode %s on %s "
                    "(supported=%s)",
                    mode,
                    entity_id,
                    supported,
                )
                return False
            if climate_mode is None:
                climate_mode = climate_hvac_mode_for_zone(mode)
        else:
            climate_mode = str(mode).strip().lower()
            if climate_mode in ("eco",):
                return False
        if not climate_mode:
            return False
        if time.monotonic() < self._hvac_write_retry_after.get(entity_id, 0.0):
            return False
        try:
            await self.hass.services.async_call(
                "climate",
                "set_hvac_mode",
                {"entity_id": entity_id, "hvac_mode": climate_mode},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 — never abort control pipeline
            # Back off so a rate-limited cloud API is not hammered every cycle.
            self._hvac_write_retry_after[entity_id] = time.monotonic() + 300.0
            _LOGGER.warning(
                "Failed climate set_hvac_mode for %s → %s: %s",
                entity_id,
                climate_mode,
                err,
            )
            return False
        self._hvac_write_retry_after.pop(entity_id, None)
        return True

    async def async_set_vent_position(
        self,
        entity_id: str,
        position: VentPosition,
        *,
        manual_mode_ok: bool,
    ) -> bool:
        """Command a smart vent cover via tilt position (Flair damper API).

        Vent commands are blocked when the Flair structure is not in Manual mode.
        Failures are logged and return False without raising.
        """
        if not manual_mode_ok:
            _LOGGER.warning(
                "Blocked vent command for %s: Flair structure not in Manual mode",
                entity_id,
            )
            return False

        if position not in VENT_POSITION_TO_TILT_PERCENT:
            _LOGGER.debug(
                "Position %s is not commandable on smart vent %s", position, entity_id
            )
            return False

        tilt = VENT_POSITION_TO_TILT_PERCENT[position]
        try:
            await self.hass.services.async_call(
                "cover",
                "set_cover_tilt_position",
                {
                    "entity_id": entity_id,
                    "tilt_position": tilt,
                },
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 — never abort control pipeline
            _LOGGER.warning(
                "Failed vent command for %s → tilt %s (%s): %s",
                entity_id,
                tilt,
                position,
                err,
            )
            return False
        return True

    def system_mode_state(self) -> State | None:
        """Return the current Flair system mode state, if discovered."""
        entity_id = self.find_system_mode_entity_id()
        if not entity_id:
            return None
        return self.hass.states.get(entity_id)
