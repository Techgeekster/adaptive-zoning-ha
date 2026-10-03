"""Validate and self-heal Flair Zoning Lovelace storage files."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.const import CONF_ID, CONF_URL
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    INTEGRATION_VERSION,
    STRATEGY_PATH,
    STRATEGY_RESOURCE_TYPE,
)

_LOGGER = logging.getLogger(__name__)

FLAIR_DASHBOARD_STORAGE = "lovelace.flair_zoning"
FLAIR_DASHBOARDS_INDEX = "lovelace_dashboards"
FLAIR_RESOURCE_STORAGE = "lovelace_resources"
FLAIR_DASHBOARD_ID = "flair_zoning"
FLAIR_DASHBOARD_URL_PATH = "flair-zoning"
CANONICAL_STRATEGY_TYPE = "custom:flair_zoning"
FLAIR_RESOURCE_TYPE_KEY = "type"


def _storage_path(hass: HomeAssistant, name: str) -> Path:
    return Path(hass.config.path(f".storage/{name}"))


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON atomically after round-trip validation."""
    text = json.dumps(payload, indent=2) + "\n"
    json.loads(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    json.loads(tmp.read_text(encoding="utf-8"))
    tmp.replace(path)


def _load_json_storage(path: Path) -> dict[str, Any] | None:
    """Return parsed storage JSON, or None when missing/empty/invalid."""
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as err:
        _LOGGER.warning("Could not read %s: %s", path, err)
        return None
    if not raw.strip():
        _LOGGER.warning("Storage file %s is empty", path)
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as err:
        _LOGGER.warning("Storage file %s is invalid JSON: %s", path, err)
        return None
    if not isinstance(parsed, dict):
        _LOGGER.warning("Storage file %s root is not an object", path)
        return None
    return parsed


def default_dashboard_storage() -> dict[str, Any]:
    """Canonical default for the Flair Zoning Lovelace dashboard."""
    return {
        "version": 1,
        "minor_version": 1,
        "key": FLAIR_DASHBOARD_STORAGE,
        "data": {
            "config": {
                "views": [
                    {
                        "title": "Flair Zoning",
                        "path": "0",
                        "strategy": {"type": CANONICAL_STRATEGY_TYPE},
                    }
                ]
            }
        },
    }


def _normalize_strategy_type(strategy_type: Any) -> str | None:
    if not isinstance(strategy_type, str):
        return None
    lowered = strategy_type.strip().lower()
    if lowered in {"custom:flair-zoning", "flair-zoning"}:
        return CANONICAL_STRATEGY_TYPE
    if lowered == "flair_zoning":
        return CANONICAL_STRATEGY_TYPE
    return None


def _repair_dashboard_payload(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Repair known-bad dashboard storage while preserving valid user layout."""
    changed = False
    data = raw.setdefault("data", {})
    if not isinstance(data, dict):
        data = {}
        raw["data"] = data
        changed = True

    config = data.setdefault("config", {})
    if not isinstance(config, dict):
        config = {}
        data["config"] = config
        changed = True

    if config.pop("resources", None) is not None:
        changed = True

    views = config.get("views")
    if not isinstance(views, list) or not views:
        config["views"] = default_dashboard_storage()["data"]["config"]["views"]
        return raw, True

    for view in views:
        if not isinstance(view, dict):
            continue
        strategy = view.get("strategy")
        if not isinstance(strategy, dict):
            continue
        current = strategy.get("type")
        normalized = _normalize_strategy_type(current)
        if normalized and current != normalized:
            strategy["type"] = normalized
            changed = True

    top_strategy = config.get("strategy")
    if isinstance(top_strategy, dict):
        current = top_strategy.get("type")
        normalized = _normalize_strategy_type(current)
        if normalized and current != normalized:
            top_strategy["type"] = normalized
            changed = True

    raw.setdefault("version", 1)
    raw.setdefault("minor_version", 1)
    raw["key"] = FLAIR_DASHBOARD_STORAGE
    return raw, changed


def _normalize_resource_item(item: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Fix common corruption patterns in lovelace_resources items."""
    changed = False
    url = str(item.get(CONF_URL) or "")
    if "flair_zoning_files" not in url:
        return item, False

    if "res_type" in item:
        item[FLAIR_RESOURCE_TYPE_KEY] = str(item.pop("res_type"))
        changed = True

    resource_type = str(item.get(FLAIR_RESOURCE_TYPE_KEY) or "")
    if resource_type != STRATEGY_RESOURCE_TYPE:
        item[FLAIR_RESOURCE_TYPE_KEY] = STRATEGY_RESOURCE_TYPE
        changed = True

    if url != STRATEGY_PATH:
        item[CONF_URL] = STRATEGY_PATH
        changed = True

    return item, changed


def repair_resource_storage_payload(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Ensure the Flair loader resource entry is valid and first."""
    items: list[dict[str, Any]] = list(raw.get("data", {}).get("items") or [])
    changed = False
    flair_items: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []

    for item in items:
        if not isinstance(item, dict):
            changed = True
            continue
        url = str(item.get(CONF_URL) or "")
        if "flair_zoning_files" in url:
            fixed, item_changed = _normalize_resource_item(dict(item))
            flair_items.append(fixed)
            changed = changed or item_changed
            continue
        kept.append(item)

    if not flair_items:
        flair_items.append(
            {
                CONF_ID: "flairzoningstrategyloader",
                CONF_URL: STRATEGY_PATH,
                FLAIR_RESOURCE_TYPE_KEY: STRATEGY_RESOURCE_TYPE,
            }
        )
        changed = True
    else:
        primary = flair_items[0]
        fixed, item_changed = _normalize_resource_item(primary)
        flair_items[0] = fixed
        changed = changed or item_changed or len(flair_items) > 1
        flair_items = [flair_items[0]]

    new_items = [*flair_items, *kept]
    if items != new_items:
        changed = True
    raw.setdefault("data", {})["items"] = new_items
    raw.setdefault("version", 1)
    raw.setdefault("minor_version", 1)
    raw["key"] = FLAIR_RESOURCE_STORAGE
    return raw, changed


def default_dashboard_index_entry() -> dict[str, Any]:
    return {
        "id": FLAIR_DASHBOARD_ID,
        "show_in_sidebar": True,
        "icon": "mdi:thermostat-cog",
        "title": "Flair Zoning",
        "require_admin": False,
        "mode": "storage",
        "url_path": FLAIR_DASHBOARD_URL_PATH,
    }


def repair_dashboard_index_payload(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Ensure the Flair Zoning dashboard is registered in lovelace_dashboards."""
    items: list[dict[str, Any]] = list(raw.get("data", {}).get("items") or [])
    changed = False
    found = False
    target = default_dashboard_index_entry()

    for item in items:
        if not isinstance(item, dict):
            changed = True
            continue
        item_id = str(item.get("id") or "")
        url_path = str(item.get("url_path") or "")
        if item_id == FLAIR_DASHBOARD_ID or url_path == FLAIR_DASHBOARD_URL_PATH:
            found = True
            for key, value in target.items():
                if item.get(key) != value:
                    item[key] = value
                    changed = True

    if not found:
        items.append(target)
        changed = True

    raw.setdefault("data", {})["items"] = items
    raw.setdefault("version", 1)
    raw.setdefault("minor_version", 1)
    raw["key"] = FLAIR_DASHBOARDS_INDEX
    return raw, changed


async def async_ensure_flair_lovelace_storage(hass: HomeAssistant) -> bool:
    """Create or repair Flair Zoning Lovelace storage files on startup."""
    repaired = False

    dash_path = _storage_path(hass, FLAIR_DASHBOARD_STORAGE)
    dash_raw = _load_json_storage(dash_path)
    if dash_raw is None:
        dash_raw = default_dashboard_storage()
        _atomic_write_json(dash_path, dash_raw)
        _LOGGER.warning(
            "Recreated missing/invalid %s with default strategy %s",
            dash_path.name,
            CANONICAL_STRATEGY_TYPE,
        )
        repaired = True
    else:
        fixed, changed = _repair_dashboard_payload(dash_raw)
        if changed:
            _atomic_write_json(dash_path, fixed)
            _LOGGER.warning(
                "Repaired %s (strategy normalized to %s)",
                dash_path.name,
                CANONICAL_STRATEGY_TYPE,
            )
            repaired = True

    index_path = _storage_path(hass, FLAIR_DASHBOARDS_INDEX)
    index_raw = _load_json_storage(index_path)
    if index_raw is not None:
        fixed, changed = repair_dashboard_index_payload(index_raw)
        if changed:
            _atomic_write_json(index_path, fixed)
            _LOGGER.warning(
                "Ensured Flair Zoning dashboard index entry in %s", index_path.name
            )
            repaired = True

    resource_path = _storage_path(hass, FLAIR_RESOURCE_STORAGE)
    resource_raw = _load_json_storage(resource_path)
    if resource_raw is not None:
        fixed, changed = repair_resource_storage_payload(resource_raw)
        if changed:
            _atomic_write_json(resource_path, fixed)
            _LOGGER.warning(
                "Repaired %s (loader v%s, type %s)",
                resource_path.name,
                INTEGRATION_VERSION,
                STRATEGY_RESOURCE_TYPE,
            )
            repaired = True

    return repaired
