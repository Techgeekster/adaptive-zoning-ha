# Contributing to Adaptive Zoning

Thank you for interest in contributing! This guide covers setup, code style, testing, and the PR process.

## Development Setup

### Prerequisites
- Python 3.11+
- Home Assistant (development instance recommended)
- Git

### Local Installation

1. **Clone the repo:**
   ```bash
   git clone https://github.com/Techgeekster/adaptive-zoning-ha.git
   cd adaptive-zoning-ha
   ```

2. **Link to your HA config:**
   ```bash
   mkdir -p ~/.homeassistant/custom_components
   ln -s $(pwd)/custom_components/adaptive_zoning ~/.homeassistant/custom_components/adaptive_zoning
   ```

3. **Restart Home Assistant** to pick up the development code

4. **Edit and test:** Changes to `.py` files will reload on HA restart or integration reload

### Frontend Development

Frontend code lives in `custom_components/adaptive_zoning/frontend/`.

To test UI changes:
1. Edit `.js` files in `frontend/`
2. Reload the Adaptive Zoning integration (or restart HA)
3. Hard-refresh the browser (`Ctrl+F5` or `Cmd+Shift+R`)
4. Check browser console for errors

## Code Style

### Python
- **Formatter:** [Black](https://github.com/psf/black) (line length: 88)
- **Linter:** [Ruff](https://github.com/astral-sh/ruff)
- **Type hints:** Required for public functions

Run before committing:
```bash
black custom_components/adaptive_zoning/
ruff check --fix custom_components/adaptive_zoning/
```

### Naming Conventions
- Integration domain: `adaptive_zoning`
- Entity prefixes: `adaptive_zoning_*`
- Internal variables: `snake_case`
- Classes: `PascalCase`
- Constants: `UPPER_CASE`

### Docstrings
- Use Google-style docstrings for public functions/classes
- One-liners for internal helpers
- Reference entity types (`climate.*`, `cover.*`, etc.) when describing scope

Example:
```python
def adjust_vent_position(vent_id: str, position: int) -> bool:
  """Adjust a cover entity's position.

  Args:
    vent_id: The cover entity_id (e.g., 'cover.main_vent').
    position: Target position (0-100).

  Returns:
    True if command succeeded, False otherwise.
  """
```

## Testing

### Manual Testing (Recommended)

1. **Add the integration** in your test HA instance via Settings
2. **Create test zones/rooms** with various entity types (Flair, generic covers, etc.)
3. **Test scenarios:**
   - Activate/deactivate rooms; confirm vent positions change
   - Adjust setpoints; confirm thermostat commands sent
   - Check schedule blocks trigger at expected times
   - Verify fallback behavior when entities offline
   - Test edge cases (no vents, no temp sensor, etc.)

4. **Check logs** for errors/warnings:
   - HA Settings → Developer Tools → Logs

### Automated Testing (Future)

Unit tests go in `tests/` (not yet set up; contributions welcome).

Run with `pytest`:
```bash
pytest tests/
```

## Making Changes

### Before You Start
- Open an issue describing the change (bug fix, feature, refactor)
- Discuss approach with maintainers
- Reference the issue in your PR

### During Development

1. **Create a branch:** `git checkout -b fix/issue-name` or `feature/feature-name`
2. **Make changes** following code style above
3. **Test thoroughly** (manual testing required; see above)
4. **Write clear commit messages:** "Brief summary of what changed and why"

### Before Submitting a PR

1. **Run formatters:**
   ```bash
   black custom_components/adaptive_zoning/
   ruff check --fix custom_components/adaptive_zoning/
   ```

2. **Verify manifest is valid:**
   ```bash
   python3 -c "import json; json.load(open('custom_components/adaptive_zoning/manifest.json'))"
   ```

3. **Check logs for warnings** during test HA restart

4. **Update README/ARCHITECTURE if needed** (feature changes, API changes, etc.)

## PR Process

1. **Push your branch** and open a PR against `main`
2. **CI runs automatically** (manifest validation, basic checks)
3. **Include:**
   - Reference to the issue (`Fixes #123`)
   - Brief description of changes
   - Test results (e.g., "Tested with Flair and generic cover entities")
4. **Wait for review** — maintainers will comment on code style, logic, or edge cases
5. **Iterate:** Address feedback and push updates; CI re-runs automatically
6. **Approval & merge:** Once approved, PR is merged to `main`

## Common Pitfalls

- **Hardcoding entity types:** Always accept generic `climate.*` / `cover.*` / `sensor.*` — don't assume Flair or other brands
- **Missing error handling:** Service calls can fail; always log and return gracefully
- **State assumptions:** Entity states can be `unavailable` or `unknown` — check before using
- **Timezone handling:** Use HA's timezone utilities (`dt_util`) for schedules
- **Frontend cache:** Always hard-refresh after frontend changes, or users see stale UI

## Questions?

- Check `ARCHITECTURE.md` for system design
- Read existing code in `control/`, `models/`, `coordinator.py`
- Open an issue if something is unclear

## License

By contributing, you agree your changes are licensed under the MIT License (see LICENSE file).
