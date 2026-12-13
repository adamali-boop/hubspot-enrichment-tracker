"""Count how many new HubSpot contacts the enrichment task has processed.

Reads (never writes) HubSpot: contacts created in the last DAYS days and the
"Auto-enrichment" notes attached to them. Writes aggregate counts only to
build/data.json, with no names, emails or other personal details.

Env:
  HUBSPOT_TOKEN  HubSpot private app token (read-only scopes)
  TRACK_FROM     ISO time the enrichment task started; older contacts are ignored
  DAYS           How many days of history to show (default 30)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = "https://api.hubapi.com"
TOKEN = os.environ.get("HUBSPOT_TOKEN", "")
DAYS = int(os.environ.get("DAYS", "30"))
TRACK_FROM = datetime.fromisoformat(
    os.environ.get("TRACK_FROM", "2026-12-13T14:30:00+00:00")
)
# The task looks back 3 hours each run, so a contact older than this with no
# note has been missed and will not be picked up later.
WINDOW = timedelta(hours=3)
LONDON = ZoneInfo("Europe/London")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(2 ** attempt)
                continue
            sys.exit(f"HubSpot {method} {path} failed: HTTP {e.code} {e.read()[:300]!r}")
    sys.exit(f"HubSpot {method} {path} kept failing")


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def chunks(items, n):
    for i in range(0, len(items), n):
        yield items[i : i + n]


def fetch_contacts(since):
    contacts, after = [], None
    while True:
        body = {
            "filterGroups": [{"filters": [{
                "propertyName": "createdate", "operator": "GTE",
                "value": str(int(since.timestamp() * 1000)),
            }]}],
            "properties": ["createdate"],
            "sorts": [{"propertyName": "createdate", "direction": "ASCENDING"}],
            "limit": 200,
        }
        if after:
            body["after"] = after
        res = call("POST", "/crm/v3/objects/contacts/search", body)
        for c in res["results"]:
            contacts.append({"id": c["id"], "created": parse_time(c["properties"]["createdate"])})
        after = res.get("paging", {}).get("next", {}).get("after")
        if not after:
            return contacts


def fetch_note_ids(contact_ids):
    links = {}
    for batch in chunks(contact_ids, 100):
        res = call("POST", "/crm/v4/associations/contacts/notes/batch/read",
                   {"inputs": [{"id": i} for i in batch]})
        for r in res.get("results", []):
            links[r["from"]["id"]] = [t["toObjectId"] for t in r.get("to", [])]
    return links


def fetch_notes(note_ids):
    notes = {}
    for batch in chunks(sorted(set(note_ids)), 100):
        res = call("POST", "/crm/v3/objects/notes/batch/read", {
            "properties": ["hs_note_body", "hs_createdate"],
            "inputs": [{"id": str(i)} for i in batch],
        })
        for n in res.get("results", []):
            body = re.sub(r"<[^>]+>", " ", n["properties"].get("hs_note_body") or "")
            notes[str(n["id"])] = {
                "body": re.sub(r"\s+", " ", body),
                "created": parse_time(n["properties"]["hs_createdate"]),
            }
    return notes


def classify(contact, notes, now):
    auto = [n for n in notes if "Auto-enrichment" in n["body"]]
    if auto:
        note = min(auto, key=lambda n: n["created"])
        body = note["body"]
        if "couldn't find any details" in body.lower() or "couldn’t find any details" in body.lower():
            status = "no_details"
        else:
            status = "enriched"
        prop = bool(re.search(r"Owns property:?\s*Yes", body, re.I))
        return status, prop, note["created"], len(auto)
    if now - contact["created"] < WINDOW:
        return "waiting", False, None, 0
    return "missed", False, None, 0


def main():
    if not TOKEN:
        sys.exit("HUBSPOT_TOKEN is not set")
    now = datetime.now(timezone.utc)
    since = max(TRACK_FROM, now - timedelta(days=DAYS))
    contacts = fetch_contacts(since)
    links = fetch_note_ids([c["id"] for c in contacts])
    notes = fetch_notes([i for ids in links.values() for i in ids])

    days = {}
    d = since.astimezone(LONDON).date()
    while d <= now.astimezone(LONDON).date():
        days[d.isoformat()] = {"date": d.isoformat(), "enriched": 0, "no_details": 0,
                               "waiting": 0, "missed": 0, "property": 0}
        d += timedelta(days=1)

    last_note, duplicates, minutes = None, 0, []
    for c in contacts:
        cn = [notes[str(i)] for i in links.get(c["id"], []) if str(i) in notes]
        status, prop, noted, count = classify(c, cn, now)
        day = days[c["created"].astimezone(LONDON).date().isoformat()]
        day[status] += 1
        day["property"] += prop
        duplicates += count > 1
        if noted:
            last_note = max(last_note or noted, noted)
            minutes.append((noted - c["created"]).total_seconds() / 60)

    totals = {k: sum(d[k] for d in days.values())
              for k in ("enriched", "no_details", "waiting", "missed", "property")}
    totals["contacts"] = len(contacts)
    minutes.sort()
    out = {
        "generated_at": now.isoformat(),
        "since": since.isoformat(),
        "last_note_at": last_note.isoformat() if last_note else None,
        "median_minutes_to_note": round(minutes[len(minutes) // 2]) if minutes else None,
        "duplicate_note_contacts": duplicates,
        "totals": totals,
        "days": list(days.values()),
    }
    os.makedirs("build", exist_ok=True)
    with open("build/data.json", "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(totals))


if __name__ == "__main__":
    main()
