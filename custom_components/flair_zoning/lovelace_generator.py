"""Generate Lovelace YAML fragments for Flair Zoning dashboards."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .const import DOMAIN
from .lovelace_meta import (
    build_lovelace_config,
    resolve_by_friendly_name,
    room_entity_groups,
    zone_entity_groups,
)
from .util.slug import make_entity_slug

if TYPE_CHECKING:
    from .coordinator import FlairZoningCoordinator
    from .storage import FlairZoningConfig

_LOGGER = logging.getLogger(__name__)

LOVELACE_DIR = Path(__file__).parent / "lovelace"


def _yaml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _meta_from_config(config: FlairZoningConfig) -> dict[str, Any]:
    return build_lovelace_config(
        entry_id="",
        global_options=config.global_options,
        zones=config.zones,
        rooms=config.rooms,
    )


def _room_options(config: FlairZoningConfig) -> list[dict[str, Any]]:
    return [
        {
            "room_id": room.room_id,
            "name": room.name,
            "slug": make_entity_slug(room.name),
            "zone_id": room.zone_id,
            "sort_index": getattr(room, "sort_index", 0),
        }
        for room in sorted(config.rooms.values(), key=lambda r: r.name.lower())
    ]


def _zone_options(config: FlairZoningConfig) -> list[dict[str, Any]]:
    return [
        {
            "zone_id": zone.zone_id,
            "name": zone.name,
            "slug": make_entity_slug(zone.name),
        }
        for zone in sorted(config.zones.values(), key=lambda z: z.name.lower())
    ]


def scheduling_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build the Scheduling view with the custom schedule card (FR-040e)."""
    return {
        "title": "Scheduling",
        "path": "scheduling",
        "cards": [
            {
                "type": "custom:flair-zoning-schedule-card",
                "title": "Schedule",
                "rooms": _room_options(config),
                "zones": _zone_options(config),
            }
        ],
    }


def home_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build the Home view — zone columns and room drag-order only (FR-040)."""
    return {
        "title": "Home",
        "path": "home",
        "cards": [
            {
                "type": "custom:flair-zoning-home-card",
                "zones": _zone_options(config),
                "rooms": _room_options(config),
                "navigation_mode": "internal",
            }
        ],
    }


def app_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build the full app shell (home + room + schedule + settings navigation)."""
    return {
        "title": "Flair Zoning",
        "path": "flair-zoning",
        "cards": [
            {
                "type": "custom:flair-zoning-app-card",
                "zones": _zone_options(config),
                "rooms": _room_options(config),
            }
        ],
    }


def overview_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build Overview view."""
    zone_lines = (
        "\n".join(
            f"- **{_yaml_escape(z.name)}**"
            for z in sorted(config.zones.values(), key=lambda z: z.name.lower())
        )
        or "_No zones yet_"
    )
    room_lines = (
        "\n".join(
            f"- **{_yaml_escape(r.name)}**"
            for r in sorted(config.rooms.values(), key=lambda r: r.name.lower())
        )
        or "_No rooms yet_"
    )
    return {
        "title": "Overview",
        "path": "overview",
        "cards": [
            {
                "type": "markdown",
                "content": (
                    "## Flair Zoning\n\n"
                    "### Zones\n"
                    f"{zone_lines}\n\n"
                    "### Rooms\n"
                    f"{room_lines}"
                ),
            },
            {
                "type": "entities",
                "title": "Structure",
                "entities": ["binary_sensor.flair_zoning_structure_manual_ok"],
            },
        ],
    }


def zones_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build Zones view (all zones)."""
    cards: list[dict[str, Any]] = []
    for zone in sorted(config.zones.values(), key=lambda z: z.name.lower()):
        groups = zone_entity_groups(zone)
        cards.append(
            {
                "type": "entities",
                "title": f"{zone.name} — mode & status",
                "entities": groups["status"],
            }
        )
        cards.append(
            {
                "type": "entities",
                "title": f"{zone.name} — overrides",
                "entities": groups["controls"],
            }
        )
    return {"title": "Zones", "path": "zones", "cards": cards}


