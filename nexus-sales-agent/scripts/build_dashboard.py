"""Render data/crm.json into out/dashboard.html (a single self-contained page).

  python3 scripts/build_dashboard.py [--alert "Places API key missing"] ...
"""
from __future__ import annotations

import base64
import html
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crm as crm_mod  # noqa: E402
import linkedin  # noqa: E402
import post_image  # noqa: E402

OUT = crm_mod.ROOT / "out" / "dashboard.html"
STATUS_LABEL = {
    "new": "New", "no_email": "Phone only", "drafted": "Draft waiting for you",
    "contacted": "Emailed", "followup_1": "Follow-up 1 sent", "followup_2": "Follow-up 2 sent",
    "replied": "Replied", "call_requested": "Wants a call", "call_scheduled": "Call booked",
    "won": "Won", "lost": "Closed", "do_not_contact": "Do not contact",
}
STATUS_TONE = {
    "drafted": "warn", "replied": "hot", "call_requested": "hot", "call_scheduled": "good",
    "won": "good", "lost": "mute", "do_not_contact": "mute", "no_email": "warn",
}
SEGMENT_LABEL = {
    "clinic": "Clinic", "salon": "Salon & spa", "restaurant": "Restaurant & café", "gym": "Gym & fitness",
    "shop": "Shop", "realestate": "Real estate", "education": "Coaching & training", "services": "Local services",
}

e = lambda s: html.escape(str(s if s is not None else ""))  # noqa: E731


