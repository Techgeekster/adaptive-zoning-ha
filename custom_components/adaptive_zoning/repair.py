"""Repair issues for adaptive zoning prerequisites (optional Flair integration checks)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import FlairZoningCoordinator

ISSUE_FLAIR_NOT_MANUAL = "flair_not_manual"


def manual_mode_issue_id(entry: ConfigEntry) -> str:
    """Return the repair issue id for Flair Manual mode precondition."""
    return f"{ISSUE_FLAIR_NOT_MANUAL}_{entry.entry_id}"


@callback
def async_update_repairs(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: FlairZoningCoordinator,
) -> None:
    """Create or clear repair issues for optional Flair Manual mode.

    Adaptive Zoning works with any generic vent/thermostat entities.
    If Flair integration is configured, warn if it's not in Manual mode.
    """
    flair_loaded = _flair_integration_loaded(hass)
    manual_issue_id = manual_mode_issue_id(entry)
    manual_ok = coordinator.manual_mode_ok
    last_manual_ok = coordinator._last_manual_mode_ok

    if flair_loaded:
        # Flair is configured — check Manual mode to prevent dual control
        if manual_ok:
            ir.async_delete_issue(hass, DOMAIN, manual_issue_id)
        elif last_manual_ok is not False:
            ir.async_delete_issue(hass, DOMAIN, manual_issue_id)
            ir.async_create_issue(
                hass,
                DOMAIN,
                manual_issue_id,
                is_fixable=False,
                is_persistent=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_FLAIR_NOT_MANUAL,
                translation_placeholders={"entry_title": entry.title},
            )
    else:
        # Flair not configured — no Manual mode check needed
        ir.async_delete_issue(hass, DOMAIN, manual_issue_id)

    coordinator._last_manual_mode_ok = manual_ok


def _flair_integration_loaded(hass: HomeAssistant) -> bool:
    """Return True when at least one Flair config entry is loaded."""
    return any(
        entry.domain == "flair" and entry.state == ConfigEntryState.LOADED
        for entry in hass.config_entries.async_entries()
    )