def rooms_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build Rooms view (all rooms)."""
    cards: list[dict[str, Any]] = []
    for room in sorted(config.rooms.values(), key=lambda r: r.name.lower()):
        groups = room_entity_groups(room)
        cards.append(
            {
                "type": "entities",
                "title": f"{room.name} — status",
                "entities": groups["status"],
            }
        )
        cards.append(
            {
                "type": "entities",
                "title": f"{room.name} — comfort",
                "entities": groups["comfort"],
            }
        )
    return {"title": "Rooms", "path": "rooms", "cards": cards}


def charting_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build Charts view."""
    from .device_registry import zone_runtime_unique_id
    from .control.runtime_tracker import RUNTIME_SENSOR_MODES

    runtime_entities = [
        _eid("sensor", zone_runtime_unique_id(zone, mode))
        for zone in sorted(config.zones.values(), key=lambda z: z.name.lower())
        for mode in RUNTIME_SENSOR_MODES
    ]
    cards: list[dict[str, Any]] = [
        {
            "type": "markdown",
            "content": ("## HVAC runtime\n\nCumulative runtime hours per zone."),
        }
    ]
    if runtime_entities:
        cards.append(
            {
                "type": "history-graph",
                "title": "Zone runtime totals (hours)",
                "hours_to_show": 168,
                "entities": runtime_entities,
            }
        )
    return {"title": "Charts", "path": "charts", "cards": cards}


def _eid(domain: str, object_id: str) -> str:
    return f"{domain}.{object_id}"


def global_settings_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build global-only settings (FR-040f) — no zone/room clutter."""
    return {
        "title": "Global Settings",
        "path": "global-settings",
        "cards": [
            {
                "type": "markdown",
                "content": (
                    "## Global settings\n\n"
                    "Integration-wide defaults below. Zone/room create, rename, delete, "
                    "and entity linking stay in "
                    "**Settings → Devices & services → Flair Zoning → Configure**."
                ),
            },
            {
                "type": "custom:flair-zoning-global-settings-card",
                "title": "Global options",
            },
            {
                "type": "entities",
                "title": "Safety",
                "entities": ["binary_sensor.flair_zoning_structure_manual_ok"],
            },
        ],
    }


def settings_view_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Build full Settings view: global + every zone + every room (FR-040)."""
    cards: list[dict[str, Any]] = list(global_settings_view_config(config)["cards"])
    for zone in sorted(config.zones.values(), key=lambda z: z.name.lower()):
        groups = zone_entity_groups(zone)
        cards.append(
            {
                "type": "entities",
                "title": f"{zone.name} — settings",
                "entities": groups["status"] + groups["controls"] + groups["safety"],
            }
        )
    for room in sorted(config.rooms.values(), key=lambda r: r.name.lower()):
        groups = room_entity_groups(room)
        cards.append(
            {
                "type": "entities",
                "title": f"{room.name} — settings",
                "entities": groups["status"] + groups["comfort"] + groups["controls"],
            }
        )
    return {"title": "Settings", "path": "settings", "cards": cards}


def zone_view_config(
    config: FlairZoningConfig,
    zone_id: str | None = None,
    *,
    zone_name: str | None = None,
) -> dict[str, Any]:
    """Build a single-zone view (zone only — no rooms)."""
    zone = None
    if zone_name is not None:
        meta = _meta_from_config(config)
        resolved = resolve_by_friendly_name(meta["zones"], zone_name, kind="zone")
        if "error" in resolved:
            return {
                "title": "Zone",
                "path": "zone",
                "cards": [{"type": "markdown", "content": resolved["error"]}],
            }
        zone = config.zones[resolved["item"]["zone_id"]]
    elif zone_id is not None:
        zone = config.zones.get(zone_id)
        if zone is None:
            return {
                "title": "Zone",
                "path": "zone",
                "cards": [{"type": "markdown", "content": f"Unknown zone `{zone_id}`"}],
            }
    else:
        return {
            "title": "Zone",
            "path": "zone",
            "cards": [
                {
                    "type": "markdown",
                    "content": (
                        "Specify a zone by friendly name in the Lovelace strategy "
                        "(`zone: Main Floor`)."
                    ),
                }
            ],
        }
    groups = zone_entity_groups(zone)
    return {
        "title": zone.name,
        "path": "zone",
        "cards": [
            {
                "type": "entities",
                "title": f"{zone.name} — mode & status",
                "entities": groups["status"],
            },
            {
                "type": "entities",
                "title": f"{zone.name} — overrides",
                "entities": groups["controls"],
            },
            {
                "type": "entities",
                "title": f"{zone.name} — safety",
                "entities": groups["safety"],
            },
        ],
    }


