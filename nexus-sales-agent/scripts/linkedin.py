"""Daily LinkedIn post store (data/linkedin.json).

  python3 scripts/linkedin.py recent [N]          # last N posts (topics to avoid repeating)
  python3 scripts/linkedin.py add <post.json>     # save today's post
      post.json: {"topic": "...", "source_title": "...", "source_url": "...",
                  "text": "...full post...", "image_idea": "...", "first_comment": "..."}
  python3 scripts/linkedin.py posted [YYYY-MM-DD] # mark a day's post as posted (default today)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crm  # noqa: E402

PATH = crm.ROOT / "data" / "linkedin.json"


def load() -> dict:
    return json.loads(PATH.read_text()) if PATH.exists() else {"posts": []}


def save(d: dict) -> None:
    PATH.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")


def today_post(d: dict | None = None) -> dict | None:
    d = d or load()
    return next((p for p in reversed(d["posts"]) if p["date"] == crm.today()), None)


def main(argv: list[str]) -> int:
    d = load()
    cmd = argv[0] if argv else ""
    if cmd == "recent":
        n = int(argv[1]) if len(argv) > 1 else 14
        for p in d["posts"][-n:]:
            print(f"{p['date']}  {p.get('status','draft'):7}  {p['topic']}  ({p.get('source_url','')})")
    elif cmd == "add":
        post = json.loads(Path(argv[1]).read_text())
        for k in ("topic", "text", "source_url"):
            if not post.get(k):
                raise SystemExit(f"missing {k}")
        d["posts"] = [p for p in d["posts"] if p["date"] != crm.today()]
        d["posts"].append({"date": crm.today(), "status": "draft", **post})
        save(d)
        print(f"saved post for {crm.today()}: {post['topic']}")
    elif cmd == "posted":
        day = argv[1] if len(argv) > 1 else crm.today()
        for p in d["posts"]:
            if p["date"] == day:
                p["status"] = "posted"
        save(d)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
