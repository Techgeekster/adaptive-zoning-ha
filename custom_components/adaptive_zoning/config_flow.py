"""Config flow for Flair Zoning."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigFlowResult
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    DEFAULT_CONNECTION_ALERT_GRACE_MINUTES,
    DEFAULT_CONTROL_INTERVAL_SECONDS,
    DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA,
    DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES,
    DEFAULT_MAX,
    DEFAULT_MAX_RESTRICTION_RATIO,
    DEFAULT_MIN,
    DEFAULT_SET_POINT,
    DEFAULT_SET_POINT_THRESHOLD,
    DEFAULT_INACTIVE_SET_POINT_THRESHOLD,
    DEFAULT_TEMPERATURE_UNIT,
    DOMAIN,
    INTEGRATION_NAME,
    VENT_STEP_DESCRIPTION,
)
from .device_registry import async_cleanup_orphan_zone_room_registry
from .flair_bridge import FLAIR_DOMAIN
from .models import (
    GlobalOptions,
    HvacMode,
    InheritTriState,
    OpenResponse,
    SuspendZoneThermostatMode,
    ThermostatZone,
    VentZoningType,
    WindowDoorSensor,
    ZoningRoom,
)
from .storage import FlairZoningStorage, new_room_with_inherit_defaults
from .util.comfort import (
    comfort_global_display,
    comfort_source_select_labels,
    inactive_threshold_source_select_labels,
    normalize_comfort_source_option,
    normalize_threshold_source_option,
    threshold_source_select_labels,
)
from .util.select_labels import config_flow_inherit_select_selector
from .util.validation import (
    parse_vent_rows,
    uniqueness_errors_for_room,
    uniqueness_errors_for_zone,
    validate_global_comfort_band,
    validate_room_config,
)
from .util.vent_fields import (
    MAX_VENTS_PER_ROOM,
    VENT_FIELD_ENTITY,
    VENT_FIELD_NAME,
    VENT_FIELD_TYPE,
    legacy_vent_keys_for_index,
    read_vent_section,
    vent_keys_for_index,
    vent_section_key,
    vent_section_keys_for_index,
)

_LOGGER = logging.getLogger(__name__)

_INTEGRATION_ROOT = Path(__file__).resolve().parent
_TRANSLATIONS_FILE = _INTEGRATION_ROOT / "translations" / "en.json"
try:
    _MANIFEST_VERSION = json.loads(
        (_INTEGRATION_ROOT / "manifest.json").read_text(encoding="utf-8")
    ).get("version", "unknown")
except (OSError, json.JSONDecodeError, AttributeError):
    _MANIFEST_VERSION = "unknown"
_LOGGER.debug(
    "Config flow package=%s version=%s translations_present=%s",
    _INTEGRATION_ROOT.name,
    _MANIFEST_VERSION,
    _TRANSLATIONS_FILE.is_file(),
)

CONF_MANUAL_ACK = "manual_mode_ack"
CONF_TEMPERATURE_UNIT = "temperature_unit"
CONF_ZONE_NAME = "zone_name"
CONF_CLIMATE_ENTITY = "climate_entity"
CONF_AREA_ID = "Home Assistant area"
CONF_SKIP_ROOM = "skip_room"
CONF_ROOM_NAME = "room_name"
CONF_SET_POINT = "set_point"
CONF_MIN = "min"
CONF_MAX = "max"
CONF_SET_POINT_SOURCE = "set_point_source"
CONF_MIN_SOURCE = "min_source"
CONF_MAX_SOURCE = "max_source"
CONF_THRESHOLD_SOURCE = "set_point_threshold_source"
CONF_THRESHOLD_VALUE = "set_point_threshold_value"
CONF_INACTIVE_THRESHOLD_SOURCE = "inactive_set_point_threshold_source"
CONF_INACTIVE_THRESHOLD_VALUE = "inactive_set_point_threshold_value"
CONF_DEFAULT_SET_POINT = "default_set_point"
CONF_DEFAULT_MIN = "default_min"
CONF_DEFAULT_MAX = "default_max"
CONF_VENT_ENTITY_ID = "vent_entity_id"
CONF_VENT_ZONING_TYPE = "vent_zoning_type"
CONF_TEMPERATURE_ENTITY = "temperature_entity_id"
CONF_SET_POINT_CLIMATE = "set_point_source_entity_id"
CONF_HVAC_MODE = "hvac_mode"
CONF_SUSPEND_ZONE_MODE = "suspend_zone_thermostat_mode"
CONF_STATIC_PRESSURE = "zone_static_pressure_entity_id"
CONF_CONNECTION_SCRIPT = "connection_lost_script_entity_id"
CONF_MOTION_ENABLED = "motion_enabled"
CONF_MOTION_ENTITY = "motion_entity_id"
CONF_MOTION_TIMEOUT = "motion_timeout_minutes"
CONF_WINDOW_DOOR_ENTITIES = "window_door_entity_ids"
CONF_HVAC_CLASH_SCRIPT = "hvac_clash_script_entity_id"
CONF_OUTDOOR_TEMPERATURE_ENTITY = "outdoor_temperature_entity_id"
CONF_ECO_MODE_DEFAULT = "eco_mode_default"
CONF_MENU_ACTION = "menu_action"
CONF_CONFIRM_DELETE = "I confirm this deletion"
CONF_CONFIRM_DELETE_ZONE = (
    "I confirm deleting this zone and all of its rooms"
)
CONF_ZONE_ID = "zone_id"
CONF_ROOM_ID = "room_id"
CONF_VENT_COUNT = "vent_count"
CONF_ADD_ANOTHER_ROOM = "add_another_room"
CONF_ADD_ANOTHER_ZONE = "add_another_zone"
CONF_PENDING_ROOM = "pending_room"
CONF_PENDING_ROOM_CONTEXT = "pending_room_context"
CONF_SETUP_PHASE = "setup_phase"
SETUP_PHASE_ZONE = "zone"
SETUP_PHASE_ROOM = "room"

COMFORT_FIELD_SPECS = (
    ("set_point", CONF_SET_POINT_SOURCE, CONF_SET_POINT),
    ("min", CONF_MIN_SOURCE, CONF_MIN),
    ("max", CONF_MAX_SOURCE, CONF_MAX),
)

THRESHOLD_FIELD_SPECS = (
    ("set_point_threshold", CONF_THRESHOLD_SOURCE, CONF_THRESHOLD_VALUE),
    (
        "inactive_set_point_threshold",
        CONF_INACTIVE_THRESHOLD_SOURCE,
        CONF_INACTIVE_THRESHOLD_VALUE,
    ),
)

INHERIT_TRI_STATE_FIELDS = ("sensor_fallback", "vent_fallback")
CONF_OPEN_RESPONSE = "open_window_door_response"

# Friendly labels and in-field placeholders for config-flow fields.
# Schema descriptions include `label` so the UI never falls back to raw field keys.
FORM_FIELD_PLACEHOLDERS: dict[str, str] = {
    CONF_MANUAL_ACK: "I confirm the Flair structure is in Manual mode",
    CONF_SKIP_ROOM: "Skip room setup for now (optional)",
    CONF_MENU_ACTION: "Action",
    CONF_CONFIRM_DELETE: "I confirm this deletion",
    CONF_CONFIRM_DELETE_ZONE: (
        "I confirm deleting this zone and all of its rooms"
    ),
    CONF_TEMPERATURE_UNIT: "Temperature unit",
    CONF_DEFAULT_SET_POINT: "Default set point",
    CONF_DEFAULT_MIN: "Default minimum",
    CONF_DEFAULT_MAX: "Default maximum",
    "set_point_threshold": "Active set point threshold (optional)",
    "inactive_set_point_threshold": "Inactive set point threshold (optional)",
    CONF_THRESHOLD_SOURCE: "Active set point threshold source",
    CONF_THRESHOLD_VALUE: "Active set point threshold value",
    CONF_INACTIVE_THRESHOLD_SOURCE: "Inactive set point threshold source",
    CONF_INACTIVE_THRESHOLD_VALUE: "Inactive set point threshold value",
    "duct_pressure_threshold_kpa": "Duct pressure threshold (kPa) (optional)",
    "connection_alert_grace_minutes": "Connection alert grace (minutes) (optional)",
    "hvac_clash_debounce_minutes": "HVAC clash debounce (minutes) (optional)",
    "control_interval_seconds": "Control interval (seconds) (optional)",
    CONF_ZONE_NAME: "Zone name",
    CONF_CLIMATE_ENTITY: "Climate entity",
    CONF_ZONE_ID: "Zone",
    CONF_AREA_ID: "Home Assistant area",
    CONF_ROOM_NAME: "Room name (optional)",
    CONF_TEMPERATURE_ENTITY: "Temperature sensor (optional)",
    CONF_SET_POINT_CLIMATE: "Climate / thermostat for set-point (optional)",
    CONF_VENT_ENTITY_ID: "Vent entity (optional)",
    CONF_VENT_ZONING_TYPE: "Vent zoning type (optional)",
    CONF_VENT_COUNT: "Number of vents",
    CONF_ADD_ANOTHER_ROOM: "Add another room",
    CONF_ADD_ANOTHER_ZONE: "Add another zone",
    CONF_SET_POINT_SOURCE: "Set point source",
    CONF_SET_POINT: "Set point value (optional)",
    CONF_MIN_SOURCE: "Minimum source",
    CONF_MIN: "Minimum value (optional)",
    CONF_MAX_SOURCE: "Maximum source",
    CONF_MAX: "Maximum value (optional)",
    CONF_THRESHOLD_SOURCE: "Set point threshold source",
    CONF_THRESHOLD_VALUE: "Set point threshold value (optional)",
    CONF_HVAC_MODE: "HVAC mode (optional)",
    CONF_SUSPEND_ZONE_MODE: "Suspend zone thermostat mode (optional)",
    CONF_STATIC_PRESSURE: "Static pressure sensor (optional)",
    CONF_CONNECTION_SCRIPT: "Connection lost script (optional)",
    CONF_MOTION_ENABLED: "Motion-based active mode (optional)",
    CONF_MOTION_ENTITY: "Motion sensors (optional)",
    CONF_MOTION_TIMEOUT: "Motion timeout (minutes) (optional)",
    CONF_WINDOW_DOOR_ENTITIES: "Entry sensors — doors/windows (optional)",
    "sensor_fallback": "Sensor fallback (optional)",
    "vent_fallback": "Vent fallback (optional)",
    "open_window_door_response": "Open window/door response (optional)",
    "eco_mode": "Eco mode (optional)",
    CONF_ROOM_ID: "Room",
    CONF_HVAC_CLASH_SCRIPT: "HVAC clash script (optional)",
    "obstructed_back_pressure_weight": "Obstructed back pressure weight",
    "max_restriction_ratio": "Max vent restriction ratio (default ~0.33)",
    "max_restriction_ratio_risk_acked": "Acknowledge restriction ratio risk",
    "eco_mode_enabled": "Eco mode enabled (global master)",
    CONF_OUTDOOR_TEMPERATURE_ENTITY: "Outdoor temperature sensor (optional)",
    CONF_ECO_MODE_DEFAULT: "Default Eco mode for zones and rooms",
    "eco_cooling_delta": "Eco cooling delta",
    "runtime_retention_days": "Runtime retention (days)",
    "motion_timeout_minutes_default": "Motion timeout default (minutes)",
    VENT_FIELD_NAME: "Name",
    VENT_FIELD_ENTITY: "Vent entity (required for Smart)",
    VENT_FIELD_TYPE: "Zoning type (optional)",
}


def _blank(value: Any) -> bool:
    """True when a form value should be treated as unset."""
    return value is None or value == ""


def _read_area_id(user_input: dict[str, Any] | None) -> str | None:
    """Read area from the config-flow form field."""
    if not user_input:
        return None
    value = user_input.get(CONF_AREA_ID)
    if _blank(value):
        return None
    return str(value)


def _vent_zoning_type_selector() -> SelectSelector:
    """Vent zoning type dropdown with capitalized display labels."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(
                    value=vent_type.value,
                    label=vent_type.value.capitalize(),
                )
                for vent_type in VentZoningType
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _field_placeholder(key: str, override: str | None = None) -> str | None:
    """Resolve the in-field placeholder for a schema key."""
    return override if override is not None else FORM_FIELD_PLACEHOLDERS.get(key)


