# HubSpot enrichment tracker

A password-protected dashboard showing whether the daily HubSpot contact
enrichment task is running, and how many new contacts it has enriched.

Every day at 07:00 UTC, a GitHub Action:

1. reads new contacts and their "Auto-enrichment" notes from HubSpot (read-only),
2. counts them per day: enriched, no details found, waiting, missed, property leads,
3. builds a page from those counts (no names or emails), encrypts it with a
   password using [StatiCrypt](https://github.com/robinmoisson/staticrypt),
   and publishes it to GitHub Pages.

No data is stored in this repo. Each run rebuilds the counts from HubSpot.

## Secrets (Settings → Secrets and variables → Actions)

| Secret | What it is |
|---|---|
| `HUBSPOT_TOKEN` | HubSpot private app token with **read-only** scope `crm.objects.contacts.read` |
| `DASHBOARD_PASSWORD` | Password for the dashboard page |

## Update now

Actions tab → "Update dashboard" → Run workflow, or `gh workflow run dashboard.yml`.
