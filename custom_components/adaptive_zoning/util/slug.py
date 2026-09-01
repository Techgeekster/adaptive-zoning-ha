"""Slug helpers for entity naming (FR-044)."""

from __future__ import annotations

from slugify import slugify


def make_entity_slug(name: str) -> str:
    """Build an entity slug from a user-provided zone or area name."""
    slug = slugify(name, separator="_")
    return slug or "unnamed"
