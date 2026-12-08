"""Find and score small-business lead candidates with the Google Places API (New).

Works through the geography tiers in config/settings.json in the order they are
listed, optionally only one region (--region us | north_india), skips businesses
already in the CRM and searches run in the last 60 days, drops large or
excluded businesses, checks each business's website, and scores them.

  python3 scripts/find_leads.py [--region us|north_india] [--want 30] [--per-query 4] [--max-queries 25] [--out out/candidates.json] [--no-site-check]

The API key comes from GOOGLE_PLACES_API_KEY if set. In a Claude cloud session
the key is saved as a network secret for places.googleapis.com and the proxy
adds it, so a placeholder is sent from here.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crm as crm_mod  # noqa: E402

ROOT = crm_mod.ROOT
SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join("places." + f for f in [
    "id", "displayName", "formattedAddress", "nationalPhoneNumber", "internationalPhoneNumber",
    "websiteUri", "rating", "userRatingCount", "primaryType", "primaryTypeDisplayName",
    "types", "googleMapsUri", "businessStatus",
])
RESEARCH_AFTER_DAYS = 60
SOCIAL_HOSTS = ("facebook.com", "instagram.com", "justdial.com", "wa.me", "whatsapp.com",
                "linktr.ee", "business.site", "sulekha.com", "indiamart.com", "g.page", "goo.gl")
BUILDER_HOSTS = ("wixsite.com", "blogspot.", "wordpress.com", "weebly.com", "godaddysites.com",
                 "webnode", "site123")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BAD_EMAIL_PARTS = ("example.", "sentry", "wixpress", "@2x", ".png", ".jpg", ".webp", "domain.com",
                   "yourname", "email.com", "godaddy", "wordpress")


class PlacesError(RuntimeError):
    pass


def places_search(query: str, region: str = "IN", page_token: str | None = None) -> dict:
    body = {"textQuery": query, "regionCode": region, "languageCode": "en", "pageSize": 20}
    if page_token:
        body["pageToken"] = page_token
    req = urllib.request.Request(
        SEARCH_URL, data=json.dumps(body).encode(), method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": os.environ.get("GOOGLE_PLACES_API_KEY", "proxy-injected"),
            "X-Goog-FieldMask": FIELDS + ",nextPageToken",
        })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise PlacesError(f"Places API {e.code}: {e.read()[:400].decode(errors='ignore')}") from e


def is_excluded(p: dict, ex: dict) -> str | None:
    name = (p.get("displayName") or {}).get("text", "").lower()
    if p.get("businessStatus") not in (None, "OPERATIONAL"):
        return "not operational"
    if (p.get("userRatingCount") or 0) > ex["max_review_count"]:
        return "too large"
    for kw in ex["name_keywords"]:
        if kw in name:
            return f"name has '{kw}'"
    if set(p.get("types") or []) & set(ex["types"]):
        return "excluded type"
    return None


def fetch(url: str, timeout: int = 10) -> tuple[int, str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; site-check)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.geturl(), r.read(600_000).decode(errors="ignore")


def clean_emails(text: str) -> list[str]:
    found = []
    for m in EMAIL_RE.findall(text):
        e = m.strip(".").lower()
        if any(b in e for b in BAD_EMAIL_PARTS) or e in found:
            continue
        found.append(e)
    return found[:3]


def check_site(url: str | None) -> dict:
    """Return site facts used for scoring. Never raises."""
    if not url:
        return {"kind": "none"}
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    if any(s in host for s in SOCIAL_HOSTS):
        return {"kind": "social_only", "notes": f"Listing points to {host}, not a real website"}
    info: dict = {"kind": "site", "https": url.startswith("https://"), "builder": any(b in host for b in BUILDER_HOSTS)}
    try:
        # Plain-http requests bypass the session proxy and cannot resolve hosts here,
        # so try the https:// address first; many http listings redirect there anyway.
        if url.startswith("http://"):
            try:
                status, final, html = fetch("https://" + url[len("http://"):])
            except Exception:
                status, final, html = fetch(url)
        else:
            status, final, html = fetch(url)
    except urllib.error.HTTPError as e:
        if e.code in (403, 407) and "proxy" in str(e.headers.get("Via", "") + str(e.reason)).lower():
            return {**info, "checked": False, "notes": "Could not check site from here; check it manually"}
        return {**info, "checked": True, "reachable": False, "notes": f"Site returns HTTP {e.code}"}
    except Exception as e:  # DNS failure, timeout, TLS error, proxy refusal
        msg = str(e)
        if "403" in msg or "Tunnel" in msg or "407" in msg or "Name or service not known" in msg:
            return {**info, "checked": False, "notes": "Could not check site from here; check it manually"}
        return {**info, "checked": True, "reachable": False, "notes": f"Site not loading ({msg[:80]})"}
    low = html.lower()
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d\d)", low)]
    info.update({
        "checked": True, "reachable": True, "https": final.startswith("https://"),
        "mobile_viewport": 'name="viewport"' in low or "name='viewport'" in low,
        "copyright_year": max(years) if years else None,
        "emails": clean_emails(html),
    })
    if not info["emails"]:
        for path in ("/contact", "/contact-us", "/contact/"):
            try:
                _, _, page = fetch(final.rstrip("/") + path, timeout=8)
                info["emails"] = clean_emails(page)
                if info["emails"]:
                    break
            except Exception:
                continue
    return info


def score(p: dict, tier: dict, seg: dict, site: dict, cfg: dict) -> tuple[int, list[str]]:
    sc = cfg["scoring"]
    pts, why = tier["score"], [f"Location: {tier['label']}"]
    kind = site.get("kind")
    if kind in ("none", "social_only"):
        pts += sc["no_website"]
        why.append("No website" if kind == "none" else "Only a social/directory page, no website")
    elif site.get("checked"):
        weak = []
        if not site.get("reachable"):
            weak.append("site not loading")
        else:
            if not site.get("https"):
                weak.append("no HTTPS")
            if not site.get("mobile_viewport"):
                weak.append("not mobile-friendly")
            y = site.get("copyright_year")
            if y and y <= date.today().year - 3:
                weak.append(f"last updated ~{y}")
        if site.get("builder"):
            weak.append("free site-builder domain")
        if weak:
            pts += sc["weak_website"]
            why.append("Weak website: " + ", ".join(weak))
    reviews = p.get("userRatingCount") or 0
    if reviews >= sc["busy_min_reviews"]:
        pts += sc["busy_business"]
        why.append(f"Busy: {reviews} Google reviews, {p.get('rating', '?')}★")
    if seg.get("manual_ops"):
        pts += sc["manual_ops_segment"]
        why.append("Likely runs bookings/enquiries by phone or WhatsApp")
    if site.get("emails"):
        pts += sc["email_found"]
    prio = "High" if pts >= sc["high_threshold"] else "Medium" if pts >= sc["medium_threshold"] else "Low"
    return pts, why + [f"Priority {prio}"]


def seg_queries(seg: dict, tier: dict) -> list[str]:
    """Search phrases for a segment in this tier's market (US wording differs from Indian)."""
    return (seg.get("queries_by_market") or {}).get(tier.get("market", "in"), seg["queries"])