def _field_label(key: str, override: str | None = None) -> str | None:
    """Resolve the user-visible label for a schema key."""
    return override if override is not None else FORM_FIELD_PLACEHOLDERS.get(key)


def _field_description(
    *,
    suggested: Any = vol.UNDEFINED,
    placeholder: str | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    """Build HA form description metadata for config-flow fields."""
    description: dict[str, Any] = {}
    if suggested is not vol.UNDEFINED and not _blank(suggested):
        description["suggested_value"] = suggested
    if label:
        description["label"] = label
    if placeholder:
        description["placeholder"] = placeholder
    return description


def _required_key(
    key: str,
    suggested: Any = vol.UNDEFINED,
    *,
    placeholder: str | None = None,
    label: str | None = None,
) -> vol.Required:
    """Required schema key with optional suggested_value, label, and placeholder."""
    description = _field_description(
        suggested=suggested,
        placeholder=_field_placeholder(key, placeholder),
        label=_field_label(key, label),
    )
    if description:
        return vol.Required(key, description=description)
    return vol.Required(key)


def _optional_key(
    key: str,
    suggested: Any = vol.UNDEFINED,
    *,
    placeholder: str | None = None,
    label: str | None = None,
    default: Any = vol.UNDEFINED,
) -> vol.Optional:
    """Optional schema key with suggested_value, label, and in-field placeholder."""
    description = _field_description(
        suggested=suggested,
        placeholder=_field_placeholder(key, placeholder),
        label=_field_label(key, label),
    )
    if default is not vol.UNDEFINED:
        if description:
            return vol.Optional(key, default=default, description=description)
        return vol.Optional(key, default=default)
    if description:
        return vol.Optional(key, description=description)
    return vol.Optional(key)


def _vent_count_selector(*, min_vents: int = 0) -> SelectSelector:
    """Vent count dropdown (0–8; 0 = sensor-only when a temperature entity is set)."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=str(count), label=str(count))
                for count in range(min_vents, MAX_VENTS_PER_ROOM + 1)
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _flair_loaded(hass) -> bool:
    return any(
        entry.domain == FLAIR_DOMAIN and entry.state == ConfigEntryState.LOADED
        for entry in hass.config_entries.async_entries()
    )


class FlairVentZoningConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config, reconfigure, and sub-flows for zones and rooms."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize flow state."""
        self._flow_data: dict[str, Any] = {}
        self._entry: ConfigEntry | None = None

    def _schema_with_suggestions(
        self,
        data_schema: vol.Schema,
        user_input: dict[str, Any] | None,
    ) -> vol.Schema:
        """Keep submitted values on screen when validation fails."""
        if user_input:
            return self.add_suggested_values_to_schema(data_schema, user_input)
        return data_schema

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FlairVentZoningOptionsFlow:
        """Return the options flow handler."""
        return FlairVentZoningOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start initial setup with Flair prerequisite check."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        errors: dict[str, str] = {}
        if user_input is not None:
            if not _flair_loaded(self.hass):
                errors["base"] = "flair_not_loaded"
            elif not user_input.get(CONF_MANUAL_ACK):
                errors["base"] = "manual_mode_required"
            else:
                self._flow_data[CONF_MANUAL_ACK] = True
                return await self.async_step_zone()

        return self.async_show_form(
            step_id="user",
            data_schema=self._schema_with_suggestions(self._user_schema(), user_input),
            errors=errors,
        )

    async def async_step_global(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect global defaults."""
        try:
            errors: dict[str, str] = {}
            if user_input is not None:
                global_options = self._global_options_from_input(user_input)
                errors.update(validate_global_comfort_band(global_options))
                if not errors:
                    self._flow_data["global_options"] = global_options.to_dict()
                    return await self.async_step_zone()

            return self.async_show_form(
                step_id="global",
                data_schema=self._schema_with_suggestions(
                    self._global_schema(), user_input
                ),
                errors=errors,
            )
        except Exception:
            _LOGGER.exception("Global config flow step failed")
            return self.async_show_form(
                step_id="global",
                data_schema=self._global_schema(),
                errors={"base": "unknown"},
            )

    async def async_step_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the first thermostat zone."""
        try:
            if self._flow_data.get(CONF_SETUP_PHASE) == SETUP_PHASE_ROOM:
                return await self.async_step_room()

            errors: dict[str, str] = {}
            if user_input is not None:
                if not user_input.get(CONF_ZONE_NAME):
                    errors[CONF_ZONE_NAME] = "required"
                elif not user_input.get(CONF_CLIMATE_ENTITY):
                    errors[CONF_CLIMATE_ENTITY] = "required"
                elif _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"
                else:
                    existing_zones = {
                        z["zone_id"]: ThermostatZone.from_dict(z)
                        for z in self._flow_data.get("zones", [])
                    }
                    errors.update(
                        uniqueness_errors_for_zone(
                            area_id=_read_area_id(user_input),
                            climate_entity_id=user_input.get(CONF_CLIMATE_ENTITY),
                            zones=existing_zones,
                        )
                    )
                if not errors:
                    zone_id = FlairZoningStorage.new_zone_id()
                    zone = ThermostatZone(
                        zone_id=zone_id,
                        name=user_input[CONF_ZONE_NAME],
                        climate_entity_id=user_input[CONF_CLIMATE_ENTITY],
                        area_id=_read_area_id(user_input),
                    )
                    self._flow_data.setdefault("zones", []).append(zone.to_dict())
                    self._flow_data["zone_id"] = zone_id
                    self._flow_data[CONF_SETUP_PHASE] = SETUP_PHASE_ROOM
                    return await self.async_step_room()

            self._flow_data[CONF_SETUP_PHASE] = SETUP_PHASE_ZONE
            return self.async_show_form(
                step_id="zone",
                data_schema=self._schema_with_suggestions(
                    self._zone_schema(), user_input
                ),
                errors=errors,
            )
        except Exception:
            _LOGGER.exception("Zone config flow step failed")
            return self.async_show_form(
                step_id="zone",
                data_schema=self._zone_schema(),
                errors={"base": "unknown"},
            )

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect room basics during initial setup."""
        try:
            errors: dict[str, str] = {}
            rooms = self._flow_data.get("rooms", [])
            first_room = not rooms

            if user_input is not None:
                if first_room and user_input.get(CONF_SKIP_ROOM):
                    return await self.async_step_zone_more()

                if _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"

                vent_count = int(user_input.get(CONF_VENT_COUNT, 0) or 0)
                temperature_entity = user_input.get(CONF_TEMPERATURE_ENTITY)
                if vent_count < 0:
                    errors[CONF_VENT_COUNT] = "required"
                elif vent_count < 1 and _blank(temperature_entity):
                    errors[CONF_VENT_COUNT] = "required"

                if errors:
                    return self.async_show_form(
                        step_id="room",
                        data_schema=self._schema_with_suggestions(
                            self._init_room_basics_schema(first_room=first_room),
                            user_input,
                        ),
                        errors=errors,
                    )

                pending_room = self._pending_room_from_basics(
                    user_input,
                    zone_id=self._flow_data.get("zone_id"),
                )
                return await self._async_continue_after_room_basics(
                    pending_room,
                    context="init",
                    basics_step_id="room",
                    basics_schema=self._init_room_basics_schema(
                        first_room=first_room
                    ),
                )

            return self.async_show_form(
                step_id="room",
                data_schema=self._schema_with_suggestions(
                    self._init_room_basics_schema(first_room=first_room),
                    user_input,
                ),
                errors=errors,
            )
        except Exception:
            _LOGGER.exception("Room config flow step failed")
            rooms = self._flow_data.get("rooms", [])
            return self.async_show_form(
                step_id="room",
                data_schema=self._init_room_basics_schema(
                    first_room=not rooms
                ),
                errors={"base": "unknown"},
            )

    async def async_step_room_vents(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect per-vent wiring after room basics (init / add / edit)."""
        try:
            pending = self._flow_data.get(CONF_PENDING_ROOM)
            if not pending:
                context = self._flow_data.get(CONF_PENDING_ROOM_CONTEXT)
                if context == "add":
                    return await self.async_step_add_room()
                if context == "edit":
                    return await self.async_step_edit_room()
                return await self.async_step_room()

            context = self._flow_data.get(CONF_PENDING_ROOM_CONTEXT, "init")
            vent_count = int(pending.get(CONF_VENT_COUNT, 1) or 1)
            room = pending.get("_existing_room")

            if user_input is not None:
                merged = self._sanitize_vent_input({**pending, **user_input})
                errors = self._validate_vent_wiring_input(
                    merged,
                    min_vents=0 if context != "init" else 1,
                )
                step_id = self._room_vents_step_id(context)
                if errors:
                    return self.async_show_form(
                        step_id=step_id,
                        data_schema=self._schema_with_suggestions(
                            self._room_vents_schema(
                                vent_count,
                                room=room,
                                include_type=True,
                            ),
                            merged,
                        ),
                        errors=errors,
                        description_placeholders=(
                            self._vent_step_description_placeholders()
                        ),
                    )

                if context == "init":
                    return await self._async_finish_init_room_vents(merged)

                if context == "add":
                    return await self._async_finish_add_room_vents(merged)

                return await self._async_finish_edit_room_vents(merged)

            return self.async_show_form(
                step_id=self._room_vents_step_id(context),
                data_schema=self._room_vents_schema(
                    vent_count,
                    room=room,
                    include_type=True,
                ),
                description_placeholders=self._vent_step_description_placeholders(),
            )
        except Exception:
            _LOGGER.exception("Room vents config flow step failed")
            context = self._flow_data.get(CONF_PENDING_ROOM_CONTEXT, "init")
            pending = self._flow_data.get(CONF_PENDING_ROOM, {})
            vent_count = int(pending.get(CONF_VENT_COUNT, 1) or 1)
            room = pending.get("_existing_room")
            return self.async_show_form(
                step_id=self._room_vents_step_id(context),
                data_schema=self._room_vents_schema(
                    vent_count,
                    room=room,
                    include_type=True,
                ),
                errors={"base": "unknown"},
                description_placeholders=self._vent_step_description_placeholders(),
            )

    async def async_step_add_room_vents(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure add-room vents step (HA requires step_id handler)."""
        return await self.async_step_room_vents(user_input)

    async def async_step_edit_room_vents(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure edit-room vents step (HA requires step_id handler)."""
        return await self.async_step_room_vents(user_input)

    async def _async_finish_init_room_vents(
        self, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Save an init room after vent wiring."""
        pending = self._flow_data.pop(CONF_PENDING_ROOM, {})
        self._flow_data.pop(CONF_PENDING_ROOM_CONTEXT, None)
        global_options = GlobalOptions()
        room = self._build_room_from_wiring_input(
            user_input,
            zone_id=pending.get("zone_id") or self._flow_data.get("zone_id"),
        )
        room_errors = validate_room_config(room, global_options)
        room_errors.update(
            self._room_uniqueness_errors(room, context="init")
        )
        if room_errors:
            vent_count = int(user_input.get(CONF_VENT_COUNT, 1) or 1)
            self._flow_data[CONF_PENDING_ROOM] = self._pending_room_from_basics(
                user_input,
                zone_id=pending.get("zone_id") or self._flow_data.get("zone_id"),
            )
            self._flow_data[CONF_PENDING_ROOM_CONTEXT] = "init"
            return self.async_show_form(
                step_id="room_vents",
                data_schema=self._schema_with_suggestions(
                    self._room_vents_schema(
                        vent_count,
                        include_type=True,
                    ),
                    user_input,
                ),
                errors=room_errors,
                description_placeholders=self._vent_step_description_placeholders(),
            )

        self._flow_data.setdefault("rooms", []).append(room.to_dict())
        return await self.async_step_room_more()

    async def _async_finish_add_room_vents(
        self, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Save a reconfigure add-room after vent wiring."""
        pending = self._flow_data.pop(CONF_PENDING_ROOM, {})
        self._flow_data.pop(CONF_PENDING_ROOM_CONTEXT, None)
        entry = self._require_entry()
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        global_options = coordinator.config.global_options

        room = self._build_room_from_wiring_input(
            user_input,
            zone_id=pending.get("zone_id"),
            bridge=coordinator.bridge,
        )
        zone = coordinator.config.zones.get(room.zone_id)
        room_errors = validate_room_config(room, global_options, zone=zone)
        room_errors.update(
            self._room_uniqueness_errors(room, context="add")
        )
        if room_errors:
            self._flow_data[CONF_PENDING_ROOM] = pending
            self._flow_data[CONF_PENDING_ROOM_CONTEXT] = "add"
            vent_count = int(pending.get(CONF_VENT_COUNT, 1) or 1)
            return self.async_show_form(
                step_id="add_room_vents",
                data_schema=self._schema_with_suggestions(
                    self._room_vents_schema(
                        vent_count,
                        include_type=True,
                    ),
                    user_input,
                ),
                errors=room_errors,
                description_placeholders=self._vent_step_description_placeholders(),
            )

        coordinator.config.rooms[room.room_id] = room
        await coordinator.async_save_config()
        async_cleanup_orphan_zone_room_registry(
            self.hass, entry, coordinator.config
        )
        await coordinator.async_reload_entities()
        return self.async_abort(reason="reconfigure_successful")

    async def _async_finish_edit_room_vents(
        self, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Save a reconfigure edit-room after vent wiring."""
        pending = self._flow_data.pop(CONF_PENDING_ROOM, {})
        self._flow_data.pop(CONF_PENDING_ROOM_CONTEXT, None)
        entry = self._require_entry()
        coordinator = self.hass.data[DOMAIN][entry.entry_id]
        global_options = coordinator.config.global_options
        existing_room = pending.get("_existing_room")
        assert existing_room is not None

        updated = self._build_room_from_wiring_input(
            user_input,
            zone_id=pending.get("zone_id"),
            room_id=existing_room.room_id,
            area_id=existing_room.area_id,
            bridge=coordinator.bridge,
            existing_room=existing_room,
        )
        zone = coordinator.config.zones.get(updated.zone_id)
        room_errors = validate_room_config(updated, global_options, zone=zone)
        room_errors.update(
            self._room_uniqueness_errors(
                updated,
                context="edit",
                exclude_room_id=existing_room.room_id,
            )
        )
        if room_errors:
            self._flow_data[CONF_PENDING_ROOM] = pending
            self._flow_data[CONF_PENDING_ROOM_CONTEXT] = "edit"
            vent_count = int(pending.get(CONF_VENT_COUNT, 1) or 1)
            return self.async_show_form(
                step_id="edit_room_vents",
                data_schema=self._schema_with_suggestions(
                    self._room_vents_schema(
                        vent_count,
                        room=existing_room,
                        include_type=True,
                    ),
                    user_input,
                ),
                errors=room_errors,
                description_placeholders=self._vent_step_description_placeholders(),
            )

        coordinator.config.rooms[updated.room_id] = updated
        await coordinator.async_save_config()
        async_cleanup_orphan_zone_room_registry(
            self.hass, entry, coordinator.config
        )
        await coordinator.async_reload_entities()
        return self.async_abort(reason="reconfigure_successful")

    async def async_step_room_more(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask whether to add another room during initial setup."""
        if user_input is not None:
            if user_input.get(CONF_ADD_ANOTHER_ROOM):
                return await self.async_step_room()
            return await self.async_step_zone_more()

        return self.async_show_form(
            step_id="room_more",
            data_schema=self._room_more_schema(),
        )

    async def async_step_zone_more(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask whether to add another zone during initial setup."""
        if user_input is not None:
            if user_input.get(CONF_ADD_ANOTHER_ZONE):
                self._flow_data[CONF_SETUP_PHASE] = SETUP_PHASE_ZONE
                return await self.async_step_zone()
            return await self._async_create_initial_entry()

        return self.async_show_form(
            step_id="zone_more",
            data_schema=self._zone_more_schema(),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure menu for zone and room sub-flows."""
        self._entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        assert self._entry is not None

        if user_input is not None:
            action = user_input[CONF_MENU_ACTION]
            if action == "add_zone":
                return await self.async_step_add_zone()
            if action == "add_room":
                return await self.async_step_add_room()
            if action == "edit_zone":
                return await self.async_step_edit_zone()
            if action == "edit_room":
                return await self.async_step_edit_room()
            if action == "delete_zone":
                return await self.async_step_delete_zone()
            if action == "delete_room":
                return await self.async_step_delete_room()
            if action == "reapply_globals":
                return await self.async_step_reapply_globals()
            if action == "reapply_zone":
                return await self.async_step_reapply_zone()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._reconfigure_menu_schema(),
        )

    async def async_step_reapply_globals(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm and reset all zone/room overrides to inherit."""
        assert self._entry is not None
        if user_input is not None:
            if user_input.get(CONF_CONFIRM_DELETE_ZONE) or user_input.get(
                "I confirm re-apply globals"
            ):
                coordinator = self.hass.data[DOMAIN][self._entry.entry_id]
                await coordinator.async_reapply_globals()
                return self.async_abort(reason="reconfigure_successful")
            return self.async_show_form(
                step_id="reapply_globals",
                data_schema=vol.Schema(
                    {
                        vol.Required("I confirm re-apply globals", default=False): bool
                    }
                ),
                errors={"base": "confirm_required"},
            )
        return self.async_show_form(
            step_id="reapply_globals",
            data_schema=vol.Schema(
                {vol.Required("I confirm re-apply globals", default=False): bool}
            ),
            description_placeholders={
                "detail": "Resets all zone and room overrides to inherit global."
            },
        )

    async def async_step_reapply_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reset rooms in one zone to inherit zone/global settings."""
        assert self._entry is not None
        coordinator = self.hass.data[DOMAIN][self._entry.entry_id]
        zone_options = [
            SelectOptionDict(value=z.zone_id, label=z.name)
            for z in coordinator.config.zones.values()
        ]
        schema = vol.Schema(
            {
                _required_key(CONF_ZONE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=zone_options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required("I confirm re-apply zone", default=False): bool,
            }
        )
        if user_input is not None:
            zone_id = user_input.get(CONF_ZONE_ID)
            confirmed = bool(
                user_input.get(CONF_CONFIRM_DELETE_ZONE)
                or user_input.get("I confirm re-apply zone")
            )
            if zone_id and confirmed:
                await coordinator.async_reapply_zone(str(zone_id))
                return self.async_abort(reason="reconfigure_successful")
            return self.async_show_form(
                step_id="reapply_zone",
                data_schema=schema,
                errors={"base": "confirm_required"},
            )
        return self.async_show_form(
            step_id="reapply_zone",
            data_schema=schema,
        )

    async def async_step_add_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a thermostat zone after initial setup."""
        try:
            errors: dict[str, str] = {}
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if user_input is not None:
                if not user_input.get(CONF_ZONE_NAME):
                    errors[CONF_ZONE_NAME] = "required"
                elif not user_input.get(CONF_CLIMATE_ENTITY):
                    errors[CONF_CLIMATE_ENTITY] = "required"
                elif _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"
                else:
                    errors.update(
                        uniqueness_errors_for_zone(
                            area_id=_read_area_id(user_input),
                            climate_entity_id=user_input.get(CONF_CLIMATE_ENTITY),
                            zones=coordinator.config.zones,
                        )
                    )
                if not errors:
                    zone = ThermostatZone(
                        zone_id=FlairZoningStorage.new_zone_id(),
                        name=user_input[CONF_ZONE_NAME],
                        climate_entity_id=user_input[CONF_CLIMATE_ENTITY],
                        area_id=_read_area_id(user_input),
                        zone_static_pressure_entity_id=(
                            None
                            if _blank(user_input.get(CONF_STATIC_PRESSURE))
                            else user_input.get(CONF_STATIC_PRESSURE)
                        ),
                    )
                    coordinator.config.zones[zone.zone_id] = zone
                    await coordinator.async_save_config()
                    await coordinator.async_reload_entities()
                    return self.async_abort(reason="reconfigure_successful")

            return self._async_show_zone_form(
                step_id="add_zone",
                data_schema=self._schema_with_suggestions(
                    self._zone_wiring_schema(), user_input
                ),
                errors=errors,
            )
        except Exception:
            _LOGGER.exception("Add zone config flow step failed")
            return self._async_show_zone_form(
                step_id="add_zone",
                data_schema=self._zone_wiring_schema(),
                errors={"base": "unknown"},
            )

    async def async_step_edit_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit an existing thermostat zone."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if user_input is None:
                if not self._flow_data.get(CONF_ZONE_ID):
                    return self.async_show_form(
                        step_id="edit_zone",
                        data_schema=self._zone_picker_schema(coordinator),
                    )
                zone = coordinator.config.zones[self._flow_data[CONF_ZONE_ID]]
                return self._async_show_zone_form(
                    step_id="edit_zone",
                    data_schema=self._zone_wiring_schema(zone),
                )

            if CONF_ZONE_ID in user_input and CONF_ZONE_NAME not in user_input:
                self._flow_data[CONF_ZONE_ID] = user_input[CONF_ZONE_ID]
                zone = coordinator.config.zones[user_input[CONF_ZONE_ID]]
                return self._async_show_zone_form(
                    step_id="edit_zone",
                    data_schema=self._zone_wiring_schema(zone),
                )

            if CONF_ZONE_NAME in user_input:
                zone = coordinator.config.zones[self._flow_data[CONF_ZONE_ID]]
                errors: dict[str, str] = {}
                if _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"
                else:
                    errors.update(
                        uniqueness_errors_for_zone(
                            area_id=_read_area_id(user_input),
                            climate_entity_id=user_input.get(CONF_CLIMATE_ENTITY),
                            zones=coordinator.config.zones,
                            exclude_zone_id=zone.zone_id,
                        )
                    )
                if errors:
                    return self._async_show_zone_form(
                        step_id="edit_zone",
                        data_schema=self._schema_with_suggestions(
                            self._zone_wiring_schema(zone), user_input
                        ),
                        errors=errors,
                    )
                zone.name = user_input[CONF_ZONE_NAME]
                zone.area_id = _read_area_id(user_input) or ""
                zone.climate_entity_id = user_input[CONF_CLIMATE_ENTITY]
                static_pressure = user_input.get(CONF_STATIC_PRESSURE)
                zone.zone_static_pressure_entity_id = (
                    None if _blank(static_pressure) else static_pressure
                )
                await coordinator.async_save_config()
                await coordinator.async_reload_entities()
                return self.async_abort(reason="reconfigure_successful")

            return self.async_abort(reason="reconfigure_successful")
        except Exception:
            _LOGGER.exception("Edit zone config flow step failed")
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            zone_id = self._flow_data.get(CONF_ZONE_ID)
            schema = (
                self._zone_wiring_schema(coordinator.config.zones[zone_id])
                if zone_id and zone_id in coordinator.config.zones
                else self._zone_picker_schema(coordinator)
            )
            return self._async_show_zone_form(
                step_id="edit_zone",
                data_schema=schema,
                errors={"base": "unknown"},
            )

    async def async_step_add_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a zoning room (basics, then vents)."""
        try:
            errors: dict[str, str] = {}
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if user_input is not None:
                if _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"
                if not user_input.get("zone_id"):
                    errors["zone_id"] = "required"

                vent_count = int(user_input.get(CONF_VENT_COUNT, 0) or 0)
                if vent_count < 0:
                    errors[CONF_VENT_COUNT] = "required"
                elif vent_count < 1 and _blank(
                    user_input.get(CONF_TEMPERATURE_ENTITY)
                ):
                    errors[CONF_VENT_COUNT] = "required"

                if errors:
                    return self._async_show_room_wiring_form(
                        step_id="add_room",
                        data_schema=self._schema_with_suggestions(
                            self._reconfigure_room_basics_schema(coordinator),
                            user_input,
                        ),
                        errors=errors,
                    )

                pending_room = self._pending_room_from_basics(user_input)
                return await self._async_continue_after_room_basics(
                    pending_room,
                    context="add",
                    basics_step_id="add_room",
                    basics_schema=self._reconfigure_room_basics_schema(
                        coordinator
                    ),
                )

            return self._async_show_room_wiring_form(
                step_id="add_room",
                data_schema=self._schema_with_suggestions(
                    self._reconfigure_room_basics_schema(coordinator),
                    user_input,
                ),
                errors=errors,
            )
        except Exception:
            _LOGGER.exception("Add room config flow step failed")
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            return self._async_show_room_wiring_form(
                step_id="add_room",
                data_schema=self._reconfigure_room_basics_schema(coordinator),
                errors={"base": "unknown"},
            )

    async def async_step_edit_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit an existing zoning room (basics, then vents)."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if user_input is None:
                if not self._flow_data.get(CONF_ROOM_ID):
                    return self.async_show_form(
                        step_id="edit_room",
                        data_schema=self._room_picker_schema(coordinator),
                    )
                room = coordinator.config.rooms[self._flow_data[CONF_ROOM_ID]]
                return self._async_show_room_wiring_form(
                    step_id="edit_room",
                    data_schema=self._reconfigure_room_basics_schema(
                        coordinator, room
                    ),
                )

            if CONF_ROOM_ID in user_input and CONF_AREA_ID not in user_input:
                self._flow_data[CONF_ROOM_ID] = user_input[CONF_ROOM_ID]
                room = coordinator.config.rooms[user_input[CONF_ROOM_ID]]
                return self._async_show_room_wiring_form(
                    step_id="edit_room",
                    data_schema=self._reconfigure_room_basics_schema(
                        coordinator, room
                    ),
                )

            if CONF_AREA_ID in user_input:
                errors: dict[str, str] = {}
                if _blank(_read_area_id(user_input)):
                    errors[CONF_AREA_ID] = "required"
                if not user_input.get("zone_id"):
                    errors["zone_id"] = "required"

                vent_count = int(user_input.get(CONF_VENT_COUNT, 0) or 0)
                if vent_count < 0:
                    errors[CONF_VENT_COUNT] = "required"
                elif vent_count < 1 and _blank(
                    user_input.get(CONF_TEMPERATURE_ENTITY)
                ):
                    errors[CONF_VENT_COUNT] = "required"

                room = coordinator.config.rooms[self._flow_data[CONF_ROOM_ID]]
                if errors:
                    return self._async_show_room_wiring_form(
                        step_id="edit_room",
                        data_schema=self._schema_with_suggestions(
                            self._reconfigure_room_basics_schema(
                                coordinator, room
                            ),
                            user_input,
                        ),
                        errors=errors,
                    )

                pending_room = self._pending_room_from_basics(
                    user_input,
                    existing_room=room,
                )
                return await self._async_continue_after_room_basics(
                    pending_room,
                    context="edit",
                    basics_step_id="edit_room",
                    basics_schema=self._reconfigure_room_basics_schema(
                        coordinator, room
                    ),
                )

            return self.async_abort(reason="reconfigure_successful")
        except Exception:
            _LOGGER.exception("Edit room config flow step failed")
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            room_id = self._flow_data.get(CONF_ROOM_ID)
            if room_id and room_id in coordinator.config.rooms:
                return self._async_show_room_wiring_form(
                    step_id="edit_room",
                    data_schema=self._reconfigure_room_basics_schema(
                        coordinator,
                        coordinator.config.rooms[room_id],
                    ),
                    errors={"base": "unknown"},
                )
            return self.async_show_form(
                step_id="edit_room",
                data_schema=self._room_picker_schema(coordinator),
                errors={"base": "unknown"},
            )

    async def async_step_delete_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a thermostat zone to delete."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if not coordinator.config.zones:
                return self.async_abort(reason="no_zones")

            if user_input is not None:
                self._flow_data[CONF_ZONE_ID] = user_input[CONF_ZONE_ID]
                return await self.async_step_delete_zone_confirm()

            return self.async_show_form(
                step_id="delete_zone",
                data_schema=self._zone_picker_schema(coordinator),
            )
        except Exception:
            _LOGGER.exception("Delete zone picker step failed")
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            if not coordinator.config.zones:
                return self.async_abort(reason="no_zones")
            return self.async_show_form(
                step_id="delete_zone",
                data_schema=self._zone_picker_schema(coordinator),
                errors={"base": "unknown"},
            )

    async def async_step_delete_zone_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm cascade deletion of a zone and its rooms."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            zone_id = self._flow_data.get(CONF_ZONE_ID)
            if not zone_id or zone_id not in coordinator.config.zones:
                return await self.async_step_delete_zone()

            zone = coordinator.config.zones[zone_id]
            room_count = sum(
                1
                for room in coordinator.config.rooms.values()
                if room.zone_id == zone_id
            )
            placeholders = {
                "zone_name": zone.name,
                "room_count": str(room_count),
            }

            if user_input is not None:
                errors: dict[str, str] = {}
                if not user_input.get(CONF_CONFIRM_DELETE_ZONE):
                    errors[CONF_CONFIRM_DELETE_ZONE] = "confirm_required"
                    return self.async_show_form(
                        step_id="delete_zone_confirm",
                        data_schema=self._confirm_delete_zone_schema(),
                        errors=errors,
                        description_placeholders=placeholders,
                    )

                await coordinator.storage.async_delete_zone(
                    coordinator.config, zone_id
                )
                async_cleanup_orphan_zone_room_registry(
                    self.hass, entry, coordinator.config
                )
                await coordinator.async_reload_entities()
                return self.async_abort(reason="reconfigure_successful")

            return self.async_show_form(
                step_id="delete_zone_confirm",
                data_schema=self._confirm_delete_zone_schema(),
                description_placeholders=placeholders,
            )
        except Exception:
            _LOGGER.exception("Delete zone confirm step failed")
            return self.async_show_form(
                step_id="delete_zone_confirm",
                data_schema=self._confirm_delete_zone_schema(),
                errors={"base": "unknown"},
                description_placeholders={
                    "zone_name": self._flow_data.get(CONF_ZONE_ID, "zone"),
                    "room_count": "?",
                },
            )

    async def async_step_delete_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a zoning room to delete."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]

            if not coordinator.config.rooms:
                return self.async_abort(reason="no_rooms")

            if user_input is not None:
                self._flow_data[CONF_ROOM_ID] = user_input[CONF_ROOM_ID]
                return await self.async_step_delete_room_confirm()

            return self.async_show_form(
                step_id="delete_room",
                data_schema=self._room_picker_schema(coordinator),
            )
        except Exception:
            _LOGGER.exception("Delete room picker step failed")
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            if not coordinator.config.rooms:
                return self.async_abort(reason="no_rooms")
            return self.async_show_form(
                step_id="delete_room",
                data_schema=self._room_picker_schema(coordinator),
                errors={"base": "unknown"},
            )

    async def async_step_delete_room_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm deletion of a zoning room."""
        try:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            room_id = self._flow_data.get(CONF_ROOM_ID)
            if not room_id or room_id not in coordinator.config.rooms:
                return await self.async_step_delete_room()

            room = coordinator.config.rooms[room_id]
            placeholders = {"room_name": room.name}

            if user_input is not None:
                errors: dict[str, str] = {}
                if not user_input.get(CONF_CONFIRM_DELETE):
                    errors[CONF_CONFIRM_DELETE] = "confirm_required"
                    return self.async_show_form(
                        step_id="delete_room_confirm",
                        data_schema=self._confirm_delete_schema(),
                        errors=errors,
                        description_placeholders=placeholders,
                    )

                await coordinator.storage.async_delete_room(
                    coordinator.config, room_id
                )
                async_cleanup_orphan_zone_room_registry(
                    self.hass, entry, coordinator.config
                )
                await coordinator.async_reload_entities()
                return self.async_abort(reason="reconfigure_successful")

            return self.async_show_form(
                step_id="delete_room_confirm",
                data_schema=self._confirm_delete_schema(),
                description_placeholders=placeholders,
            )
        except Exception:
            _LOGGER.exception("Delete room confirm step failed")
            return self.async_show_form(
                step_id="delete_room_confirm",
                data_schema=self._confirm_delete_schema(),
                errors={"base": "unknown"},
                description_placeholders={
                    "room_name": self._flow_data.get(CONF_ROOM_ID, "room"),
                },
            )

    async def _async_create_initial_entry(self) -> ConfigFlowResult:
        """Create the config entry with setup payload for coordinator migration."""
        payload: dict[str, Any] = {
            "global_options": GlobalOptions().to_dict(),
            "zones": self._flow_data.get("zones", []),
            "rooms": self._flow_data.get("rooms", []),
        }

        return self.async_create_entry(
            title=INTEGRATION_NAME,
            data=payload,
        )

    def _build_room_from_input(
        self,
        user_input: dict[str, Any],
        *,
        global_options: GlobalOptions | None = None,
        zone_id: str | None = None,
        room_id: str | None = None,
        area_id: str | None = None,
        bridge=None,
        existing_room=None,
    ):
        """Build a ZoningRoom from config flow input."""
        from .storage import FlairZoningStorage

        resolved_global_options = global_options or GlobalOptions()
        area_registry = ar.async_get(self.hass)
        selected_area = _read_area_id(user_input) or area_id
        area = area_registry.async_get_area(selected_area) if selected_area else None
        name = user_input.get(CONF_ROOM_NAME) or (area.name if area else "Room")
        resolved_zone_id = zone_id or self._flow_data.get("zone_id")
        assert resolved_zone_id

        vent_rows = parse_vent_rows(user_input)
        bridge_fn = (
            bridge.suggest_duct_pressure_entity_id if bridge else (lambda _: None)
        )
        vents = FlairZoningStorage.build_vents(
            vent_rows, bridge_fn, room_name=name
        )
        if not vents and existing_room is not None:
            vents = list(existing_room.vents)

        temperature_entity = user_input.get(CONF_TEMPERATURE_ENTITY)
        if _blank(temperature_entity) and existing_room is not None:
            temperature_entity = existing_room.temperature_entity_id
        set_point_climate = user_input.get(CONF_SET_POINT_CLIMATE)
        if _blank(set_point_climate) and existing_room is not None:
            set_point_climate = existing_room.set_point_source_entity_id
        connection_script = user_input.get(CONF_CONNECTION_SCRIPT)
        room = new_room_with_inherit_defaults(
            room_id=room_id or FlairZoningStorage.new_room_id(),
            area_id=selected_area or "",
            zone_id=resolved_zone_id,
            name=name,
            vents=vents,
            temperature_entity_id=(
                None if _blank(temperature_entity) else temperature_entity
            ),
            set_point_source_entity_id=(
                None if _blank(set_point_climate) else set_point_climate
            ),
            connection_lost_script_entity_id=(
                None if _blank(connection_script) else connection_script
            ),
        )
        self._apply_comfort_overrides_from_input(
            room.inheritable_overrides, user_input, resolved_global_options
        )
        self._apply_threshold_override_from_input(
            room.inheritable_overrides, user_input, resolved_global_options
        )
        overrides = room.inheritable_overrides
        if user_input.get("sensor_fallback"):
            overrides.sensor_fallback = InheritTriState(user_input["sensor_fallback"])
        if user_input.get("vent_fallback"):
            overrides.vent_fallback = InheritTriState(user_input["vent_fallback"])
        if user_input.get("open_window_door_response"):
            value = user_input["open_window_door_response"]
            overrides.open_window_door_response = (
                InheritTriState.INHERIT if value == "inherit" else OpenResponse(value)
            )
        return room

    def _build_room_from_wiring_input(
        self,
        user_input: dict[str, Any],
        *,
        zone_id: str | None = None,
        room_id: str | None = None,
        area_id: str | None = None,
        bridge=None,
        existing_room=None,
    ):
        """Build or update a room from wiring fields only."""
        from .storage import FlairZoningStorage

        user_input = self._sanitize_vent_input(user_input)
        area_registry = ar.async_get(self.hass)
        selected_area = _read_area_id(user_input) or area_id
        area = area_registry.async_get_area(selected_area) if selected_area else None
        name = user_input.get(CONF_ROOM_NAME) or (area.name if area else "Room")
        resolved_zone_id = user_input.get("zone_id") or zone_id or self._flow_data.get(
            "zone_id"
        )
        assert resolved_zone_id

        vent_rows = parse_vent_rows(user_input)
        bridge_fn = (
            bridge.suggest_duct_pressure_entity_id if bridge else (lambda _: None)
        )
        vents = FlairZoningStorage.build_vents(
            vent_rows, bridge_fn, room_name=name
        )
        vents_from_count = CONF_VENT_COUNT in user_input
        if not vents and existing_room is not None and not vents_from_count:
            vents = list(existing_room.vents)

        temperature_entity = user_input.get(CONF_TEMPERATURE_ENTITY)
        if _blank(temperature_entity) and existing_room is not None:
            temperature_entity = existing_room.temperature_entity_id
        set_point_climate = user_input.get(CONF_SET_POINT_CLIMATE)
        if _blank(set_point_climate) and existing_room is not None:
            set_point_climate = existing_room.set_point_source_entity_id
        connection_script = user_input.get(CONF_CONNECTION_SCRIPT)
        if existing_room is None:
            room = new_room_with_inherit_defaults(
                room_id=room_id or FlairZoningStorage.new_room_id(),
                area_id=selected_area or "",
                zone_id=resolved_zone_id,
                name=name,
                vents=vents,
                temperature_entity_id=(
                    None if _blank(temperature_entity) else temperature_entity
                ),
                set_point_source_entity_id=(
                    None if _blank(set_point_climate) else set_point_climate
                ),
                connection_lost_script_entity_id=(
                    None if _blank(connection_script) else connection_script
                ),
            )
            self._apply_motion_settings_from_input(room, user_input)
            self._apply_entry_sensor_settings_from_input(room, user_input)
            return room

        room = existing_room
        room.zone_id = resolved_zone_id
        room.area_id = selected_area or room.area_id
        if user_input.get(CONF_ROOM_NAME):
            room.name = user_input[CONF_ROOM_NAME]
        if vents_from_count or vent_rows:
            room.vents = vents
        if CONF_TEMPERATURE_ENTITY in user_input:
            room.temperature_entity_id = (
                None if _blank(temperature_entity) else temperature_entity
            )
        if CONF_SET_POINT_CLIMATE in user_input:
            room.set_point_source_entity_id = (
                None if _blank(set_point_climate) else set_point_climate
            )
        if CONF_CONNECTION_SCRIPT in user_input:
            room.connection_lost_script_entity_id = (
                None if _blank(connection_script) else connection_script
            )
        self._apply_motion_settings_from_input(room, user_input)
        self._apply_entry_sensor_settings_from_input(room, user_input)
        return room

    def _pending_room_from_basics(
        self,
        user_input: dict[str, Any],
        *,
        zone_id: str | None = None,
        existing_room=None,
    ) -> dict[str, Any]:
        """Assemble shared pending-room payload for init / add / edit."""
        pending: dict[str, Any] = {
            "zone_id": user_input.get("zone_id") or zone_id,
            CONF_AREA_ID: _read_area_id(user_input),
            CONF_ROOM_NAME: user_input.get(CONF_ROOM_NAME),
            CONF_VENT_COUNT: int(user_input.get(CONF_VENT_COUNT, 0) or 0),
            CONF_TEMPERATURE_ENTITY: user_input.get(CONF_TEMPERATURE_ENTITY),
            CONF_SET_POINT_CLIMATE: user_input.get(CONF_SET_POINT_CLIMATE),
            CONF_CONNECTION_SCRIPT: user_input.get(CONF_CONNECTION_SCRIPT),
            CONF_MOTION_ENABLED: user_input.get(CONF_MOTION_ENABLED),
            CONF_MOTION_ENTITY: user_input.get(CONF_MOTION_ENTITY),
            CONF_MOTION_TIMEOUT: user_input.get(CONF_MOTION_TIMEOUT),
            CONF_WINDOW_DOOR_ENTITIES: user_input.get(CONF_WINDOW_DOOR_ENTITIES),
        }
        if existing_room is not None:
            pending["_existing_room"] = existing_room
        return pending

    def _room_uniqueness_errors(
        self,
        room,
        *,
        context: str,
        exclude_room_id: str | None = None,
    ) -> dict[str, str]:
        """Validate room area/temp/climate/vents are not duplicated."""
        if context == "init":
            rooms = {
                data["room_id"]: ZoningRoom.from_dict(data)
                for data in self._flow_data.get("rooms", [])
            }
        else:
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            rooms = coordinator.config.rooms
        return uniqueness_errors_for_room(
            room, rooms=rooms, exclude_room_id=exclude_room_id
        )

    async def _async_continue_after_room_basics(
        self,
        pending_room: dict[str, Any],
        *,
        context: str,
        basics_step_id: str,
        basics_schema: vol.Schema,
    ) -> ConfigFlowResult:
        """Shared branch: vents step when count >= 1, otherwise finish sensor-only room."""
        existing = pending_room.get("_existing_room")
        # Early uniqueness for area / temp / set-point before vent wiring.
        stub = ZoningRoom(
            room_id=existing.room_id if existing is not None else "pending",
            area_id=str(pending_room.get(CONF_AREA_ID) or ""),
            zone_id=str(pending_room.get("zone_id") or ""),
            name=str(pending_room.get(CONF_ROOM_NAME) or ""),
            temperature_entity_id=(
                None
                if _blank(pending_room.get(CONF_TEMPERATURE_ENTITY))
                else str(pending_room.get(CONF_TEMPERATURE_ENTITY))
            ),
            set_point_source_entity_id=(
                None
                if _blank(pending_room.get(CONF_SET_POINT_CLIMATE))
                else str(pending_room.get(CONF_SET_POINT_CLIMATE))
            ),
            vents=[],
        )
        early_errors = self._room_uniqueness_errors(
            stub,
            context=context,
            exclude_room_id=existing.room_id if existing is not None else None,
        )
        if early_errors:
            return self.async_show_form(
                step_id=basics_step_id,
                data_schema=self._schema_with_suggestions(
                    basics_schema, pending_room
                ),
                errors=early_errors,
            )

        vent_count = int(pending_room.get(CONF_VENT_COUNT, 0) or 0)
        if vent_count >= 1:
            self._flow_data[CONF_PENDING_ROOM] = pending_room
            self._flow_data[CONF_PENDING_ROOM_CONTEXT] = context
            return await self.async_step_room_vents()

        global_options = GlobalOptions()
        coordinator = None
        entry = None
        if context != "init":
            entry = self._require_entry()
            coordinator = self.hass.data[DOMAIN][entry.entry_id]
            global_options = coordinator.config.global_options

        room = self._build_room_from_wiring_input(
            pending_room,
            zone_id=pending_room.get("zone_id"),
            room_id=existing.room_id if existing is not None else None,
            bridge=coordinator.bridge if coordinator is not None else None,
            existing_room=existing,
        )
        zone = (
            coordinator.config.zones.get(room.zone_id)
            if coordinator is not None
            else None
        )
        room_errors = validate_room_config(room, global_options, zone=zone)
        room_errors.update(
            self._room_uniqueness_errors(
                room,
                context=context,
                exclude_room_id=existing.room_id if existing is not None else None,
            )
        )
        if room_errors:
            return self.async_show_form(
                step_id=basics_step_id,
                data_schema=self._schema_with_suggestions(
                    basics_schema, pending_room
                ),
                errors=room_errors,
            )

        if context == "init":
            self._flow_data.setdefault("rooms", []).append(room.to_dict())
            return await self.async_step_room_more()

        assert coordinator is not None and entry is not None
        coordinator.config.rooms[room.room_id] = room
        await coordinator.async_save_config()
        async_cleanup_orphan_zone_room_registry(
            self.hass, entry, coordinator.config
        )
        await coordinator.async_reload_entities()
        return self.async_abort(reason="reconfigure_successful")

    def _apply_motion_settings_from_input(
        self, room, user_input: dict[str, Any]
    ) -> None:
        """Apply motion_enabled, motion entity, and timeout override from form input."""
        if CONF_MOTION_ENTITY in user_input:
            room.motion_entity_ids = self._normalize_entity_id_list(
                user_input.get(CONF_MOTION_ENTITY)
            )
            if room.motion_entity_ids:
                room.motion_enabled = True
                room.inheritable_overrides.motion_entity_ids_source = "custom"
            elif CONF_MOTION_ENABLED not in user_input:
                room.motion_enabled = False
        if CONF_MOTION_ENABLED in user_input:
            room.motion_enabled = bool(user_input.get(CONF_MOTION_ENABLED))
            if room.motion_enabled and not room.motion_entity_ids:
                room.motion_enabled = False
        if CONF_MOTION_TIMEOUT in user_input:
            timeout_raw = user_input.get(CONF_MOTION_TIMEOUT)
            if _blank(timeout_raw) or str(timeout_raw) == "inherit":
                room.inheritable_overrides.motion_timeout_minutes = (
                    InheritTriState.INHERIT
                )
            else:
                room.inheritable_overrides.motion_timeout_minutes = int(timeout_raw)

    @staticmethod
    def _normalize_entity_id_list(raw: Any) -> list[str]:
        """Normalize a config-flow entity picker value to a list of entity ids."""
        if raw is None or raw == "":
            return []
        if isinstance(raw, str):
            return [] if _blank(raw) else [raw]
        if isinstance(raw, list):
            return [str(item) for item in raw if not _blank(item)]
        return []

    def _apply_entry_sensor_settings_from_input(
        self, room, user_input: dict[str, Any]
    ) -> None:
        """Apply optional door/window binary_sensor associations."""
        if CONF_WINDOW_DOOR_ENTITIES not in user_input:
            return
        selected = self._normalize_entity_id_list(
            user_input.get(CONF_WINDOW_DOOR_ENTITIES)
        )
        prior = {
            sensor.entity_id: sensor
            for sensor in room.window_door_sensors
            if sensor.entity_id
        }
        room.window_door_sensors = [
            WindowDoorSensor(
                entity_id=entity_id,
                open_response_override=prior.get(
                    entity_id, WindowDoorSensor(entity_id=entity_id)
                ).open_response_override,
            )
            for entity_id in selected
        ]
        if selected:
            room.inheritable_overrides.entry_entity_ids_source = "custom"

    def _update_room_wiring(
        self,
        room,
        user_input: dict[str, Any],
        *,
        bridge=None,
    ):
        """Update an existing room's wiring without touching entity controls."""
        return self._build_room_from_wiring_input(
            user_input,
            zone_id=room.zone_id,
            room_id=room.room_id,
            area_id=room.area_id,
            bridge=bridge,
            existing_room=room,
        )

    def _async_show_room_wiring_form(
        self,
        *,
        step_id: str,
        data_schema: vol.Schema,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Show add/edit room wiring forms without comfort helper placeholders."""
        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            errors=errors,
        )

    def _require_entry(self) -> ConfigEntry:
        if self._entry is None:
            self._entry = self.hass.config_entries.async_get_entry(
                self.context["entry_id"]
            )
        assert self._entry is not None
        return self._entry

    @staticmethod
    def _comfort_number_selector() -> NumberSelector:
        return NumberSelector(
            NumberSelectorConfig(
                min=40, max=90, step=0.5, mode=NumberSelectorMode.BOX
            )
        )

    @staticmethod
    def _entity_selector(
        *,
        exclude_entities: list[str] | None = None,
        keep_entity_id: str | None = None,
        **config: Any,
    ) -> EntitySelector:
        """Entity selector for config flow forms (must be a Selector for HA UI)."""
        excluded: list[str] = []
        for entity_id in exclude_entities or []:
            if not entity_id or entity_id == keep_entity_id:
                continue
            if entity_id not in excluded:
                excluded.append(entity_id)
        if excluded:
            config["exclude_entities"] = excluded
        return EntitySelector(EntitySelectorConfig(**config))

    def _zones_for_mapping(self) -> list[ThermostatZone]:
        """Zones already in this flow or saved config (for picker excludes)."""
        entry = self._entry
        hass = getattr(self, "hass", None)
        if entry is not None and hass is not None and DOMAIN in hass.data:
            coordinator = hass.data[DOMAIN].get(entry.entry_id)
            if coordinator is not None:
                return list(coordinator.config.zones.values())
        return [
            ThermostatZone.from_dict(data)
            for data in self._flow_data.get("zones", [])
        ]

    def _rooms_for_mapping(self) -> list[ZoningRoom]:
        """Rooms already in this flow or saved config (for picker excludes)."""
        entry = self._entry
        hass = getattr(self, "hass", None)
        if entry is not None and hass is not None and DOMAIN in hass.data:
            coordinator = hass.data[DOMAIN].get(entry.entry_id)
            if coordinator is not None:
                return list(coordinator.config.rooms.values())
        return [
            ZoningRoom.from_dict(data)
            for data in self._flow_data.get("rooms", [])
        ]

    def _used_climate_entity_ids(
        self, *, exclude_zone_id: str | None = None
    ) -> list[str]:
        """Climate entities already claimed by zones."""
        used: list[str] = []
        for zone in self._zones_for_mapping():
            if exclude_zone_id and zone.zone_id == exclude_zone_id:
                continue
            if zone.climate_entity_id:
                used.append(zone.climate_entity_id)
        return used

    def _used_temperature_entity_ids(
        self, *, exclude_room_id: str | None = None
    ) -> list[str]:
        """Temperature sensors already claimed by rooms."""
        used: list[str] = []
        for room in self._rooms_for_mapping():
            if exclude_room_id and room.room_id == exclude_room_id:
                continue
            if room.temperature_entity_id:
                used.append(room.temperature_entity_id)
        return used

    def _used_set_point_climate_ids(
        self, *, exclude_room_id: str | None = None
    ) -> list[str]:
        """Set-point source climates already claimed by rooms."""
        used: list[str] = []
        for room in self._rooms_for_mapping():
            if exclude_room_id and room.room_id == exclude_room_id:
                continue
            if room.set_point_source_entity_id:
                used.append(room.set_point_source_entity_id)
        return used

    def _used_vent_entity_ids(
        self, *, exclude_room_id: str | None = None
    ) -> list[str]:
        """Smart vent entities already claimed by rooms."""
        used: list[str] = []
        for room in self._rooms_for_mapping():
            if exclude_room_id and room.room_id == exclude_room_id:
                continue
            for vent in room.vents:
                if (
                    vent.entity_id
                    and vent.vent_zoning_type != VentZoningType.MANUAL
                ):
                    used.append(vent.entity_id)
        return used

    @staticmethod
    def _room_form_description_placeholders(
        global_options: GlobalOptions,
    ) -> dict[str, str]:
        """Translation placeholders for room form helper text."""
        return {
            "global_set_point": comfort_global_display(global_options, "set_point"),
            "global_min": comfort_global_display(global_options, "min"),
            "global_max": comfort_global_display(global_options, "max"),
            "global_threshold": f"{global_options.set_point_threshold:g}",
            "global_inactive_threshold": (
                f"{global_options.inactive_set_point_threshold:g}"
            ),
            "global_sensor_fallback": str(global_options.sensor_fallback_default),
            "global_vent_fallback": str(global_options.vent_fallback_default),
            "global_open_response": str(
                global_options.open_window_door_response_default
            ),
            "global_eco_mode": str(global_options.eco_mode_default),
        }

    @staticmethod
    def _comfort_description_placeholders(
        global_options: GlobalOptions,
    ) -> dict[str, str]:
        """Backward-compatible alias for room form description placeholders."""
        return FlairVentZoningConfigFlow._room_form_description_placeholders(
            global_options
        )

    def _room_flow_global_options(self) -> GlobalOptions:
        """Global defaults for the initial-setup room step."""
        return GlobalOptions.from_dict(self._flow_data.get("global_options", {}))

    def _async_show_room_form(
        self,
        *,
        step_id: str,
        global_options: GlobalOptions,
        data_schema: vol.Schema,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Show a room form with global comfort hints in helper text."""
        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            errors=errors,
            description_placeholders=self._room_form_description_placeholders(
                global_options
            ),
        )

    def _async_show_zone_form(
        self,
        *,
        step_id: str,
        data_schema: vol.Schema,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Show a zone form using the same placeholder/helper pattern as setup."""
        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            errors=errors,
        )

    @staticmethod
    def _inherit_tri_state_order() -> list[str]:
        return [state.value for state in InheritTriState]

    @staticmethod
    def _open_response_order() -> list[str]:
        return ["inherit", *[response.value for response in OpenResponse]]

    @staticmethod
    def _room_inherit_default(room, field: str) -> str:
        """Return the stored inherit/override value for room inherit selects."""
        if room is None:
            return "inherit"
        overrides = room.inheritable_overrides
        if field == "sensor_fallback":
            return str(overrides.sensor_fallback)
        if field == "vent_fallback":
            return str(overrides.vent_fallback)
        if field == CONF_OPEN_RESPONSE:
            value = overrides.open_window_door_response
            return "inherit" if isinstance(value, InheritTriState) else str(value)
        return "inherit"

    def _inherit_field_for_form(
        self,
        user_input: dict[str, Any] | None,
        room,
        field: str,
    ) -> str:
        """Resolve inherit select defaults for dynamic room forms."""
        if user_input and field in user_input:
            return user_input[field]
        return self._room_inherit_default(room, field)

    def _room_inherit_schema_fields(
        self,
        room=None,
        user_input: dict[str, Any] | None = None,
        *,
        global_options: GlobalOptions | None = None,
    ) -> dict:
        """Tri-state and open-response inherit selects with global default labels."""
        options = global_options or GlobalOptions()
        form_input = user_input or {}
        fields: dict = {}
        tri_state_order = self._inherit_tri_state_order()
        for field in INHERIT_TRI_STATE_FIELDS:
            fields[
                _optional_key(
                    field,
                    self._inherit_field_for_form(form_input, room, field),
                )
            ] = config_flow_inherit_select_selector(
                field,
                options,
                canonical_order=tri_state_order,
            )
        fields[
            _optional_key(
                CONF_OPEN_RESPONSE,
                self._inherit_field_for_form(form_input, room, CONF_OPEN_RESPONSE),
            )
        ] = config_flow_inherit_select_selector(
            CONF_OPEN_RESPONSE,
            options,
            canonical_order=self._open_response_order(),
        )
        return fields

    @staticmethod
    def _comfort_source_selector(
        global_options: GlobalOptions,
        field: str,
    ) -> SelectSelector:
        labels = comfort_source_select_labels(global_options, field)
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value="inherit", label=labels["inherit"]),
                    SelectOptionDict(value="custom", label=labels["custom"]),
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

    @staticmethod
    def _threshold_source_selector(
        global_options: GlobalOptions,
        *,
        inactive: bool = False,
    ) -> SelectSelector:
        labels = (
            inactive_threshold_source_select_labels(global_options)
            if inactive
            else threshold_source_select_labels(global_options)
        )
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value="inherit", label=labels["inherit"]),
                    SelectOptionDict(value="custom", label=labels["custom"]),
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

    @staticmethod
    def _threshold_number_selector() -> NumberSelector:
        return NumberSelector(
            NumberSelectorConfig(
                min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
            )
        )

    @staticmethod
    def _apply_comfort_overrides_from_input(
        overrides,
        user_input: dict[str, Any],
        global_options: GlobalOptions,
    ) -> None:
        """Store room comfort overrides from inherit/custom source fields."""
        for field, source_key, value_key in COMFORT_FIELD_SPECS:
            raw_source = user_input.get(source_key)
            source = normalize_comfort_source_option(
                str(raw_source) if raw_source is not None else "inherit",
                global_options,
                field,
            )
            value = user_input.get(value_key)
            if source == "custom":
                if _blank(value):
                    setattr(overrides, field, InheritTriState.INHERIT)
                else:
                    setattr(overrides, field, float(value))
            else:
                # Inherit (explicit or default). Ignore value fields when not overriding.
                setattr(overrides, field, InheritTriState.INHERIT)

    @staticmethod
    def _apply_threshold_override_from_input(
        overrides,
        user_input: dict[str, Any],
        global_options: GlobalOptions,
    ) -> None:
        """Store room set-point threshold override from inherit/custom fields."""
        for field, source_key, value_key in THRESHOLD_FIELD_SPECS:
            raw_source = user_input.get(source_key)
            source = normalize_threshold_source_option(
                str(raw_source) if raw_source is not None else "inherit",
                global_options,
                inactive=(field == "inactive_set_point_threshold"),
            )
            value = user_input.get(value_key)
            if source == "custom":
                if _blank(value):
                    setattr(overrides, field, InheritTriState.INHERIT)
                else:
                    setattr(overrides, field, float(value))
            else:
                setattr(overrides, field, InheritTriState.INHERIT)

    @staticmethod
    def _validate_override_source_input(
        user_input: dict[str, Any],
        global_options: GlobalOptions,
    ) -> dict[str, str]:
        """Require a value when override is selected."""
        errors: dict[str, str] = {}
        for field, source_key, value_key in COMFORT_FIELD_SPECS:
            raw_source = user_input.get(source_key)
            source = normalize_comfort_source_option(
                str(raw_source) if raw_source is not None else "inherit",
                global_options,
                field,
            )
            if source == "custom" and _blank(user_input.get(value_key)):
                errors[value_key] = "required"
        for field, source_key, value_key in THRESHOLD_FIELD_SPECS:
            raw_source = user_input.get(source_key)
            source = normalize_threshold_source_option(
                str(raw_source) if raw_source is not None else "inherit",
                global_options,
                inactive=(field == "inactive_set_point_threshold"),
            )
            if source == "custom" and _blank(user_input.get(value_key)):
                errors[value_key] = "required"
        return errors

    @staticmethod
    def _validate_comfort_source_input(
        user_input: dict[str, Any],
        global_options: GlobalOptions,
    ) -> dict[str, str]:
        """Require a value when override is selected."""
        return FlairVentZoningConfigFlow._validate_override_source_input(
            user_input,
            global_options,
        )

    def _comfort_source_for_form(
        self,
        user_input: dict[str, Any] | None,
        room,
        field: str,
        source_key: str,
    ) -> str:
        """Resolve inherit/override source for dynamic room comfort fields."""
        if user_input and source_key in user_input:
            return user_input[source_key]
        return self._room_comfort_source_default(room, field)

    def _global_options_from_input(
        self,
        user_input: dict[str, Any],
        existing: GlobalOptions | None = None,
    ) -> GlobalOptions:
        """Build options while preserving model fields absent from this form."""
        payload = (existing or GlobalOptions()).to_dict()
        payload.update(user_input)
        if existing is not None:
            # Optional fields exposed by Options are cleared when omitted.
            if CONF_HVAC_CLASH_SCRIPT not in user_input:
                payload[CONF_HVAC_CLASH_SCRIPT] = None
        payload[CONF_HVAC_CLASH_SCRIPT] = (
            None
            if _blank(payload.get(CONF_HVAC_CLASH_SCRIPT))
            else payload.get(CONF_HVAC_CLASH_SCRIPT)
        )
        return GlobalOptions.from_dict(payload)

    def _global_comfort_schema_fields(
        self,
        options: GlobalOptions | None = None,
    ) -> dict:
        """Schema fields for global default comfort targets."""
        defaults = options or GlobalOptions()
        return {
            _required_key(
                CONF_DEFAULT_SET_POINT,
                defaults.default_set_point,
            ): self._comfort_number_selector(),
            _required_key(
                CONF_DEFAULT_MIN,
                defaults.default_min,
            ): self._comfort_number_selector(),
            _required_key(
                CONF_DEFAULT_MAX,
                defaults.default_max,
            ): self._comfort_number_selector(),
        }

    @staticmethod
    def _room_comfort_default(room, field: str):
        """Return a custom override for forms, or None when inheriting global."""
        if room is None:
            return None
        value = getattr(room.inheritable_overrides, field)
        if value == InheritTriState.INHERIT:
            return None
        return float(value)

    @staticmethod
    def _room_comfort_source_default(room, field: str) -> str:
        """Return inherit/custom source for room comfort form fields."""
        if room is None:
            return "inherit"
        value = getattr(room.inheritable_overrides, field)
        return "custom" if value != InheritTriState.INHERIT else "inherit"

    def _room_comfort_schema_fields(
        self,
        room=None,
        user_input: dict[str, Any] | None = None,
        *,
        global_options: GlobalOptions | None = None,
    ) -> dict:
        """Inherit/override source with value fields always visible for HA forms."""
        options = global_options or GlobalOptions()
        fields: dict = {}
        form_input = user_input or {}
        for field, source_key, value_key in COMFORT_FIELD_SPECS:
            fields[
                _required_key(
                    source_key,
                    self._comfort_source_for_form(
                        form_input, room, field, source_key
                    ),
                )
            ] = self._comfort_source_selector(options, field)

            suggested = vol.UNDEFINED
            if value_key in form_input and not _blank(form_input.get(value_key)):
                suggested = form_input[value_key]
            else:
                room_default = self._room_comfort_default(room, field)
                if room_default is not None:
                    suggested = room_default
            fields[_optional_key(value_key, suggested)] = self._comfort_number_selector()
        return fields

    def _room_threshold_schema_fields(
        self,
        room=None,
        user_input: dict[str, Any] | None = None,
        *,
        global_options: GlobalOptions | None = None,
    ) -> dict:
        """Inherit/override source with threshold value field for room forms."""
        options = global_options or GlobalOptions()
        fields: dict = {}
        form_input = user_input or {}
        for field, source_key, value_key in THRESHOLD_FIELD_SPECS:
            fields[
                _required_key(
                    source_key,
                    self._comfort_source_for_form(
                        form_input, room, field, source_key
                    ),
                )
            ] = self._threshold_source_selector(
                options,
                inactive=(field == "inactive_set_point_threshold"),
            )

            suggested = vol.UNDEFINED
            if value_key in form_input and not _blank(form_input.get(value_key)):
                suggested = form_input[value_key]
            else:
                room_default = self._room_comfort_default(room, field)
                if room_default is not None:
                    suggested = room_default
            fields[_optional_key(value_key, suggested)] = self._threshold_number_selector()
        return fields

    def _user_schema(self) -> vol.Schema:
        return vol.Schema({_optional_key(CONF_MANUAL_ACK, default=False): bool})

    def _global_schema(self) -> vol.Schema:
        return vol.Schema(
            {
                _required_key(
                    CONF_TEMPERATURE_UNIT,
                    DEFAULT_TEMPERATURE_UNIT,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=["F", "C"],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                **self._global_comfort_schema_fields(),
                _optional_key(
                    "set_point_threshold",
                    DEFAULT_SET_POINT_THRESHOLD,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    "inactive_set_point_threshold",
                    DEFAULT_INACTIVE_SET_POINT_THRESHOLD,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    "duct_pressure_threshold_kpa",
                    DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    "connection_alert_grace_minutes",
                    DEFAULT_CONNECTION_ALERT_GRACE_MINUTES,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=60, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    "hvac_clash_debounce_minutes",
                    DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=30, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    "control_interval_seconds",
                    DEFAULT_CONTROL_INTERVAL_SECONDS,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=10, max=300, step=5, mode=NumberSelectorMode.BOX
                    )
                ),
            }
        )

    def _zone_schema(self) -> vol.Schema:
        return vol.Schema(
            {
                _required_key(CONF_ZONE_NAME): TextSelector(),
                _required_key(CONF_AREA_ID): AreaSelector(AreaSelectorConfig()),
                _required_key(CONF_CLIMATE_ENTITY): self._entity_selector(
                    domain="climate",
                    exclude_entities=self._used_climate_entity_ids(),
                ),
            }
        )

    def _zone_wiring_schema(self, zone: ThermostatZone | None = None) -> vol.Schema:
        """Zone entity wiring only; HVAC settings live on zone entities."""
        defaults = zone or ThermostatZone(
            zone_id="",
            name="",
            climate_entity_id="",
            area_id="",
        )
        return vol.Schema(
            {
                _required_key(
                    CONF_ZONE_NAME,
                    defaults.name,
                ): TextSelector(),
                _required_key(
                    CONF_AREA_ID,
                    defaults.area_id if defaults.area_id else vol.UNDEFINED,
                ): AreaSelector(AreaSelectorConfig()),
                _required_key(
                    CONF_CLIMATE_ENTITY,
                    defaults.climate_entity_id,
                ): self._entity_selector(
                    domain="climate",
                    exclude_entities=self._used_climate_entity_ids(
                        exclude_zone_id=defaults.zone_id or None
                    ),
                    keep_entity_id=defaults.climate_entity_id or None,
                ),
                _optional_key(
                    CONF_STATIC_PRESSURE,
                    defaults.zone_static_pressure_entity_id
                    if defaults.zone_static_pressure_entity_id
                    else vol.UNDEFINED,
                ): self._entity_selector(domain="sensor"),
            }
        )

    def _zone_edit_schema(self, zone: ThermostatZone | None = None) -> vol.Schema:
        """Backward-compatible alias for zone wiring schema."""
        return self._zone_wiring_schema(zone)

    def _zone_picker_schema(self, coordinator) -> vol.Schema:
        options = [
            SelectOptionDict(value=zone.zone_id, label=zone.name)
            for zone in coordinator.config.zones.values()
        ]
        return vol.Schema(
            {
                _required_key(CONF_ZONE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )

    @staticmethod
    def _sanitize_vent_input(user_input: dict[str, Any]) -> dict[str, Any]:
        """Drop vent row keys above the selected vent count."""
        cleaned = dict(user_input)
        if CONF_VENT_COUNT not in cleaned:
            return cleaned
        vent_count = int(cleaned.get(CONF_VENT_COUNT, 0) or 0)
        for index in range(vent_count, MAX_VENTS_PER_ROOM):
            for section_key in vent_section_keys_for_index(index):
                cleaned.pop(section_key, None)
            for key in vent_keys_for_index(index, include_type=True):
                cleaned.pop(key, None)
            for key in legacy_vent_keys_for_index(index, include_type=True):
                cleaned.pop(key, None)
        return cleaned

    @staticmethod
    def _room_vents_step_id(context: str) -> str:
        """Map pending-room context to the vents step id."""
        if context == "add":
            return "add_room_vents"
        if context == "edit":
            return "edit_room_vents"
        return "room_vents"

    @staticmethod
    def _vent_step_description_placeholders() -> dict[str, str]:
        """Python-owned vents step copy (immune to stale translation caches)."""
        return {"vent_step_description": VENT_STEP_DESCRIPTION}

    def _resolve_vent_count(
        self,
        user_input: dict[str, Any] | None,
        *,
        room=None,
        default_count: int = 1,
        min_vents: int = 1,
    ) -> int:
        """Return the number of vent rows to show in a room form."""
        if user_input is not None and user_input.get(CONF_VENT_COUNT) is not None:
            vent_count = int(user_input.get(CONF_VENT_COUNT) or default_count)
        elif room and room.vents:
            vent_count = len(room.vents)
        elif room and room.temperature_entity_id:
            vent_count = 0
        else:
            vent_count = default_count
        return max(min_vents, min(vent_count, MAX_VENTS_PER_ROOM))

    @staticmethod
    def _validate_vent_wiring_input(
        user_input: dict[str, Any],
        *,
        min_vents: int = 1,
    ) -> dict[str, Any]:
        """Validate indexed vent fields from a room wiring form.

        Use ``errors["base"]`` string translation keys only. Nested dicts under
        section keys render as ``[object Object]`` in HA's ha-form banner.
        """
        sanitized = FlairVentZoningConfigFlow._sanitize_vent_input(user_input)
        errors: dict[str, Any] = {}
        vent_count = int(sanitized.get(CONF_VENT_COUNT, 0) or 0)
        if vent_count < min_vents:
            errors[CONF_VENT_COUNT] = "required"
            return errors
        missing_smart_entity = False
        for index in range(vent_count):
            block = read_vent_section(sanitized, index)
            vent_type = block.get(VENT_FIELD_TYPE) or VentZoningType.SMART
            if str(vent_type) != VentZoningType.MANUAL and not block.get(
                VENT_FIELD_ENTITY
            ):
                missing_smart_entity = True
        if missing_smart_entity:
            errors["base"] = "smart_vent_entity_required"
        return errors

    def _vent_detail_schema_fields(
        self,
        vent_count: int,
        *,
        room=None,
        include_type: bool = False,
    ) -> dict[Any, Any]:
        """Build per-vent section schemas for a fixed vent count."""
        exclude_room_id = room.room_id if room is not None else None
        used_vents = self._used_vent_entity_ids(exclude_room_id=exclude_room_id)
        fields: dict[Any, Any] = {}
        for index in range(vent_count):
            vent = room.vents[index] if room and index < len(room.vents) else None
            section_fields: dict[Any, Any] = {
                _optional_key(
                    VENT_FIELD_ENTITY,
                    vent.entity_id
                    if vent
                    and vent.vent_zoning_type != VentZoningType.MANUAL
                    else vol.UNDEFINED,
                ): self._entity_selector(
                    domain=["cover", "input_select", "template"],
                    exclude_entities=used_vents,
                    keep_entity_id=(
                        vent.entity_id
                        if vent and vent.vent_zoning_type != VentZoningType.MANUAL
                        else None
                    ),
                ),
            }
            if include_type:
                section_fields[_optional_key(
                    VENT_FIELD_TYPE,
                    str(vent.vent_zoning_type)
                    if vent
                    else VentZoningType.SMART,
                )] = _vent_zoning_type_selector()
            fields[vol.Required(vent_section_key(index))] = section(
                vol.Schema(section_fields),
                {"collapsed": False},
            )
        return fields

    def _init_room_basics_schema(self, *, first_room: bool = True) -> vol.Schema:
        """Initial setup: area, name, optional temp/climate, and vent count.

        When skip is available (first room), area is optional in the schema so the
        HA frontend does not block submit before skip can be handled server-side.
        """
        fields: dict[Any, Any] = {}
        if first_room:
            fields[_optional_key(CONF_SKIP_ROOM, default=False)] = bool
            # Optional in schema so Skip is not blocked by HA required checks;
            # async_step_room still requires area when not skipping.
            fields[
                _optional_key(
                    CONF_AREA_ID,
                    label="Home Assistant area (optional when skipping)",
                    placeholder="Home Assistant area (optional when skipping)",
                )
            ] = AreaSelector(AreaSelectorConfig())
        else:
            fields[_required_key(CONF_AREA_ID)] = AreaSelector(AreaSelectorConfig())
        fields[_optional_key(CONF_ROOM_NAME)] = TextSelector()
        fields[_optional_key(CONF_TEMPERATURE_ENTITY)] = self._entity_selector(
            domain="sensor",
            device_class="temperature",
            exclude_entities=self._used_temperature_entity_ids(),
        )
        fields[_optional_key(CONF_SET_POINT_CLIMATE)] = self._entity_selector(
            domain="climate",
            exclude_entities=self._used_set_point_climate_ids(),
        )
        fields[_required_key(CONF_VENT_COUNT, "1")] = _vent_count_selector()
        fields.update(self._room_motion_schema_fields())
        fields.update(self._room_entry_sensor_schema_fields())
        return vol.Schema(fields)

    def _room_entry_sensor_schema_fields(self, room=None) -> dict[Any, Any]:
        """Optional door/window binary_sensor multi-picker for room setup."""
        suggested = vol.UNDEFINED
        if room and room.window_door_sensors:
            suggested = [
                sensor.entity_id
                for sensor in room.window_door_sensors
                if sensor.entity_id
            ]
        return {
            _optional_key(CONF_WINDOW_DOOR_ENTITIES, suggested): EntitySelector(
                EntitySelectorConfig(
                    multiple=True,
                    filter=[
                        {"domain": "binary_sensor", "device_class": "door"},
                        {"domain": "binary_sensor", "device_class": "window"},
                    ],
                )
            )
        }

    def _room_motion_schema_fields(self, room=None) -> dict[Any, Any]:
        """Optional motion-based active mode fields for room setup forms."""
        return {
            _optional_key(
                CONF_MOTION_ENABLED,
                room.motion_enabled if room else False,
            ): BooleanSelector(),
            _optional_key(
                CONF_MOTION_ENTITY,
                (
                    list(room.motion_entity_ids)
                    if room and room.motion_entity_ids
                    else vol.UNDEFINED
                ),
            ): self._entity_selector(
                domain="binary_sensor",
                device_class="motion",
                multiple=True,
            ),
            _optional_key(
                CONF_MOTION_TIMEOUT,
                (
                    "inherit"
                    if room is None
                    or room.inheritable_overrides.motion_timeout_minutes
                    == InheritTriState.INHERIT
                    else str(room.inheritable_overrides.motion_timeout_minutes)
                ),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value="inherit", label="Inherit from global"),
                        SelectOptionDict(value="15", label="15 minutes"),
                        SelectOptionDict(value="30", label="30 minutes"),
                        SelectOptionDict(value="45", label="45 minutes"),
                        SelectOptionDict(value="60", label="60 minutes"),
                        SelectOptionDict(value="90", label="90 minutes"),
                        SelectOptionDict(value="120", label="120 minutes"),
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
        }

    def _room_vents_schema(
        self,
        vent_count: int,
        *,
        room=None,
        include_type: bool = False,
    ) -> vol.Schema:
        """Per-vent wiring for a known vent count."""
        fields: dict[Any, Any] = {}
        fields.update(
            self._vent_detail_schema_fields(
                vent_count,
                room=room,
                include_type=include_type,
            )
        )
        return vol.Schema(fields)

    def _reconfigure_room_basics_schema(
        self,
        coordinator,
        room=None,
    ) -> vol.Schema:
        """Reconfigure room basics without per-vent fields."""
        zone_options = [
            SelectOptionDict(value=zone.zone_id, label=zone.name)
            for zone in coordinator.config.zones.values()
        ]
        vent_count = len(room.vents) if room and room.vents else 1
        if room and room.temperature_entity_id and not room.vents:
            vent_count = 0
        return vol.Schema(
            {
                _required_key(
                    "zone_id",
                    room.zone_id if room else vol.UNDEFINED,
                    placeholder="Thermostat zone",
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=zone_options, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                _required_key(
                    CONF_AREA_ID, room.area_id if room else vol.UNDEFINED
                ): AreaSelector(AreaSelectorConfig()),
                _optional_key(
                    CONF_ROOM_NAME, room.name if room else vol.UNDEFINED
                ): TextSelector(),
                _optional_key(
                    CONF_TEMPERATURE_ENTITY,
                    room.temperature_entity_id if room else vol.UNDEFINED,
                ): self._entity_selector(
                    domain="sensor",
                    device_class="temperature",
                    exclude_entities=self._used_temperature_entity_ids(
                        exclude_room_id=room.room_id if room else None
                    ),
                    keep_entity_id=(
                        room.temperature_entity_id if room else None
                    ),
                ),
                _optional_key(
                    CONF_SET_POINT_CLIMATE,
                    room.set_point_source_entity_id if room else vol.UNDEFINED,
                ): self._entity_selector(
                    domain="climate",
                    exclude_entities=self._used_set_point_climate_ids(
                        exclude_room_id=room.room_id if room else None
                    ),
                    keep_entity_id=(
                        room.set_point_source_entity_id if room else None
                    ),
                ),
                _required_key(CONF_VENT_COUNT, str(vent_count)): _vent_count_selector(),
                _optional_key(
                    CONF_CONNECTION_SCRIPT,
                    room.connection_lost_script_entity_id if room else vol.UNDEFINED,
                ): self._entity_selector(domain="script"),
                **self._room_motion_schema_fields(room),
                **self._room_entry_sensor_schema_fields(room),
            }
        )

    def _room_more_schema(self) -> vol.Schema:
        """Ask whether to add another room during initial setup."""
        return vol.Schema(
            {
                _optional_key(CONF_ADD_ANOTHER_ROOM, default=False): bool,
            }
        )

    def _zone_more_schema(self) -> vol.Schema:
        """Ask whether to add another zone during initial setup."""
        return vol.Schema(
            {
                _optional_key(CONF_ADD_ANOTHER_ZONE, default=False): bool,
            }
        )

    def _init_room_schema(
        self,
        user_input: dict[str, Any] | None = None,
        *,
        first_room: bool = True,
    ) -> vol.Schema:
        """Backward-compatible alias for init room basics schema."""
        return self._init_room_basics_schema(first_room=first_room)

    def _room_schema(
        self,
        user_input: dict[str, Any] | None = None,
        *,
        global_options: GlobalOptions | None = None,
    ) -> vol.Schema:
        options = global_options or self._room_flow_global_options()
        return vol.Schema(
            {
                _optional_key(CONF_SKIP_ROOM, default=False): bool,
                _required_key(CONF_AREA_ID): AreaSelector(AreaSelectorConfig()),
                _optional_key(CONF_ROOM_NAME): TextSelector(),
                _optional_key(CONF_TEMPERATURE_ENTITY): self._entity_selector(
                    domain="sensor", device_class="temperature"
                ),
                _optional_key(CONF_VENT_ENTITY_ID): self._entity_selector(
                    domain=["cover", "input_select", "template"]
                ),
                _optional_key(
                    CONF_VENT_ZONING_TYPE,
                    VentZoningType.SMART,
                ): _vent_zoning_type_selector(),
                **self._room_comfort_schema_fields(
                    user_input=user_input,
                    global_options=options,
                ),
                **self._room_threshold_schema_fields(
                    user_input=user_input,
                    global_options=options,
                ),
            }
        )

    def _room_wiring_schema(
        self,
        coordinator,
        room=None,
        user_input: dict[str, Any] | None = None,
    ) -> vol.Schema:
        """Backward-compatible alias for reconfigure room basics schema."""
        return self._reconfigure_room_basics_schema(coordinator, room)

    def _room_edit_schema(
        self,
        coordinator,
        room=None,
        *,
        user_input: dict[str, Any] | None = None,
    ) -> vol.Schema:
        """Backward-compatible alias for room wiring schema."""
        return self._room_wiring_schema(coordinator, room, user_input=user_input)

    def _room_picker_schema(self, coordinator) -> vol.Schema:
        options = [
            SelectOptionDict(value=room.room_id, label=room.name)
            for room in coordinator.config.rooms.values()
        ]
        return vol.Schema(
            {
                _required_key(CONF_ROOM_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )

    def _confirm_delete_schema(self) -> vol.Schema:
        """Confirmation checkbox; key is the visible label (no underscore fallback)."""
        return vol.Schema(
            {
                _optional_key(CONF_CONFIRM_DELETE, default=False): bool,
            }
        )

    def _confirm_delete_zone_schema(self) -> vol.Schema:
        """Zone delete confirm; key states rooms are deleted too."""
        return vol.Schema(
            {
                _optional_key(CONF_CONFIRM_DELETE_ZONE, default=False): bool,
            }
        )

    def _reconfigure_menu_schema(self) -> vol.Schema:
        return vol.Schema(
            {
                _required_key(CONF_MENU_ACTION): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value="add_zone", label="Add zone"),
                            SelectOptionDict(value="edit_zone", label="Edit zone"),
                            SelectOptionDict(value="delete_zone", label="Delete zone"),
                            SelectOptionDict(value="add_room", label="Add room"),
                            SelectOptionDict(value="edit_room", label="Edit room"),
                            SelectOptionDict(
                                value="delete_room", label="Delete room"
                            ),
                            SelectOptionDict(
                                value="reapply_globals",
                                label="Re-apply global settings to all zones/rooms",
                            ),
                            SelectOptionDict(
                                value="reapply_zone",
                                label="Re-apply zone settings to rooms in zone",
                            ),
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )


class FlairVentZoningOptionsFlow(config_entries.OptionsFlow):
    """Handle global integration options."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry

    def _schema_with_suggestions(
        self,
        data_schema: vol.Schema,
        user_input: dict[str, Any] | None,
    ) -> vol.Schema:
        """Keep submitted values on screen when validation fails."""
        if user_input:
            return self.add_suggested_values_to_schema(data_schema, user_input)
        return data_schema

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage global integration options."""
        coordinator = self.hass.data[DOMAIN][self._config_entry.entry_id]
        errors: dict[str, str] = {}
        if user_input is not None:
            global_options = FlairVentZoningConfigFlow._global_options_from_input(
                self, user_input, coordinator.config.global_options
            )
            errors.update(validate_global_comfort_band(global_options))
            if not errors:
                coordinator.config.global_options = global_options
                await coordinator.async_save_config()
                return self.async_create_entry(title="", data={})

        options = coordinator.config.global_options

        return self.async_show_form(
            step_id="init",
            data_schema=self._schema_with_suggestions(
                self._options_schema(options), user_input
            ),
            errors=errors,
        )

    def _options_schema(self, options: GlobalOptions) -> vol.Schema:
        """Build the options flow schema."""
        return vol.Schema(
            {
                _required_key(
                    CONF_TEMPERATURE_UNIT,
                    options.temperature_unit,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=["F", "C"], mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                _required_key(
                    CONF_DEFAULT_SET_POINT,
                    options.default_set_point,
                ): FlairVentZoningConfigFlow._comfort_number_selector(),
                _required_key(
                    CONF_DEFAULT_MIN,
                    options.default_min,
                ): FlairVentZoningConfigFlow._comfort_number_selector(),
                _required_key(
                    CONF_DEFAULT_MAX,
                    options.default_max,
                ): FlairVentZoningConfigFlow._comfort_number_selector(),
                _required_key(
                    "set_point_threshold",
                    options.set_point_threshold,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "inactive_set_point_threshold",
                    options.inactive_set_point_threshold,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "connection_alert_grace_minutes",
                    options.connection_alert_grace_minutes,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=60, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "hvac_clash_debounce_minutes",
                    options.hvac_clash_debounce_minutes,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=30, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "duct_pressure_threshold_kpa",
                    options.duct_pressure_threshold_kpa,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=10, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "obstructed_back_pressure_weight",
                    options.obstructed_back_pressure_weight,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=1, step=0.1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "max_restriction_ratio",
                    options.max_restriction_ratio,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.20, max=0.50, step=0.01, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "max_restriction_ratio_risk_acked",
                    options.max_restriction_ratio_risk_acked,
                ): bool,
                _required_key(
                    "runtime_retention_days",
                    options.runtime_retention_days,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=30, max=3650, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "control_interval_seconds",
                    options.control_interval_seconds,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=10, max=300, step=5, mode=NumberSelectorMode.BOX
                    )
                ),
                _required_key(
                    "motion_timeout_minutes_default",
                    options.motion_timeout_minutes_default,
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=240, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                _optional_key(
                    CONF_HVAC_CLASH_SCRIPT,
                    options.hvac_clash_script_entity_id
                    if options.hvac_clash_script_entity_id
                    else vol.UNDEFINED,
                ): FlairVentZoningConfigFlow._entity_selector(domain="script"),
            }
        )