def fmt_when(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return e(iso)
    return dt.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")


def copy_btn(value: str, label: str) -> str:
    return (f'<span class="copy"><span class="mono sel">{e(value)}</span>'
            f'<button type="button" data-copy="{e(value)}" aria-label="Copy {e(label)}">Copy</button></span>')


def pill(status: str) -> str:
    return f'<span class="pill {STATUS_TONE.get(status, "")}">{e(STATUS_LABEL.get(status, status))}</span>'


def prio(p: str) -> str:
    return f'<span class="prio prio-{e((p or "low").lower())}">{e(p or "Low")}</span>'


RATING_TONE = {"high": "good", "medium": "warn", "low": "mute",
               "must-have": "hot", "strong need": "warn", "nice to have": "mute"}


def _rating(label: str, r: dict | None) -> str:
    if not r or not r.get("rating"):
        return ""
    tone = RATING_TONE.get(str(r["rating"]).lower(), "")
    return f'<span class="pill {tone}">{e(label)}: {e(r["rating"])}</span>'


def brief_html(b: dict | None) -> str:
    """Collapsible proposal brief (step 5b). Ratings show in the summary line."""
    if not b:
        return ""
    profit, essential = b.get("profit") or {}, b.get("essential") or {}
    rows = [
        ("What we build", b.get("what_we_build")),
        ("What is needed", b.get("what_is_needed")),
        ("Profit for us", f'{profit.get("rating", "")}. {profit.get("why", "")}'.strip(". ") if profit else ""),
        ("Client payback", b.get("client_payback")),
        ("Demand now", b.get("demand_now")),
        ("How essential", f'{essential.get("rating", "")}. {essential.get("why", "")}'.strip(". ") if essential else ""),
    ]
    body = "".join(f'<dt>{e(k)}</dt><dd>{e(v)}</dd>' for k, v in rows if v)
    premium = b.get("premium") or []
    if premium:
        body += '<dt>Going the extra mile</dt><dd><ul>' + "".join(f"<li>{e(p)}</li>" for p in premium) + '</ul></dd>'
    return (f'<details class="draft brief"><summary><span class="k">Proposal brief</span> '
            f'{_rating("Profit", profit)} {_rating("Essential", essential)}</summary>'
            f'<dl>{body}</dl></details>')


def lead_card(l: dict, open_draft: bool = False) -> str:
    seg = SEGMENT_LABEL.get(l.get("segment"), l.get("category", ""))
    contact = []
    for em in l.get("emails") or []:
        contact.append(copy_btn(em, "email"))
    if l.get("phone"):
        contact.append(copy_btn(l["phone"], "phone"))
    links = []
    if l.get("maps_url"):
        links.append(f'<a href="{e(l["maps_url"])}" target="_blank" rel="noopener">Google Maps</a>')
    if l.get("website"):
        links.append(f'<a href="{e(l["website"])}" target="_blank" rel="noopener">Their site</a>')
    reasons = "".join(f"<li>{e(r)}</li>" for r in l.get("reasons", []))
    d = l.get("draft") or {}
    draft = ""
    if d.get("subject") or d.get("body"):
        draft = (f'<details class="draft"{" open" if open_draft else ""}><summary><span class="k">Email draft</span> '
                 f'{e(d.get("subject"))}</summary><pre>{e(d.get("body"))}</pre></details>')
    if d.get("whatsapp"):
        draft += (f'<details class="draft"><summary><span class="k">WhatsApp opener</span></summary>'
                  f'<pre>{e(d["whatsapp"])}</pre>'
                  f'<button type="button" data-copy="{e(d["whatsapp"])}">Copy message</button></details>')
    reply = ""
    if l.get("reply"):
        r = l["reply"]
        reply = f'<p class="reply"><span class="k">Their reply · {e(r.get("date",""))}</span> {e(r.get("summary"))}</p>'
    brief = brief_html(l.get("brief"))
    insight = f'<p class="insight">{e(l["insight"])}</p>' if l.get("insight") else ""
    rating = f' · {e(l.get("rating"))}★ ({e(l.get("reviews"))})' if l.get("rating") else ""
    return f"""
<article class="lead tone-{e((l.get('priority') or 'low').lower())}">
  <header>
    <div class="lead-title">{prio(l.get('priority'))}<h3>{e(l['name'])}</h3></div>
    {pill(l.get('status', 'new'))}
  </header>
  <p class="meta">{e(seg)} · {e(l.get('city'))} <span class="tier">{e(l.get('tier_label') or ('Tier ' + str(l.get('tier'))))}</span>{rating} · score <b class="num">{e(l.get('score'))}</b></p>
  {insight}{reply}
  <ul class="reasons">{reasons}</ul>
  <div class="contact">{''.join(contact) or '<span class="muted">No contact found yet</span>'}</div>
  <div class="links">{' · '.join(links)}</div>
  {brief}{draft}
</article>"""


def post_image_html(post: dict, alerts: list[str]) -> str:
    """The post's image card as an embedded PNG the owner can save or copy and attach on LinkedIn."""
    try:
        png = post_image.render(post)
    except Exception as err:  # noqa: BLE001 - show the failure, keep the dashboard
        alerts.append(f"LinkedIn image could not be made: {err}")
        return (f'<p class="muted"><span class="k">Image idea</span> {e(post["image_idea"])}</p>'
                if post.get("image_idea") else "")
    uri = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    alt = (post.get("image") or {}).get("headline") or post.get("image_idea") or "LinkedIn post image"
    return (f'<figure class="post-img"><img src="{uri}" alt="{e(alt)}" width="1200" height="1200">'
            f'<figcaption><button type="button" data-copy-img>Copy image</button>'
            f'<span class="muted">or right-click / long-press the image → Save image, then attach it to the post.</span>'
            f'</figcaption></figure>')


def build(alerts: list[str]) -> str:
    crm = crm_mod.load()
    settings = crm_mod.load_settings()
    leads = list(crm["leads"].values())
    today = crm_mod.today()
    now = datetime.now(crm_mod.IST)
    by_score = lambda xs: sorted(xs, key=lambda l: -(l.get("score") or 0))  # noqa: E731

    latest_day = max((l.get("added_on") or "" for l in leads), default="")
    todays = by_score([l for l in leads if latest_day and l.get("added_on") == latest_day])
    batch_label = "Today's new leads" if latest_day == today else (
        f"New leads from {datetime.fromisoformat(latest_day).strftime('%d %b')}" if latest_day else "Today's new leads")
    needs_you = by_score([l for l in leads if l.get("status") in ("replied", "call_requested")])
    waiting = [l for l in leads if l.get("status") == "drafted" or l.get("followup_draft_pending")]
    calls = []
    for l in leads:
        when = (l.get("call") or {}).get("when")
        if l.get("status") == "call_scheduled" and when:
            try:
                dt = datetime.fromisoformat(when)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=crm_mod.IST)
                if now - timedelta(hours=2) <= dt <= now + timedelta(days=7):
                    calls.append((dt, l))
            except ValueError:
                calls.append((now, l))
    calls.sort(key=lambda x: x[0])
    followups_today = [l for l in leads if l.get("followup_draft_pending")
                       and ((l.get("draft") or {}).get("created") or "")[:10] == today and l.get("added_on") != today]
    active = [l for l in leads if l.get("status") not in ("lost", "do_not_contact", "won")]

    counts: dict[str, int] = {}
    for l in leads:
        counts[l.get("status", "new")] = counts.get(l.get("status", "new"), 0) + 1
    maxc = max(counts.values()) if counts else 1
    pipeline = "".join(
        f'<div class="bar-row"><span>{e(STATUS_LABEL.get(s, s))}</span>'
        f'<span class="bar"><i style="width:{100 * counts[s] / maxc:.0f}%"></i></span><b class="num">{counts[s]}</b></div>'
        for s in crm_mod.STATUSES if counts.get(s))

    calls_html = "".join(
        f'<li><time>{fmt_when(l["call"]["when"])}</time><div><b>{e(l["name"])}</b> · {e(l.get("city"))}'
        f'<br><span class="muted">{e((l.get("call") or {}).get("notes") or (l.get("reply") or {}).get("summary") or "")}</span></div>'
        f'<div class="contact">{copy_btn(l["phone"], "phone") if l.get("phone") else ""}</div></li>'
        for _, l in calls) or '<li class="empty">No calls booked this week yet. When a lead asks for a call, it lands here and on your Google Calendar.</li>'
    needs_html = "".join(lead_card(l, open_draft=True) for l in needs_you) or \
        '<p class="empty">No replies waiting. Replies are checked every morning.</p>'
    today_html = "".join(lead_card(l) for l in todays) or \
        '<p class="empty">No new leads picked today yet. They appear here after the 8:30 AM run.</p>'
    fu_html = "".join(lead_card(l, open_draft=True) for l in followups_today)

    recent = sorted(leads, key=lambda l: (l.get("added_on") or ""), reverse=True)[:200]
    rows = "".join(
        f'<tr><td>{e(l["name"])}</td><td>{e(l.get("city"))}</td><td>{prio(l.get("priority"))}</td>'
        f'<td>{pill(l.get("status","new"))}</td><td class="num">{e(crm_mod.last_touch(l) or l.get("added_on") or "")}</td></tr>'
        for l in recent)

    post = linkedin.today_post()
    li_note = ""
    if not post:
        last = linkedin.latest_post()
        nxt = linkedin.next_due()
        li_note = (f'<p class="hint">New post every {linkedin.every_days()} days. Next one: {e(nxt)}.'
                   + (f' Showing the {e(last["date"])} post, not yet marked as posted.' if last and last.get("status") != "posted" else "")
                   + '</p>')
        if last and last.get("status") != "posted":
            post = last
    if post:
        src = (f'<a href="{e(post["source_url"])}" target="_blank" rel="noopener">{e(post.get("source_title") or "Source")}</a>')
        comment = post.get("first_comment") or f'Source: {post["source_url"]}'
        li_html = (f'<div class="post"><p class="meta">Topic: {e(post["topic"])} · {src}</p>'
                   f'<pre>{e(post["text"])}</pre>'
                   f'<div class="post-actions"><button type="button" data-copy="{e(post["text"])}">Copy post</button>'
                   f'<button type="button" data-copy="{e(comment)}">Copy first comment</button>'
                   f'<a href="https://www.linkedin.com/feed/" target="_blank" rel="noopener">Open LinkedIn</a></div>'
                   + post_image_html(post, alerts)
                   + '</div>')
    else:
        li_html = '<p class="empty">No LinkedIn post due today.</p>'
    alert_html = "".join(f'<p class="alert">{e(a)}</p>' for a in alerts)
    last_run = (crm.get("runs") or [{}])[-1].get("at", now.isoformat(timespec="minutes"))
    return TEMPLATE.format(
        date=now.strftime("%A, %d %B %Y"), last_run=fmt_when(last_run), alerts=alert_html,
        n_wait=len(waiting), n_reply=len(needs_you), n_calls=len(calls), n_active=len(active),
        n_today=len(todays), batch_label=batch_label, calls=calls_html, linkedin=li_note + li_html, needs=needs_html, today=today_html,
        followups=(f'<section><h2>Follow-ups drafted today <span class="count">{len(followups_today)}</span></h2>'
                   f'<div class="grid">{fu_html}</div></section>') if followups_today else "",
        pipeline=pipeline or '<p class="empty">Pipeline fills up as leads are added.</p>',
        rows=rows or '<tr><td colspan="5" class="empty">No leads yet.</td></tr>',
        sender=e(settings["owner"]["sender_email"]),
    )


