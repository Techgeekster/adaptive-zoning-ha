"""Constants for the Flair Zoning integration."""

from __future__ import annotations

DOMAIN = "flair_zoning"
ENTITY_PREFIX = "flair_zoning_"
INTEGRATION_NAME = "Flair Zoning"

STORAGE_VERSION = 1
STORAGE_KEY = "flair_zoning.{entry_id}"

# Global option defaults (data-model.md / FR-030–036, FR-032–034, FR-004j, FR-023a)
DEFAULT_TEMPERATURE_UNIT = "F"
DEFAULT_SET_POINT_THRESHOLD = 1.0
DEFAULT_INACTIVE_SET_POINT_THRESHOLD = 3.0
DEFAULT_INACTIVE_OVERRIDE_FLOOR = 50.0
DEFAULT_INACTIVE_OVERRIDE_CEILING = 90.0
DEFAULT_CONNECTION_ALERT_GRACE_MINUTES = 5
DEFAULT_HVAC_CLASH_DEBOUNCE_MINUTES = 2
DEFAULT_DUCT_PRESSURE_THRESHOLD_KPA = 1.0
DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT = 0.5
DEFAULT_ECO_MODE_ENABLED = False
DEFAULT_ECO_COOLING_DELTA = 3.0
# Default zone runtime history window (FR-004j). Matches Home Assistant Recorder
# default purge (~10 days). Increase in Global settings to opt in to longer
# chart history stored by Flair Zoning; align Recorder ``purge_keep_days`` to
# the same value (or higher) so sync can backfill the full window.
DEFAULT_RUNTIME_RETENTION_DAYS = 10
DEFAULT_CONTROL_INTERVAL_SECONDS = 30
DEFAULT_OPEN_WINDOW_DOOR_RESPONSE = "none"
DEFAULT_SENSOR_FALLBACK = "enabled"
DEFAULT_VENT_FALLBACK = "enabled"
DEFAULT_MOTION_TIMEOUT_MINUTES = 30
DEFAULT_ECO_MODE_DEFAULT = "disabled"
DEFAULT_MANUAL_OVERRIDE_TIMEOUT_HOURS = 6
RECOMMENDED_HVAC_CLASH_SCRIPT_ENTITY_ID = "script.flair_zoning_hvac_clash"
# Eco equalization / set-point-drift fan window before compressor escalate.
DEFAULT_ECO_ADJUSTMENT_PERIOD_MINUTES = 120.0
# Backward-compat alias for older imports/tests.
DEFAULT_ECO_ADJUSTMENT_PERIOD_HOURS = DEFAULT_ECO_ADJUSTMENT_PERIOD_MINUTES / 60.0
DEFAULT_SET_POINT = 72.0
DEFAULT_MIN = 68.0
DEFAULT_MAX = 75.0
# Back-pressure: max closed weight as fraction of vent count (FR-006)
DEFAULT_MAX_RESTRICTION_RATIO = 1.0 / 3.0
MIN_MAX_RESTRICTION_RATIO = 0.20
MAX_MAX_RESTRICTION_RATIO = 0.50

# Vent restriction weights (FR-006, FR-003-manual-c)
WEIGHT_OPEN = 0.0
WEIGHT_HALF = 0.5
WEIGHT_CLOSED = 1.0

# Thermostat write attribution TTL (research.md R3).
# Nest/Google climates often echo set_temperature well after 5s.
PENDING_THERMOSTAT_WRITE_TTL_SECONDS = 30
# Nest often echoes zoning set_temperature after the pending TTL; suppress
# temperature-only attribution for this long after an extension write.
EXTENSION_CLIMATE_ECHO_SUPPRESS_SECONDS = 120
# Extra degrees beyond threshold so climate clearly calls (FR-015k)
DEMAND_CALL_OFFSET_EXTRA = 1.0

# Event debounce for coordinator refresh (research.md R4)
STATE_CHANGE_DEBOUNCE_SECONDS = 0.25

# Room comfort number/select inherit sync (paired entity refresh)
SIGNAL_ROOM_COMFORT_CHANGED = f"{DOMAIN}_room_comfort_changed"
SIGNAL_ZONE_HVAC_MODE_CHANGED = f"{DOMAIN}_zone_hvac_mode_changed"

# Config-flow copy owned by Python so stale translation caches cannot resurrect it.
VENT_STEP_DESCRIPTION = "Link each supply vent for this room."

# Lovelace strategy module (Keymaster-style; research.md R6 / FR-040)
FILES_URL_BASE = f"/{DOMAIN}_files"
STRATEGY_BOOT_FILENAME = "flair_zoning_boot.js"
STRATEGY_FILENAME = "flair_zoning_loader.js"
STRATEGY_SPINNER_FILENAME = "flair_zoning_spinner.js"
STRATEGY_CORE_FILENAME = "flair_zoning.js"
INTEGRATION_VERSION = "0.3.241"
STRATEGY_PATH = f"{FILES_URL_BASE}/{STRATEGY_FILENAME}?v={INTEGRATION_VERSION}"
STRATEGY_BOOT_PATH = (
    f"{FILES_URL_BASE}/{STRATEGY_BOOT_FILENAME}?v={INTEGRATION_VERSION}"
)
STRATEGY_SPINNER_PATH = (
    f"{FILES_URL_BASE}/{STRATEGY_SPINNER_FILENAME}?v={INTEGRATION_VERSION}"
)
STRATEGY_RESOURCE_TYPE = "js"
STRATEGY_BOOT_PATH_UNVERSIONED = f"{FILES_URL_BASE}/{STRATEGY_BOOT_FILENAME}"
STRATEGY_PATH_UNVERSIONED = f"{FILES_URL_BASE}/{STRATEGY_FILENAME}"
STRATEGY_SPINNER_PATH_UNVERSIONED = f"{FILES_URL_BASE}/{STRATEGY_SPINNER_FILENAME}"
STRATEGY_LEGACY_UNVERSIONED = f"{FILES_URL_BASE}/{STRATEGY_CORE_FILENAME}"
