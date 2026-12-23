# NEXUS Sales Agent

A daily marketing agent for NEXUS by DIL. Every morning at 8:30 AM IST a Claude
cloud session runs the playbook in [AGENT.md](AGENT.md):

1. Checks Gmail: who replied, bounces, anything left unsent.
2. Handles replies: books calls on your Google Calendar (with email reminders) and sends the reply.
3. Sends follow-ups for leads with no reply after 4 days (max 2).
4. Finds 10 new small-business leads with Google Places. Since 8 Dec 2026 the main market is
   the USA (Houston, Dallas, Atlanta, Charlotte and more); the Tamil Nadu tiers are a fallback.
   Drops big companies, chains and franchises. US emails follow CAN-SPAM (postal address + opt-out).
5. Scores them (High / Medium / Low) and finds a verified email for each where one exists.
6. Writes a personal email for each in the owner's bullet-list format and **sends it**.
7. Publishes the dashboard and saves the lead records to git.

**Emails are sent automatically** (owner's instruction, 23 Dec 2026). Complaints, legal questions and
price or contract requests are left as Gmail drafts for you and flagged on the dashboard.

## Files
| Path | What it is |
|---|---|
| `AGENT.md` | The playbook the daily session follows (rules, email style, reply handling) |
| `config/company.md` | Your services, demo links, selling points — edit when your offer changes |
| `config/settings.json` | Towns per tier, business types, scoring, follow-up timing, sender details |
| `scripts/find_leads.py` | Google Places search, filtering, website check, scoring |
| `scripts/crm.py` | Lead records in `data/crm.json` (status, drafts, replies, calls) |
| `scripts/build_dashboard.py` | Builds the dashboard page from the lead records |

## Lead priority
Score = location (US main cities 40, more US cities 35; Tuticorin 40, nearby 30, Chennai 20, other states 10)
+ no website or only Instagram/Facebook/JustDial (25) + weak website (15)
+ busy, 50+ Google reviews (15) + business type that runs on phone/WhatsApp bookings (15)
+ email found (5). High ≥ 70, Medium ≥ 45. Change weights in `settings.json`.

## Viewing it every day
- **Dashboard** (bookmark it, works on phone): https://claude.ai/artifact/3ht1XfgUx1VMYUKdypo9Ts
  Pin it in the claude.ai sidebar for one-tap access.
- **Gmail → Sent** has everything that went out; **Drafts** in nexusbydil@gmail.com: only the replies that need your decision.
- **Google Calendar**: booked calls, with email reminders 1 day and 1 hour before.
- **Claude app notification**: each run ends with a short summary in the scheduled session.

A good 5-minute morning routine: open the dashboard → read "Replies that need you" → check calls.

## Running by hand
```bash
cd nexus-sales-agent
python3 scripts/crm.py summary
python3 scripts/find_leads.py --want 30
python3 scripts/build_dashboard.py
```