def room_view_config(
    config: FlairZoningConfig,
    room_id: str | None = None,
    *,
    room_name: str | None = None,
) -> dict[str, Any]:
    """Build a single-room view (requested room only)."""
    room = None
    if room_name is not None:
        meta = _meta_from_config(config)
        resolved = resolve_by_friendly_name(meta["rooms"], room_name, kind="room")
        if "error" in resolved:
            return {
                "title": "Room",
                "path": "room",
                "cards": [{"type": "markdown", "content": resolved["error"]}],
            }
        room = config.rooms[resolved["item"]["room_id"]]
    elif room_id is not None:
        room = config.rooms.get(room_id)
        if room is None:
            return {
                "title": "Room",
                "path": "room",
                "cards": [{"type": "markdown", "content": f"Unknown room `{room_id}`"}],
            }
    else:
        return {
            "title": "Room",
            "path": "room",
            "cards": [
                {
                    "type": "markdown",
                    "content": (
                        "Specify a room by friendly name in the Lovelace strategy "
                        "(`room: Office`)."
                    ),
                }
            ],
        }
    groups = room_entity_groups(room)
    schedule_note = (
        f"Linked schedule id: `{room.schedule_id}`."
        if room.schedule_id
        else "No schedule linked yet."
    )
    return {
        "title": room.name,
        "path": "room",
        "cards": [
            {
                "type": "entities",
                "title": f"{room.name} — status",
                "entities": groups["status"],
            },
            {
                "type": "entities",
                "title": f"{room.name} — comfort",
                "entities": groups["comfort"],
            },
            {
                "type": "entities",
                "title": f"{room.name} — controls",
                "entities": groups["controls"],
            },
            {
                "type": "entities",
                "title": f"{room.name} — vents",
                "entities": groups["vents"],
            },
            {
                "type": "entities",
                "title": f"{room.name} — openings",
                "entities": groups["openings"],
            },
            {
                "type": "markdown",
                "content": f"### {room.name} schedule\n\n{schedule_note}",
            },
        ],
    }


def full_dashboard_config(config: FlairZoningConfig) -> dict[str, Any]:
    """Full dashboard with all views (for YAML cherry-pick)."""
    return {
        "title": "Flair Zoning",
        "views": [
            home_view_config(config),
            overview_view_config(config),
            zones_view_config(config),
            rooms_view_config(config),
            scheduling_view_config(config),
            charting_view_config(config),
            settings_view_config(config),
        ],
    }


def _dump_entities_card(card: dict[str, Any], indent: int) -> list[str]:
    pad = " " * indent
    lines = [
        f"{pad}- type: {_yaml_escape(card['type'])}",
    ]
    if card["type"] == "markdown":
        content = str(card.get("content", "")).replace("\n", "\\n")
        lines.append(f'{pad}  content: "{_yaml_escape(content)}"')
        return lines
    if card["type"] in (
        "custom:flair-zoning-schedule-card",
        "custom:flair-zoning-home-card",
        "custom:flair-zoning-app-card",
    ):
        if card.get("title"):
            lines.append(f'{pad}  title: "{_yaml_escape(str(card["title"]))}"')
        for list_key in ("rooms", "zones"):
            if list_key not in card:
                continue
            lines.append(f"{pad}  {list_key}:")
            items = card.get(list_key) or []
            if not items:
                lines.append(f"{pad}    []")
                continue
            for item in items:
                if list_key == "rooms":
                    lines.append(
                        f'{pad}    - room_id: "{_yaml_escape(item["room_id"])}"'
                    )
                    lines.append(f'{pad}      name: "{_yaml_escape(item["name"])}"')
                    lines.append(
                        f'{pad}      zone_id: "{_yaml_escape(item["zone_id"])}"'
                    )
                    if "sort_index" in item:
                        lines.append(
                            f"{pad}      sort_index: {int(item['sort_index'])}"
                        )
                else:
                    lines.append(
                        f'{pad}    - zone_id: "{_yaml_escape(item["zone_id"])}"'
                    )
                    lines.append(f'{pad}      name: "{_yaml_escape(item["name"])}"')
        if card["type"] == "custom:flair-zoning-home-card" and card.get(
            "navigation_mode"
        ):
            lines.append(
                f'{pad}  navigation_mode: "{_yaml_escape(str(card["navigation_mode"]))}"'
            )
        return lines
    if card.get("title"):
        lines.append(f'{pad}  title: "{_yaml_escape(str(card["title"]))}"')
    if card["type"] == "custom:flair-zoning-global-settings-card":
        return lines
    if "entities" in card:
        lines.append(f"{pad}  entities:")
        for ent in card["entities"]:
            lines.append(f'{pad}    - "{_yaml_escape(str(ent))}"')
        if card["type"] == "history-graph" and "hours_to_show" in card:
            lines.append(f"{pad}  hours_to_show: {int(card['hours_to_show'])}")
    return lines


