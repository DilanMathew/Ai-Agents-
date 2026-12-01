"""Lead store for the NEXUS sales agent.

All state lives in data/crm.json (committed to git after every run), so each
daily session starts from what the previous one left.

CLI:
  python3 scripts/crm.py run                                    # record that a daily run started
  python3 scripts/crm.py summary
  python3 scripts/crm.py list [--status contacted,followup_1] [--today]
  python3 scripts/crm.py show <lead_id>
  python3 scripts/crm.py add <candidates.json> <id> [<id> ...]   # move picked candidates into the CRM
  python3 scripts/crm.py set <lead_id> key=value [key=value ...] # dotted keys ok: draft.subject=...
  python3 scripts/crm.py set-json <lead_id> <key> '<json>'       # e.g. call '{"when": "..."}'
  python3 scripts/crm.py log <lead_id> "<event text>"
  python3 scripts/crm.py due-followups                         # contacted leads with no reply past the wait
  python3 scripts/crm.py stale-drafts [--days 2]                # drafts the owner has not sent yet
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRM_PATH = ROOT / "data" / "crm.json"
SETTINGS_PATH = ROOT / "config" / "settings.json"
IST = timezone(timedelta(hours=5, minutes=30))

# Lifecycle. "drafted" = email sits in Gmail drafts waiting for the owner to press Send.
STATUSES = [
    "new",            # picked today, draft not created yet
    "no_email",       # no verified email; phone / WhatsApp only
    "drafted",        # first email drafted in Gmail, awaiting owner approval (send)
    "contacted",      # owner sent the first email
    "followup_1",     # first follow-up sent
    "followup_2",     # second follow-up sent (last one)
    "replied",        # lead replied; needs owner attention
    "call_requested", # lead wants a call, time not fixed yet
    "call_scheduled", # call on the calendar
    "won",
    "lost",
    "do_not_contact", # asked not to be contacted / bounced
]
OPEN_SEQUENCE = {"contacted", "followup_1", "followup_2"}


def today() -> str:
    return datetime.now(IST).date().isoformat()


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="minutes")


def load_settings() -> dict:
    return json.loads(SETTINGS_PATH.read_text())


def load() -> dict:
    if CRM_PATH.exists():
        return json.loads(CRM_PATH.read_text())
    return {"leads": {}, "searched": {}, "runs": []}


def save(crm: dict) -> None:
    CRM_PATH.parent.mkdir(parents=True, exist_ok=True)
    CRM_PATH.write_text(json.dumps(crm, indent=2, ensure_ascii=False) + "\n")


def log_event(lead: dict, text: str) -> None:
    lead.setdefault("history", []).append({"at": now_iso(), "event": text})


def _coerce(v: str):
    if v in ("null", "None", ""):
        return None
    if v in ("true", "false"):
        return v == "true"
    try:
        return int(v)
    except ValueError:
        return v


def set_path(obj: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    for p in parts[:-1]:
        obj = obj.setdefault(p, {})
    obj[parts[-1]] = value


def last_touch(lead: dict) -> str | None:
    return lead.get("last_followup_on") or lead.get("contacted_on")


def due_followups(crm: dict, settings: dict) -> list[dict]:
    wait = settings["followup_after_days"]
    out = []
    for lead in crm["leads"].values():
        if lead.get("status") not in OPEN_SEQUENCE:
            continue
        if lead.get("followups", 0) >= settings["max_followups"]:
            continue
        if lead.get("followup_draft_pending"):
            continue
        t = last_touch(lead)
        if t and date.fromisoformat(t[:10]) + timedelta(days=wait) <= date.fromisoformat(today()):
            out.append(lead)
    return out


def stale_drafts(crm: dict, days: int) -> list[dict]:
    cutoff = date.fromisoformat(today()) - timedelta(days=days)
    out = []
    for lead in crm["leads"].values():
        d = (lead.get("draft") or {}).get("created")
        pending = lead.get("status") == "drafted" or lead.get("followup_draft_pending")
        if pending and d and date.fromisoformat(d[:10]) <= cutoff:
            out.append(lead)
    return out


def brief(lead: dict) -> str:
    email = ", ".join(lead.get("emails") or []) or "-"
    return (f"{lead['id'][:14]:14}  {lead.get('priority','?'):6} {lead.get('score',0):3}  "
            f"{lead.get('status',''):14} T{lead.get('tier','?')} {lead['name'][:34]:34}  {email}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd, args = argv[0], argv[1:]
    crm = load()
    settings = load_settings()
    leads = crm["leads"]

    if cmd == "run":
        crm.setdefault("runs", []).append({"at": now_iso()})
        crm["runs"] = crm["runs"][-60:]
        save(crm)
    elif cmd == "summary":
        counts: dict[str, int] = {}
        for lead in leads.values():
            counts[lead.get("status", "?")] = counts.get(lead.get("status", "?"), 0) + 1
        print(json.dumps({"total": len(leads), "by_status": counts,
                          "due_followups": len(due_followups(crm, settings)),
                          "stale_drafts": len(stale_drafts(crm, 2))}, indent=2))
    elif cmd == "list":
        statuses = None
        if "--status" in args:
            statuses = set(args[args.index("--status") + 1].split(","))
        only_today = "--today" in args
        rows = [l for l in leads.values()
                if (not statuses or l.get("status") in statuses)
                and (not only_today or l.get("added_on") == today())]
        for lead in sorted(rows, key=lambda l: -l.get("score", 0)):
            print(brief(lead))
    elif cmd == "show":
        print(json.dumps(leads[args[0]], indent=2, ensure_ascii=False))
    elif cmd == "add":
        cands = {c["id"]: c for c in json.loads(Path(args[0]).read_text())["candidates"]}
        for cid in args[1:]:
            if cid in leads:
                print(f"skip {cid}: already in CRM")
                continue
            lead = dict(cands[cid])
            lead.update({"status": "new", "added_on": today(), "followups": 0, "history": []})
            log_event(lead, "Picked as a new lead")
            leads[cid] = lead
            print(f"added {lead['name']}")
        save(crm)
    elif cmd == "set":
        lead = leads[args[0]]
        for kv in args[1:]:
            k, v = kv.split("=", 1)
            if k == "status" and v not in STATUSES:
                raise SystemExit(f"unknown status {v}; use one of {STATUSES}")
            set_path(lead, k, _coerce(v))
        save(crm)
    elif cmd == "set-json":
        set_path(leads[args[0]], args[1], json.loads(args[2]))
        save(crm)
    elif cmd == "log":
        log_event(leads[args[0]], args[1])
        save(crm)
    elif cmd == "due-followups":
        for lead in due_followups(crm, settings):
            print(brief(lead))
    elif cmd == "stale-drafts":
        days = int(args[args.index("--days") + 1]) if "--days" in args else 2
        for lead in stale_drafts(crm, days):
            print(brief(lead))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
