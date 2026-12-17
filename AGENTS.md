# Flair Zoning (adaptive-zoning-ha)

Home Assistant custom integration (`custom_components/flair_zoning`, domain `flair_zoning`) that zones HVAC and Flair smart vents on top of the base Flair integration. Read `README.md` for behavior and setup. HLD work uses `docs/hld-profile.md`.

## Rules

- **Generic, never house-specific:** no built-in room names, entity ids or vent lists. Everything comes from the user's Home Assistant configuration.
- **Prefix:** entities, helpers and events created by this integration use `flair_zoning_`, never a bare `flair_` (that namespace belongs to the base Flair integration).
- **No HA automations or scripts:** the integration never creates them. Core zoning runs inside the integration.
- **Backward compatibility:** entity ids, service names, websocket command types and bus events are a public contract that users' automations rely on. Renaming or removing one needs a migration or deprecation note.
- **Storage changes:** bump `STORAGE_VERSION` (`const.py`) and add a migration in `storage.py` (none exists yet, so add the first one when the version goes up). Never break existing stored data.
- **Admin-only commands:** a websocket command that changes global settings or anything safety-related is decorated with `@websocket_api.require_admin`.
- **Safety first:** a change to `control/` must never leave HVAC running unattended or all vents closed. Keep the `safety.py` and `fallback.py` paths working.
- **Shared frontend helpers:** reusable frontend code (CSS builders, field styles, card registration) lives in `custom_components/flair_zoning/frontend/flair-zoning-ui-helpers.js`. Don't copy it into individual cards.
- **Releases:** each release bumps `version` in `manifest.json` and uses a commit message starting "Release Flair Zoning <version>".
- **Commit identity:** commit with your agent's assigned identity (see your instructions), never another agent's.