def tier_region(tier: dict) -> str:
    return tier.get("region") or ("us" if tier.get("market") == "us" else "india")


def search_plan(cfg: dict, searched: dict, region: str | None = None):
    """Yield (tier, place, segment, query) in priority order, skipping recent searches.

    Tiers in a paused region (settings "paused_regions") are never searched."""
    cutoff = (date.today() - timedelta(days=RESEARCH_AFTER_DAYS)).isoformat()
    paused = set(cfg.get("paused_regions", []))
    for tier in cfg["geo_tiers"]:
        if tier_region(tier) in paused or (region and tier_region(tier) != region):
            continue
        for place in tier["places"]:
            # interleave segments so one day is not all salons
            for i in range(max(len(seg_queries(s, tier)) for s in cfg["segments"])):
                for seg in cfg["segments"]:
                    queries = seg_queries(seg, tier)
                    if i >= len(queries):
                        continue
                    q = f"{queries[i]} in {place}"
                    if searched.get(q, "") >= cutoff:
                        continue
                    yield tier, place, seg, q


def main(argv: list[str]) -> int:
    want = int(argv[argv.index("--want") + 1]) if "--want" in argv else 30
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else ROOT / "out" / "candidates.json"
    site_check = "--no-site-check" not in argv
    max_queries = int(argv[argv.index("--max-queries") + 1]) if "--max-queries" in argv else 25
    per_query = int(argv[argv.index("--per-query") + 1]) if "--per-query" in argv else 4
    region = argv[argv.index("--region") + 1] if "--region" in argv else None

    cfg = crm_mod.load_settings()
    if "--recheck" in argv:  # re-run site checks and scores on an existing candidates file
        path = Path(argv[argv.index("--recheck") + 1])
        data = json.loads(path.read_text())
        tiers = {t["tier"]: t for t in cfg["geo_tiers"]}
        segs = {s["key"]: s for s in cfg["segments"]}
        for c in data["candidates"]:
            site = check_site(c.get("website"))
            p = {"userRatingCount": c.get("reviews"), "rating": c.get("rating")}
            pts, reasons = score(p, tiers[c["tier"]], segs[c["segment"]], site, cfg)
            c.update(site_check=site, emails=site.get("emails", []) or c.get("emails", []),
                     score=pts, priority=reasons[-1].split()[-1], reasons=reasons[:-1])
            c["email_source"] = c.get("email_source") or ("website" if c["emails"] else None)
        data["candidates"].sort(key=lambda c: (-c["score"], c["tier"], -c["reviews"]))
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        for c in data["candidates"]:
            print(f"{c['priority']:6} {c['score']:3}  {c['name'][:40]:40} {c['emails']} {c['site_check'].get('notes', '')}")
        return 0
    crm = crm_mod.load()
    known = set(crm["leads"])
    known_phones = {l.get("phone") for l in crm["leads"].values() if l.get("phone")}
    cands: dict[str, dict] = {}
    skipped: dict[str, int] = {}
    queries_run = 0

    for tier, place, seg, q in search_plan(cfg, crm.setdefault("searched", {}), region):
        if len(cands) >= want or queries_run >= max_queries:
            break
        try:
            res = places_search(q, tier.get("region_code", "IN"))
        except PlacesError as e:
            print(f"ERROR {e}", file=sys.stderr)
            if queries_run == 0:
                return 2
            break
        queries_run += 1
        crm["searched"][q] = date.today().isoformat()
        taken = 0
        for p in res.get("places", []):
            if taken >= per_query:
                break
            pid = p["id"]
            phone = p.get("nationalPhoneNumber")
            if pid in known or pid in cands or (phone and phone in known_phones):
                continue
            why_not = is_excluded(p, cfg["exclude"])
            if why_not:
                skipped[why_not] = skipped.get(why_not, 0) + 1
                continue
            site = check_site(p.get("websiteUri")) if site_check else {"kind": "unchecked"}
            pts, reasons = score(p, tier, seg, site, cfg)
            cands[pid] = {
                "id": pid,
                "name": p["displayName"]["text"],
                "segment": seg["key"],
                "demo": seg["demo"],
                "category": (p.get("primaryTypeDisplayName") or {}).get("text") or seg["queries"][0],
                "tier": tier["tier"], "tier_label": tier["label"], "city": place,
                "country": tier.get("country", "India"), "market": tier.get("market", "in"),
                "region": tier_region(tier),
                "address": p.get("formattedAddress"),
                "phone": phone, "phone_intl": p.get("internationalPhoneNumber"),
                "website": p.get("websiteUri"), "maps_url": p.get("googleMapsUri"),
                "rating": p.get("rating"), "reviews": p.get("userRatingCount") or 0,
                "site_check": site,
                "emails": site.get("emails", []),
                "email_source": "website" if site.get("emails") else None,
                "score": pts, "priority": reasons[-1].split()[-1], "reasons": reasons[:-1],
                "found_by": q,
            }
            taken += 1
            if len(cands) >= want:
                break

    crm_mod.save(crm)  # remember which searches ran
    ranked = sorted(cands.values(), key=lambda c: (-c["score"], c["tier"], -c["reviews"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"generated": datetime.now(crm_mod.IST).isoformat(timespec="minutes"),
                               "queries_run": queries_run, "skipped": skipped,
                               "candidates": ranked}, indent=2, ensure_ascii=False))
    print(f"{len(ranked)} candidates from {queries_run} searches -> {out}")
    print(f"skipped: {skipped}")
    for c in ranked:
        print(f"{c['priority']:6} {c['score']:3}  T{c['tier']} {c.get('country', '')[:5]:5} {c['name'][:40]:40} "
              f"{'email' if c['emails'] else 'no-email':8} {c['site_check'].get('kind')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