def _dump_view_yaml(view: dict[str, Any]) -> str:
    lines = [
        f'title: "{_yaml_escape(str(view["title"]))}"',
        f'path: "{_yaml_escape(str(view["path"]))}"',
        "cards:",
    ]
    for card in view.get("cards") or []:
        lines.extend(_dump_entities_card(card, 2))
    lines.append("")
    lines.append(f"# Generated by {DOMAIN} lovelace_generator")
    lines.append("")
    return "\n".join(lines)


def _dump_full_yaml(dashboard: dict[str, Any]) -> str:
    lines = [
        f'title: "{_yaml_escape(str(dashboard["title"]))}"',
        "views:",
    ]
    for view in dashboard.get("views") or []:
        lines.append(f'  - title: "{_yaml_escape(str(view["title"]))}"')
        lines.append(f'    path: "{_yaml_escape(str(view["path"]))}"')
        lines.append("    cards:")
        for card in view.get("cards") or []:
            lines.extend(_dump_entities_card(card, 6))
    lines.append("")
    lines.append(f"# Generated by {DOMAIN} lovelace_generator")
    lines.append("")
    return "\n".join(lines)


def write_template(
    name: str, view_or_dashboard: dict[str, Any], *, full: bool = False
) -> Path:
    """Write one template file under lovelace/."""
    LOVELACE_DIR.mkdir(parents=True, exist_ok=True)
    path = LOVELACE_DIR / f"{name}.yaml"
    text = (
        _dump_full_yaml(view_or_dashboard)
        if full
        else _dump_view_yaml(view_or_dashboard)
    )
    path.write_text(text, encoding="utf-8")
    _LOGGER.debug("Wrote Lovelace template %s", path)
    return path


def write_all_templates(config: FlairZoningConfig) -> list[Path]:
    """Write full + per-template YAML fragments from Store."""
    paths = [
        write_template("full", full_dashboard_config(config), full=True),
        write_template("app", app_view_config(config)),
        write_template("home", home_view_config(config)),
        write_template("overview", overview_view_config(config)),
        write_template("scheduling", scheduling_view_config(config)),
        write_template("global_settings", global_settings_view_config(config)),
        write_template("settings", settings_view_config(config)),
        write_template("charting", charting_view_config(config)),
        write_template("zones", zones_view_config(config)),
        write_template("rooms", rooms_view_config(config)),
        # Stable room/zone templates require a friendly-name selector at strategy time.
        write_template("zone", zone_view_config(config)),
        write_template("room", room_view_config(config)),
    ]
    for zone_id in config.zones:
        paths.append(
            write_template(f"zone_{zone_id[:8]}", zone_view_config(config, zone_id))
        )
    for room_id in config.rooms:
        paths.append(
            write_template(f"room_{room_id[:8]}", room_view_config(config, room_id))
        )
    return paths


def write_scheduling_yaml(
    config: FlairZoningConfig, target: Path | None = None
) -> Path:
    """Write ``lovelace/scheduling.yaml`` from Store configuration."""
    LOVELACE_DIR.mkdir(parents=True, exist_ok=True)
    path = target or (LOVELACE_DIR / "scheduling.yaml")
    path.write_text(_dump_view_yaml(scheduling_view_config(config)), encoding="utf-8")
    return path


async def async_regenerate_lovelace(coordinator: FlairZoningCoordinator) -> Path:
    """Regenerate generated Lovelace templates from the live Store."""
    paths = write_all_templates(coordinator.config)
    return paths[0]


def scheduling_yaml_path() -> Path:
    """Return the path to the generated scheduling template."""
    return LOVELACE_DIR / "scheduling.yaml"
