"""Lovelace resource registration helpers (Keymaster-style)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.lovelace.const import (
    CONF_RESOURCE_TYPE_WS,
    DOMAIN as LL_DOMAIN,
)
from homeassistant.components.lovelace.resources import (
    ResourceStorageCollection,
    ResourceYAMLCollection,
)
from homeassistant.const import CONF_ID, CONF_URL
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    INTEGRATION_VERSION,
    STRATEGY_BOOT_PATH_UNVERSIONED,
    STRATEGY_LEGACY_UNVERSIONED,
    STRATEGY_PATH,
    STRATEGY_PATH_UNVERSIONED,
    STRATEGY_RESOURCE_TYPE,
    STRATEGY_SPINNER_PATH_UNVERSIONED,
)
from .lovelace_storage import (
    FLAIR_DASHBOARD_STORAGE,
    FLAIR_RESOURCE_STORAGE,
    _atomic_write_json,
    _load_json_storage,
    async_ensure_flair_lovelace_storage,
    repair_resource_storage_payload,
)

_LOGGER = logging.getLogger(__name__)

FLAIR_RESOURCE_ID = "flairzoningstrategyloader"


def get_lovelace_resources(
    hass: HomeAssistant,
) -> ResourceStorageCollection | ResourceYAMLCollection | None:
    """Return the Lovelace resource collection if available."""
    if lovelace_data := hass.data.get(LL_DOMAIN):
        return lovelace_data.resources
    return None


def _resource_url(data: dict[str, Any]) -> str:
    return str(data.get(CONF_URL) or "")


def _resource_type(data: dict[str, Any]) -> str:
    return str(
        data.get(CONF_RESOURCE_TYPE_WS)
        or data.get("type")
        or data.get("res_type")
        or ""
    )


def _is_strategy_resource_url(url: str) -> bool:
    """True for current or stale flair_zoning loader URLs."""
    if not url:
        return False
    base = url.split("?", 1)[0]
    return base in (
        STRATEGY_PATH_UNVERSIONED,
        STRATEGY_BOOT_PATH_UNVERSIONED,
        STRATEGY_LEGACY_UNVERSIONED,
    )


def _is_legacy_resource_url(url: str) -> bool:
    if not url:
        return False
    base = url.split("?", 1)[0]
    return base in (STRATEGY_SPINNER_PATH_UNVERSIONED, STRATEGY_BOOT_PATH_UNVERSIONED)


def _strategy_resource_entry(resource_id: str | None = None) -> dict[str, str]:
    entry: dict[str, str] = {
        CONF_URL: STRATEGY_PATH,
        CONF_RESOURCE_TYPE_WS: STRATEGY_RESOURCE_TYPE,
    }
    if resource_id:
        entry[CONF_ID] = resource_id
    return entry


def _persist_lovelace_resource_storage(hass: HomeAssistant) -> bool:
    """Write the strategy loader resource directly to .storage (survives HA memory)."""
    path = Path(hass.config.path(f".storage/{FLAIR_RESOURCE_STORAGE}"))
    if not path.is_file():
        _LOGGER.warning("Lovelace resource storage not found at %s", path)
        return False

    raw = _load_json_storage(path)
    if raw is None:
        _LOGGER.warning("Lovelace resource storage at %s is missing or invalid", path)
        return False

    fixed, changed = repair_resource_storage_payload(raw)
    if not changed:
        return True

    try:
        _atomic_write_json(path, fixed)
    except OSError as err:
        _LOGGER.warning("Could not write %s: %s", path, err)
        return False

    _LOGGER.warning(
        "Persisted Flair Zoning loader resource v%s as %s at front of lovelace_resources",
        INTEGRATION_VERSION,
        STRATEGY_PATH,
    )
    return True


async def async_ensure_flair_dashboard_resources(hass: HomeAssistant) -> None:
    """Remove dashboard-scoped loader duplicates; global resource is enough."""
    path = Path(hass.config.path(f".storage/{FLAIR_DASHBOARD_STORAGE}"))
    raw = _load_json_storage(path)
    if raw is None:
        return

    config = raw.setdefault("data", {}).setdefault("config", {})
    if not config.get("resources"):
        return

    config.pop("resources", None)
    try:
        _atomic_write_json(path, raw)
    except OSError as err:
        _LOGGER.warning("Could not write %s: %s", path, err)
        return
    _LOGGER.warning("Removed dashboard-scoped Flair Zoning resources")


async def async_register_strategy_resource(hass: HomeAssistant) -> None:
    """Register or update the Lovelace strategy loader when supported."""
    await async_ensure_flair_lovelace_storage(hass)
    _persist_lovelace_resource_storage(hass)

    resources = get_lovelace_resources(hass)
    if not resources:
        _LOGGER.warning(
            "Lovelace integration not available; persisted strategy loader to storage file."
        )
        await async_ensure_flair_dashboard_resources(hass)
        return

    if isinstance(resources, ResourceStorageCollection):
        await resources.async_load()
        resources.loaded = True

    if isinstance(resources, ResourceYAMLCollection):
        _LOGGER.warning(
            "YAML mode for resources; add %s manually if the dashboard strategy fails to load",
            STRATEGY_PATH,
        )
        await async_ensure_flair_dashboard_resources(hass)
        return

    items = list(resources.async_items())
    matches = [data for data in items if _is_strategy_resource_url(_resource_url(data))]
    legacy = [data for data in items if _is_legacy_resource_url(_resource_url(data))]

    for duplicate in legacy:
        try:
            await resources.async_delete_item(duplicate[CONF_ID])
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Could not remove legacy resource: %s", err)

    if not matches:
        data = await resources.async_create_item(_strategy_resource_entry())
        _LOGGER.warning(
            "Registered Flair Zoning loader %s (resource ID %s)",
            STRATEGY_PATH,
            data[CONF_ID],
        )
    else:
        primary = matches[0]
        current_url = _resource_url(primary)
        current_type = _resource_type(primary)
        if current_url != STRATEGY_PATH or current_type != STRATEGY_RESOURCE_TYPE:
            try:
                await resources.async_update_item(
                    primary[CONF_ID], _strategy_resource_entry()
                )
                _LOGGER.warning(
                    "Updated Flair Zoning loader: %s (%s) -> %s (%s)",
                    current_url,
                    current_type,
                    STRATEGY_PATH,
                    STRATEGY_RESOURCE_TYPE,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Could not update loader resource: %s", err)

        for duplicate in matches[1:]:
            try:
                await resources.async_delete_item(duplicate[CONF_ID])
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Could not remove duplicate loader: %s", err)

    hass.data.setdefault(DOMAIN, {})["resources"] = True
    _persist_lovelace_resource_storage(hass)
    await async_ensure_flair_dashboard_resources(hass)


async def async_cleanup_strategy_resource(
    hass: HomeAssistant, hass_data: dict[str, Any]
) -> None:
    """Remove the Lovelace strategy resource if we registered it."""
    resources = get_lovelace_resources(hass)
    if not resources or not hass_data.get("resources"):
        return

    if isinstance(resources, ResourceYAMLCollection):
        return

    to_delete = [
        data[CONF_ID]
        for data in resources.async_items()
        if _is_strategy_resource_url(_resource_url(data))
        or _is_legacy_resource_url(_resource_url(data))
    ]
    for resource_id in to_delete:
        await resources.async_delete_item(resource_id)
    hass_data["resources"] = False
