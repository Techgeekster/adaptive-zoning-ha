# Flair Zoning

User documentation lives next to the integration:

**[`custom_components/flair_zoning/README.md`](custom_components/flair_zoning/README.md)**

That file covers installation, zones/rooms, schedules, global settings, fallbacks, charts, Lovelace strategies (including `custom:flair_zoning` underscore naming), events, and troubleshooting.

## Quick install

1. Copy `custom_components/flair_zoning` into Home Assistant `config/custom_components/`.
2. Restart Home Assistant.
3. Add **Flair Zoning** under **Settings → Devices & services**.
4. Create a dashboard with:

```yaml
views:
  - title: Flair Zoning
    path: "0"
    strategy:
      type: custom:flair_zoning
```

Use **underscore** `flair_zoning`, not hyphen `flair-zoning`.
