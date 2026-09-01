"""Temperature unit conversion helpers (FR-030a)."""

from __future__ import annotations

from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter


def normalize_temperature(
    value: float,
    from_unit: str,
    to_unit: str,
) -> float:
    """Convert a temperature reading to the integration's configured unit."""
    source = integration_temperature_unit(from_unit)
    target = integration_temperature_unit(to_unit)
    if source == target:
        return value
    return TemperatureConverter.convert(value, source, target)


def integration_temperature_unit(unit: str) -> str:
    """Return a Home Assistant temperature unit constant."""
    if unit.upper() == "C":
        return UnitOfTemperature.CELSIUS
    return UnitOfTemperature.FAHRENHEIT


def format_comfort_temperature(value: float, unit: str) -> str:
    """Format a comfort target for display in config-flow labels."""
    symbol = "°C" if unit.upper() == "C" else "°F"
    if float(value).is_integer():
        return f"{int(value)}{symbol}"
    return f"{value:g}{symbol}"
