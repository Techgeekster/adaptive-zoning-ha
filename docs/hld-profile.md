# HLD profile: adaptive-zoning-ha (Flair Zoning)

The shared HLD skills (`hld`, `hld-reuse-plan`, `hld-data-security`, `hld-api-contract`, `hld-test-plan`, `hld-outside-app`, `hld-pr-slicing`) read this file for where this repo keeps things. Paths are relative to the repo root and exist on `main`.

## Basics
- Integration branch: `main`. PRs target `main`.
- Stack: Home Assistant custom integration (Python, domain `flair_zoning`) in `custom_components/flair_zoning/`. Vanilla JS Lovelace custom cards in `custom_components/flair_zoning/frontend/`. Dashboard YAML in `custom_components/flair_zoning/lovelace/`, plus generators (`lovelace_generator.py`, `lovelace_storage.py`). Built on the base Flair integration.
- Instructions: `AGENTS.md` (root).
- Owner for decisions: Tia.

## UI building blocks (hld-reuse-plan)
- Shared component library: none as a package. The shared pieces are `custom_components/flair_zoning/frontend/flair-zoning-ui-helpers.js` (the `window.FlairZoningUi` helpers: CSS builders, field and select styles, card registration) and the custom elements defined there and in `flair_zoning.js` (for example `flair-zoning-inherit-number`) and `flair-zoning-vent-control.js`.
- One-home rules: none written down yet. A repeated helper belongs in `flair-zoning-ui-helpers.js`, not copied into each card.
- Style tokens: Home Assistant theme CSS variables (`--primary-color`, `--card-background-color`, …); no own token file.
- Icons: Material Design Icons (`mdi:*`) through Home Assistant.
- Where hand-rolled UI hides: the larger card files `frontend/flair-zoning-{app,compact-settings,global-settings,home,room,schedule}-card.js` (500 to 1,700 lines each; look for repeated CSS and markup) and the dashboards in `lovelace/*.yaml`. All under `custom_components/flair_zoning/`.
- Rules:
  - Cards are generic, never tied to one house: no built-in room names or entity ids.
  - Entity and helper prefixes are `flair_zoning_`, never bare `flair_`.

## Shared code
- `custom_components/flair_zoning/util/`: temperature, slug, validation, sensors, labels and inheritance helpers.
- `custom_components/flair_zoning/models/`: dataclasses for rooms, zones, schedules, global options and enums.
- `custom_components/flair_zoning/const.py`: constants and keys.

## Data and security (hld-data-security)
- Storage: Home Assistant `Store` per config entry (`storage.py`, key `flair_zoning.{entry_id}`, `STORAGE_VERSION` in `const.py`, currently 1), plus config-entry options from `config_flow.py`. A schema change needs a `STORAGE_VERSION` bump and a migration path in `storage.py` (no migration code exists yet).
- Recorder history: `history_sync.py`, `chart_*.py`.
- Access model: Home Assistant users.
  - Websocket commands (`websocket_api.py`) are callable by any logged-in HA user unless decorated with `@websocket_api.require_admin`. Today only four are: get and save global options, and the room and zone save-sensors commands.
  - Services (`services.py`, `services.yaml`) can be called by any user or automation.
  - **Every HLD states which new commands need `require_admin`.**
- Safety-critical logic: `control/safety.py`, `control/fallback.py`, `control/hvac_clash.py`. Any change that can leave HVAC running or vents closed is a production risk for Tia.

## API surface (hld-api-contract)
- Kind: Home Assistant websocket commands (`websocket_api.py`, `WS_*` type constants), services (`services.py` + `services.yaml`), the entities the integration exposes (`climate.py`, `sensor.py`, `switch.py`, `number.py`, `select.py`, `button.py`, `binary_sensor.py`), and bus events (`events.py`).
- Validation: voluptuous schemas on each command and service; helpers in `util/validation.py`.
- Translations: `translations/en.json` (English only today).

## Tests (hld-test-plan)
- Unit: **none on `main`.** The root `README.md` mentions `requirements_test.txt` and `pytest tests`, but neither exists on `main`. Plan to add `pytest` + `pytest-homeassistant-custom-component`, with tests under `tests/`. Start with the pure logic in `control/` and `util/`.
- End-to-end: none. Manual checks run on Tia's Home Assistant.
- CI: **none yet.** Add a GitHub Actions workflow running the tests, `hassfest` and the HACS action.

## Outside the app (hld-outside-app)
- Surfaces:
  - HACS install (custom repository, `hacs.json`, minimum HA `2024.8.0`).
  - The frontend served at `/flair_zoning_files/…` and auto-registered as a Lovelace resource (`resources.py`). Users must hard-refresh after updates.
  - Generated dashboards.
  - Bus events that users' automations depend on. Renaming one breaks their automations.
- Environments: Tia's Home Assistant instance only.

## Release flow
- Each release commit bumps `version` in `custom_components/flair_zoning/manifest.json`, with a "Release Flair Zoning <version> …" message. HACS installs from the default branch; there are no git tags.

## Complexity (extra criteria for model routing)
- Changes control logic in `control/` (vent and HVAC behavior), the storage schema, or bus events, entity ids or service names that users' automations rely on.