TEMPLATE = """<title>NEXUS Sales Desk</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap">
<style>
/* Layout: a morning brief. Summary strip, then what needs the owner, then today's leads, then the pipeline. */
:root {{
  --bg: #f3f6f8; --surface: #ffffff; --ink: #10202b; --muted: #5a6b77; --line: #d9e2e8;
  --accent: #0b6e8a; --accent-soft: #e1f0f5;
  --hot: #b42318; --hot-soft: #fdecea; --warn: #9a5b00; --warn-soft: #fff3dc; --good: #0f7a4a; --good-soft: #e3f5ec;
  --f-body: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  --f-mono: "JetBrains Mono", ui-monospace, "SFMono-Regular", Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #0b141a; --surface: #121e26; --ink: #e4edf2; --muted: #8fa2ae; --line: #22323d;
  --accent: #4fb8d6; --accent-soft: #10303b;
  --hot: #ff8a7a; --hot-soft: #3a1714; --warn: #f2b65a; --warn-soft: #33260f; --good: #5fd69a; --good-soft: #10301f;
  color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #0b141a; --surface: #121e26; --ink: #e4edf2; --muted: #8fa2ae; --line: #22323d;
  --accent: #4fb8d6; --accent-soft: #10303b;
  --hot: #ff8a7a; --hot-soft: #3a1714; --warn: #f2b65a; --warn-soft: #33260f; --good: #5fd69a; --good-soft: #10301f;
  color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ background: var(--bg); color: var(--ink); font: 15px/1.5 var(--f-body);
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }}
main {{ max-width: 1120px; margin: 0 auto; padding-block: 28px 64px; display: grid; gap: 36px; }}
h1 {{ font-size: 1.75rem; font-weight: 800; letter-spacing: -0.02em; margin: 0; text-wrap: balance; }}
h2 {{ font-size: 1.05rem; font-weight: 700; margin: 0 0 14px; display: flex; gap: 10px; align-items: center; }}
h3 {{ font-size: 1rem; font-weight: 700; margin: 0; min-width: 0; overflow-wrap: anywhere; }}
.eyebrow {{ font: 500 0.75rem var(--f-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent); margin: 0 0 6px; }}
.muted, .meta {{ color: var(--muted); }}
.num {{ font-variant-numeric: tabular-nums; }}
.mono {{ font-family: var(--f-mono); font-size: 0.85rem; }}
.top {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; align-items: end; }}
.top p {{ margin: 4px 0 0; }}
.alert {{ background: var(--hot-soft); color: var(--hot); border-radius: 8px; padding: 10px 14px; margin: 0; font-weight: 600; }}
.stats {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1px; background: var(--line);
  border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
.stat {{ background: var(--surface); padding: 14px 16px; display: grid; gap: 2px; }}
.stat b {{ font-size: 1.6rem; font-weight: 800; font-variant-numeric: tabular-nums; }}
.stat span {{ color: var(--muted); font-size: 0.85rem; }}
.stat.hot b {{ color: var(--hot); }} .stat.warn b {{ color: var(--warn); }} .stat.good b {{ color: var(--good); }}
.hint {{ font-size: 0.85rem; color: var(--muted); margin: -6px 0 14px; }}
.count {{ font: 500 0.75rem var(--f-mono); background: var(--accent-soft); color: var(--accent); padding: 2px 8px; border-radius: 99px; }}
.calls {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 1px; background: var(--line); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
.calls li {{ background: var(--surface); padding: 12px 16px; display: grid; grid-template-columns: 170px minmax(0, 1fr) auto; gap: 14px; align-items: center; }}
.calls time {{ font: 500 0.85rem var(--f-mono); color: var(--good); }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); gap: 14px; }}
.lead {{ background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; display: grid; gap: 8px; align-content: start; min-width: 0; }}
.lead.tone-high {{ border-top: 3px solid var(--hot); }}
.lead header {{ display: flex; justify-content: space-between; gap: 8px; align-items: start; }}
.lead-title {{ display: flex; gap: 8px; align-items: baseline; min-width: 0; }}
.lead p {{ margin: 0; }}
.tier {{ font: 500 0.72rem var(--f-mono); border: 1px solid var(--line); border-radius: 4px; padding: 0 5px; margin-left: 4px; }}
.insight {{ font-weight: 500; }}
.reply {{ background: var(--hot-soft); border-radius: 8px; padding: 8px 10px; }}
.k {{ display: block; font: 500 0.7rem var(--f-mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); }}
.reasons {{ margin: 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: 6px; }}
.reasons li {{ font-size: 0.78rem; background: var(--accent-soft); color: var(--accent); border-radius: 6px; padding: 2px 8px; }}
.contact {{ display: flex; flex-wrap: wrap; gap: 6px 14px; }}
.copy {{ display: inline-flex; gap: 6px; align-items: center; min-width: 0; }}
.sel {{ user-select: all; overflow-wrap: anywhere; }}
button {{ font: 600 0.75rem var(--f-body); color: var(--accent); background: transparent; border: 1px solid var(--line); border-radius: 6px; padding: 2px 8px; cursor: pointer; }}
button:hover {{ border-color: var(--accent); }}
button:focus-visible, a:focus-visible, summary:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
a {{ color: var(--accent); }}
.links {{ font-size: 0.85rem; }}
.draft {{ border-top: 1px solid var(--line); padding-top: 8px; }}
.draft summary {{ cursor: pointer; font-weight: 600; }}
.draft summary .k {{ display: inline; margin-right: 6px; }}
.draft pre {{ white-space: pre-wrap; font: 0.88rem/1.55 var(--f-body); background: var(--bg); border-radius: 8px; padding: 10px 12px; margin: 8px 0; overflow-wrap: anywhere; }}
.brief summary .pill {{ margin-right: 4px; }}
.brief dl {{ margin: 8px 0 0; display: grid; gap: 6px; font-size: 0.88rem; }}
.brief dt {{ font: 500 0.7rem var(--f-mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); }}
.brief dd {{ margin: 0 0 4px; }}
.brief dd ul {{ margin: 0; padding-left: 18px; }}
.pill {{ flex: none; font-size: 0.72rem; font-weight: 600; padding: 2px 8px; border-radius: 99px; background: var(--accent-soft); color: var(--accent); white-space: nowrap; }}
.pill.hot {{ background: var(--hot-soft); color: var(--hot); }} .pill.warn {{ background: var(--warn-soft); color: var(--warn); }}
.pill.good {{ background: var(--good-soft); color: var(--good); }} .pill.mute {{ background: var(--line); color: var(--muted); }}
.prio {{ flex: none; font: 600 0.68rem var(--f-mono); text-transform: uppercase; letter-spacing: 0.05em; }}
.prio-high {{ color: var(--hot); }} .prio-medium {{ color: var(--warn); }} .prio-low {{ color: var(--muted); }}
.two {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr); gap: 28px; }}
.bars {{ display: grid; gap: 8px; }}
.bar-row {{ display: grid; grid-template-columns: 150px minmax(0, 1fr) 32px; gap: 10px; align-items: center; font-size: 0.85rem; }}
.bar {{ height: 8px; background: var(--line); border-radius: 99px; overflow: hidden; }}
.bar i {{ display: block; height: 100%; background: var(--accent); border-radius: 99px; }}
.table-wrap {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); max-height: 460px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 0.85rem; min-width: 560px; }}
th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--line); }}
th {{ position: sticky; top: 0; background: var(--surface); font: 500 0.7rem var(--f-mono); text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }}
.empty {{ color: var(--muted); }}
.post {{ background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; display: grid; gap: 10px; max-width: 720px; }}
.post p {{ margin: 0; }}
.post pre {{ white-space: pre-wrap; font: 0.92rem/1.6 var(--f-body); margin: 0; overflow-wrap: anywhere; }}
.post-img {{ margin: 0; display: grid; gap: 8px; max-width: 420px; }}
.post-img img {{ width: 100%; height: auto; border-radius: 10px; border: 1px solid var(--line); }}
.post-img figcaption {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 0.8rem; }}
.post-actions {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 0.85rem; }}
footer {{ font-size: 0.8rem; color: var(--muted); }}
@media (max-width: 760px) {{
  .stats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .two {{ grid-template-columns: minmax(0, 1fr); }}
  .calls li {{ grid-template-columns: minmax(0, 1fr); gap: 4px; }}
  .bar-row {{ grid-template-columns: 120px minmax(0, 1fr) 28px; }}
}}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; }} }}
</style>

<main>
  <div class="top">
    <div><p class="eyebrow">NEXUS by DIL · Sales desk</p><h1>{date}</h1></div>
    <p class="muted">Last run {last_run}</p>
  </div>
  {alerts}
  <div class="stats" role="list">
    <div class="stat warn" role="listitem"><b>{n_wait}</b><span>Drafts waiting in Gmail</span></div>
    <div class="stat hot" role="listitem"><b>{n_reply}</b><span>Replies need you</span></div>
    <div class="stat good" role="listitem"><b>{n_calls}</b><span>Calls this week</span></div>
    <div class="stat" role="listitem"><b>{n_active}</b><span>Active leads</span></div>
  </div>

  <section>
    <h2>LinkedIn post</h2>
    <p class="hint">Copy it, post it on the NEXUS by DIL company page, then paste the first comment with the source link.</p>
    {linkedin}
  </section>

  <section>
    <h2>Calls coming up</h2>
    <ul class="calls">{calls}</ul>
  </section>

  <section>
    <h2>Replies that need you <span class="count">{n_reply}</span></h2>
    <p class="hint">A reply draft is already in Gmail for each one. Read it, edit if needed, press Send.</p>
    <div class="grid">{needs}</div>
  </section>

  <section>
    <h2>{batch_label} <span class="count">{n_today}</span></h2>
    <p class="hint">Highest priority first. To approve an email, open Gmail ({sender}) → Drafts → Send. Delete a draft to reject it. US leads: send between 6:30 and 9:30 PM IST (morning in the US), or use Gmail's Schedule send.</p>
    <div class="grid">{today}</div>
  </section>

  {followups}

  <section class="two">
    <div><h2>Pipeline</h2><div class="bars">{pipeline}</div></div>
    <div>
      <h2>All leads</h2>
      <div class="table-wrap"><table>
        <thead><tr><th>Business</th><th>City</th><th>Priority</th><th>Status</th><th>Last touch</th></tr></thead>
        <tbody>{rows}</tbody>
      </table></div>
    </div>
  </section>
  <footer>Updated every morning at 8:30 AM IST by the NEXUS sales agent. Nothing is emailed until you press Send in Gmail.</footer>
</main>
<script>
document.addEventListener("click", function (ev) {{
  var ib = ev.target.closest("button[data-copy-img]");
  if (!ib) return;
  var img = ib.closest("figure").querySelector("img"), old = ib.textContent;
  function done(ok) {{ ib.textContent = ok ? "Copied" : "Right-click the image to save"; setTimeout(function () {{ ib.textContent = old; }}, 2200); }}
  try {{
    var c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight;
    c.getContext("2d").drawImage(img, 0, 0);
    c.toBlob(function (blob) {{
      try {{ navigator.clipboard.write([new ClipboardItem({{"image/png": blob}})]).then(function () {{ done(true); }}, function () {{ done(false); }}); }}
      catch (err) {{ done(false); }}
    }}, "image/png");
  }} catch (err) {{ done(false); }}
}});
document.addEventListener("click", function (ev) {{
  var b = ev.target.closest("button[data-copy]");
  if (!b) return;
  var text = b.getAttribute("data-copy"), old = b.textContent;
  function done(ok) {{ b.textContent = ok ? "Copied" : "Select and copy"; setTimeout(function () {{ b.textContent = old; }}, 1600); }}
  try {{ navigator.clipboard.writeText(text).then(function () {{ done(true); }}, function () {{ done(false); }}); }}
  catch (err) {{ done(false); }}
}});
</script>
"""


def main(argv: list[str]) -> int:
    alerts = [argv[i + 1] for i, a in enumerate(argv) if a == "--alert" and i + 1 < len(argv)]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(alerts))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
