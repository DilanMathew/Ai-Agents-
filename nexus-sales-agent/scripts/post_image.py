"""Render a LinkedIn post's image card (1200x1200 PNG) from the post's `image` field.

  python3 scripts/post_image.py [YYYY-MM-DD]     # render that day's post (default: latest)

post["image"] = {
  "headline": "Would you let an AI agent run your business workflows?",   # <= 12 words
  "points":   ["You describe it", "AI agent builds it", "Agent fixes it"],  # 2-4 steps, <= 6 words each
  "callout":  "Who checks what it changed?",                                # optional, <= 8 words
  "kicker":   "AI news · discussion"                                        # optional
}
Without `image`, the post's first line is used as the headline.

The card is drawn as HTML and screenshotted with the pre-installed Playwright (Node).
Output: out/linkedin/<date>.png (out/ is not committed; the dashboard re-renders it when missing).
"""
from __future__ import annotations

import html
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crm  # noqa: E402
import linkedin  # noqa: E402

OUT_DIR = crm.ROOT / "out" / "linkedin"
e = lambda s: html.escape(str(s or ""))  # noqa: E731

SHOT_JS = """
const {chromium} = require('playwright');
(async () => {
  const [src, dst] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({viewport: {width: 1200, height: 1200}, deviceScaleFactor: 1});
  await p.goto('file://' + src);
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({path: dst});
  await b.close();
})().catch(err => { console.error(err); process.exit(1); });
"""


def spec(post: dict) -> dict:
    img = dict(post.get("image") or {})
    if not img.get("headline"):
        img["headline"] = (post.get("text") or post.get("topic") or "").strip().splitlines()[0][:120]
    img.setdefault("points", [])
    img.setdefault("kicker", "AI news · discussion")
    return img


def card_html(img: dict) -> str:
    pts = img.get("points") or []
    steps = "".join(
        (f'<div class="arrow">→</div>' if i else "") + f'<div class="step"><b>{i + 1}</b><span>{e(p)}</span></div>'
        for i, p in enumerate(pts[:4]))
    callout = f'<div class="callout">{e(img["callout"])}</div>' if img.get("callout") else ""
    n = len(img["headline"])
    size = 92 if n <= 45 else 80 if n <= 70 else 66
    return f"""<!DOCTYPE html><meta charset="utf-8"><style>
* {{ box-sizing: border-box; margin: 0; }}
body {{ width: 1200px; height: 1200px; overflow: hidden; font-family: Inter, "DejaVu Sans", sans-serif;
  background: #0b2a36; color: #f4fafc; display: flex; flex-direction: column; padding: 88px 92px 80px; }}
body::before {{ content: ""; position: absolute; right: -220px; top: -220px; width: 720px; height: 720px; border-radius: 50%;
  background: radial-gradient(circle, #13607a 0%, rgba(11,42,54,0) 70%); }}
.brand {{ position: relative; display: flex; justify-content: space-between; align-items: center; font-size: 30px; font-weight: 700; }}
.brand i {{ font-style: normal; color: #6fd3ec; }}
.kicker {{ font-size: 26px; font-weight: 500; color: #9cc4d1; }}
h1 {{ position: relative; margin-top: 96px; font-size: {size}px; line-height: 1.06; font-weight: 800; letter-spacing: -0.02em; }}
.flow {{ position: relative; margin-top: auto; display: flex; align-items: stretch; gap: 18px; }}
.step {{ flex: 1; background: #f4fafc; color: #0b2a36; border-radius: 22px; padding: 26px 24px; display: grid; gap: 12px; align-content: start; }}
.step b {{ width: 46px; height: 46px; border-radius: 50%; background: #0b6e8a; color: #fff; display: grid; place-items: center; font-size: 24px; }}
.step span {{ font-size: 30px; font-weight: 700; line-height: 1.2; }}
.arrow {{ align-self: center; font-size: 46px; color: #6fd3ec; font-weight: 700; }}
.callout {{ position: relative; margin-top: 30px; align-self: flex-start; background: #ffd25e; color: #2a1d00; font-size: 34px; font-weight: 700;
  padding: 16px 26px; border-radius: 14px; }}
.foot {{ position: relative; margin-top: 44px; padding-top: 26px; border-top: 2px solid #1f4c5c; display: flex; justify-content: space-between;
  font-size: 26px; color: #9cc4d1; }}
.foot b {{ color: #f4fafc; }}
{".flow { display: none; } .callout { margin-top: auto; }" if not pts else ""}
{".foot { margin-top: auto; }" if not pts and not img.get("callout") else ""}
</style>
<div class="brand"><span>NEXUS <i>by DIL</i></span><span class="kicker">{e(img["kicker"])}</span></div>
<h1>{e(img["headline"])}</h1>
<div class="flow">{steps}</div>
{callout}
<div class="foot"><b>nexusbydil.com</b><span>AI &amp; software for small businesses</span></div>
"""


def path_for(post: dict) -> Path:
    return OUT_DIR / f"{post['date']}.png"


def render(post: dict, force: bool = False) -> Path:
    dst = path_for(post)
    if dst.exists() and not force:
        return dst
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "card.html"
        src.write_text(card_html(spec(post)))
        js = Path(tmp) / "shot.js"
        js.write_text(SHOT_JS)
        r = subprocess.run(["node", str(js), str(src), str(dst)], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"image render failed: {(r.stderr or r.stdout).strip()[-400:]}")
    return dst


def main(argv: list[str]) -> int:
    d = linkedin.load()
    post = (next((p for p in d["posts"] if p["date"] == argv[0]), None) if argv else linkedin.latest_post(d))
    if not post:
        raise SystemExit("no post found")
    print(f"wrote {render(post, force=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
