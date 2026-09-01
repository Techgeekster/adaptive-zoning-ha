"""The Flair Vent Zoning integration."""

from __future__ import annotations

import importlib
import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, FILES_URL_BASE, INTEGRATION_NAME, INTEGRATION_VERSION, STRATEGY_PATH
from .coordinator import FlairZoningCoordinator
from .lovelace_generator import async_regenerate_lovelace
from .resources import (
    async_cleanup_strategy_resource,
    async_register_strategy_resource,
)
from .sensor import async_ensure_zone_status_entities
from .services import async_setup_services, async_unload_services
from . import services as services_module
from . import websocket_api as websocket_api_module

_LOGGER = logging.getLogger(__name__)
_FRONTEND_DIR = Path(__file__).parent / "frontend"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_PACKAGE_NAME = __name__.rsplit(".", 1)[-1]
if _PACKAGE_NAME != DOMAIN:
    _LOGGER.warning(
        "Integration package folder %r does not match DOMAIN %r; "
        "translations may not load — rename custom_components/%s to custom_components/%s",
        _PACKAGE_NAME,
        DOMAIN,
        _PACKAGE_NAME,
        DOMAIN,
    )

# Hub device must exist before zone entities attach via_device links.
PLATFORMS_HUB: list[Platform] = [Platform.BINARY_SENSOR]
PLATFORMS_ENTITIES: list[Platform] = [
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.CLIMATE,
]
PLATFORMS: list[Platform] = [*PLATFORMS_HUB, *PLATFORMS_ENTITIES]


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Expose strategy JS and auto-register Lovelace module resource."""
    hass.data.setdefault(DOMAIN, {"resources": False})
    await _async_register_frontend(hass)
    await async_register_strategy_resource(hass)
    _register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Flair Vent Zoning from a config entry."""
    _LOGGER.warning(
        "%s setup starting (entry=%s)",
        INTEGRATION_NAME,
        entry.entry_id,
    )
    hass.data.setdefault(DOMAIN, {"resources": False})
    await _async_register_frontend(hass)
    await async_register_strategy_resource(hass)

    # Integration reload keeps old modules in sys.modules — reload from disk
    # and re-bind the coordinator class so setup uses the new code.
    coordinator_cls = _reload_control_modules()

    coordinator = coordinator_cls(hass, entry)
    await coordinator.async_setup()
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await _register_services(hass)
    _register_websocket(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS_HUB)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS_ENTITIES)
    live_climates = [
        eid
        for eid in hass.states.async_entity_ids("climate")
        if eid.startswith("climate.adaptive_zoning")
    ]
    _LOGGER.warning(
        "%s v%s live room climate entities: %s",
        INTEGRATION_NAME,
        INTEGRATION_VERSION,
        live_climates,
    )
    await async_ensure_zone_status_entities(hass, entry, coordinator)
    try:
        from .threshold_entities import async_ensure_inactive_threshold_entities

        await async_ensure_inactive_threshold_entities(hass, entry, coordinator)
    except Exception as err:  # noqa: BLE001 — never fail setup on late entity ensure
        _LOGGER.warning("Could not ensure inactive threshold entities: %s", err)
    try:
        await async_regenerate_lovelace(coordinator)
    except OSError as err:
        _LOGGER.warning("Could not regenerate Lovelace templates: %s", err)
    return True


def _reload_control_modules():
    """Reload package modules from disk; return current FlairZoningCoordinator class."""
    global FlairZoningCoordinator
    package = __name__
    # models.enums must reload before zone/room — otherwise zone reload fails
    # silently and storage hydration uses a stale RuntimeState class.
    module_suffixes = (
        "models.enums",
        "models.global_options",
        "models.zone_overrides",
        "models.schedule",
        "models.room_runtime",
        "models.room",
        "models.zone",
        "storage",
        "control.vent_override",
        "control.schedule_engine",
        "control.comfort",
        "control.eco_mode",
        "control.room_auto",
        "control.hvac_clash",
        "control.open_response",
        "control.pipeline",
        "control.thermostat_sync",
        "util.user_override",
        "entity_registry_fix",
        "lovelace_meta",
        "coordinator",
    )
    for suffix in module_suffixes:
        name = f"{package}.{suffix}"
        try:
            mod = importlib.import_module(name)
            importlib.reload(mod)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Could not reload %s: %s", name, err)
    from . import coordinator as coordinator_module

    FlairZoningCoordinator = coordinator_module.FlairZoningCoordinator
    return FlairZoningCoordinator


def _register_websocket(hass: HomeAssistant) -> None:
    """Reload websocket handlers from disk, then register them.

    Config-entry reload keeps the old Python module in memory, so a new
    command like delete_preset never appears until this reimport runs.
    """
    try:
        importlib.reload(websocket_api_module)
        websocket_api_module.async_register(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not reload/register Flair Zoning websocket API: %s", err)


async def _register_services(hass: HomeAssistant) -> None:
    """Reload services module and register handlers (safe on integration reload)."""
    try:
        importlib.reload(services_module)
        await services_module.async_setup_services(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not reload/register Flair Zoning services: %s", err)


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve frontend/ at /adaptive_zoning_files (strategy + schedule card)."""
    if not _FRONTEND_DIR.is_dir():
        _LOGGER.warning("Frontend directory missing at %s", _FRONTEND_DIR)
        return
    try:
        from homeassistant.components.http import StaticPathConfig

        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    FILES_URL_BASE,
                    str(_FRONTEND_DIR),
                    cache_headers=False,
                )
            ]
        )
    except Exception:  # noqa: BLE001 — fall back for older HA http APIs
        try:
            hass.http.async_register_static_path(
                FILES_URL_BASE, str(_FRONTEND_DIR), cache_headers=False
            )
        except Exception as err:  # noqa: BLE001
            if hass.data.get(f"{DOMAIN}_frontend_registered"):
                _LOGGER.warning(
                    "Frontend static path re-register skipped (%s); keeping prior route",
                    err,
                )
                return
            _LOGGER.warning("Could not register frontend static path: %s", err)
            return
    hass.data[f"{DOMAIN}_frontend_registered"] = True
    _LOGGER.warning("Serving Flair Zoning frontend at %s", STRATEGY_PATH)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: FlairZoningCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown()
        await async_unload_services(hass)
        remaining = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.entry_id != entry.entry_id
        ]
        if not remaining:
            await async_cleanup_strategy_resource(
                hass, hass.data.get(DOMAIN, {})
            )
    return unload_ok
