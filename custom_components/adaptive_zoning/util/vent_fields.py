"""Config-flow field keys for per-vent wiring steps."""

from __future__ import annotations

from typing import Any

MAX_VENTS_PER_ROOM = 8

VENT_FIELD_NAME = "Name"
VENT_FIELD_ENTITY = "Vent entity (required for Smart)"
VENT_FIELD_TYPE = "Zoning type (optional)"
VENT_FIELD_ENTITY_LEGACY_LABEL = "Flair vent entity"

LEGACY_SECTION_FIELD_NAME = "name"
LEGACY_SECTION_FIELD_ENTITY = "entity"
LEGACY_SECTION_FIELD_TYPE = "vent_zoning_type"


def vent_section_key(index: int) -> str:
    """Section id for one vent card in the config flow (Vent 1 … Vent 8)."""
    return f"Vent {index + 1}"


def legacy_vent_section_key(index: int) -> str:
    """Legacy section id from 0.2.29 in-progress flows (vent_1 … vent_8)."""
    return f"vent_{index + 1}"


def vent_name_key(index: int) -> str:
    """Legacy flat schema key for a vent name (0.2.28 in-progress flows)."""
    return f"Vent {index + 1} name"


def vent_entity_key(index: int) -> str:
    """Legacy flat schema key for a vent entity (0.2.28 in-progress flows)."""
    return f"Vent {index + 1} entity"


def vent_type_key(index: int) -> str:
    """Legacy flat schema key for vent zoning type (0.2.28 in-progress flows)."""
    return f"Vent {index + 1} zoning type (optional)"


def legacy_vent_name_key(index: int) -> str:
    """Legacy machine key for in-progress config flows."""
    return f"vent_{index}_name"


def legacy_vent_entity_key(index: int) -> str:
    """Legacy machine key for in-progress config flows."""
    return f"vent_{index}_entity"


def legacy_vent_type_key(index: int) -> str:
    """Legacy machine key for in-progress config flows."""
    return f"vent_{index}_type"


def vent_keys_for_index(index: int, *, include_type: bool = False) -> list[str]:
    """Return legacy flat field keys for one vent index."""
    keys = [vent_name_key(index), vent_entity_key(index)]
    if include_type:
        keys.append(vent_type_key(index))
    return keys


def legacy_vent_keys_for_index(index: int, *, include_type: bool = False) -> list[str]:
    """Return legacy vent_N_* field keys for one vent index."""
    keys = [legacy_vent_name_key(index), legacy_vent_entity_key(index)]
    if include_type:
        keys.append(legacy_vent_type_key(index))
    return keys


def vent_section_keys_for_index(index: int) -> list[str]:
    """Return current and legacy section keys for one vent index."""
    return [vent_section_key(index), legacy_vent_section_key(index)]


def _normalize_vent_block(block: dict[str, Any]) -> dict[str, Any]:
    """Map current or legacy inner section keys to canonical field names."""
    normalized: dict[str, Any] = {}

    name = block.get(VENT_FIELD_NAME) or block.get(LEGACY_SECTION_FIELD_NAME)
    if name is not None and name != "":
        normalized[VENT_FIELD_NAME] = name

    entity = (
        block.get(VENT_FIELD_ENTITY)
        or block.get(VENT_FIELD_ENTITY_LEGACY_LABEL)
        or block.get(LEGACY_SECTION_FIELD_ENTITY)
    )
    if entity is not None and entity != "":
        normalized[VENT_FIELD_ENTITY] = entity

    vent_type = block.get(VENT_FIELD_TYPE) or block.get(LEGACY_SECTION_FIELD_TYPE)
    if vent_type is not None and vent_type != "":
        normalized[VENT_FIELD_TYPE] = vent_type

    return normalized


def read_vent_section(user_input: dict[str, Any], index: int) -> dict[str, Any]:
    """Read one vent's fields from a section dict or legacy flat keys."""
    for section_key in vent_section_keys_for_index(index):
        block = user_input.get(section_key)
        if isinstance(block, dict):
            return _normalize_vent_block(block)

    synthesized: dict[str, Any] = {}
    name = user_input.get(vent_name_key(index)) or user_input.get(
        legacy_vent_name_key(index)
    )
    if name is not None and name != "":
        synthesized[VENT_FIELD_NAME] = name

    entity = user_input.get(vent_entity_key(index)) or user_input.get(
        legacy_vent_entity_key(index)
    )
    if entity is not None and entity != "":
        synthesized[VENT_FIELD_ENTITY] = entity

    vent_type = user_input.get(vent_type_key(index)) or user_input.get(
        legacy_vent_type_key(index)
    )
    if vent_type is not None and vent_type != "":
        synthesized[VENT_FIELD_TYPE] = vent_type

    return synthesized


def read_vent_name(user_input: dict[str, Any], index: int) -> Any:
    """Read vent name from section or legacy form keys."""
    return read_vent_section(user_input, index).get(VENT_FIELD_NAME)


def read_vent_entity(user_input: dict[str, Any], index: int) -> Any:
    """Read vent entity from section or legacy form keys."""
    return read_vent_section(user_input, index).get(VENT_FIELD_ENTITY)


def read_vent_type(user_input: dict[str, Any], index: int) -> Any:
    """Read vent zoning type from section or legacy form keys."""
    return read_vent_section(user_input, index).get(VENT_FIELD_TYPE)


def vent_section_keys_from_count(vent_count: int) -> list[str]:
    """Return section keys for vents 1..vent_count."""
    return [vent_section_key(index) for index in range(vent_count)]
