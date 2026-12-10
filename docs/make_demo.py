"""Render docs/demo.gif from real skill-recorder output on the synthetic test fixtures (no user data).

Dev-only: needs Pillow and macOS Menlo (`pip install pillow; python docs/make_demo.py`)."""
import contextlib
import io
import json
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(REPO, "src"), os.path.join(REPO, "tests")]
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import test_lint  # noqa: E402
import test_mine  # noqa: E402
from skill_recorder import lint_skill  # noqa: E402

# --- real data -------------------------------------------------------------
test_mine.MinerTest.setUpClass()
cand = test_mine.MinerTest.report["candidates"][0]
test_mine.MinerTest.tearDownClass()
draft = test_lint.GOOD.replace("2. Run `./scripts/deploy.sh staging`.\n", "2. Run `./scripts/deploy.sh staging`.\n3. Run `./scripts/smoke.sh staging` and check it passes.\n")
assert "smoke.sh" in draft
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "SKILL.md")
    open(p, "w").write(draft)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        lint_skill.main([p])
lint_line = buf.getvalue().splitlines()[0].replace(p, "deploy-staging/SKILL.md")

# --- drawing ---------------------------------------------------------------
W, H, PAD, LH = 900, 520, 26, 22
FONT = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 15)
BOLD = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 15, index=1)
BG, FG, DIM, USER, ACC, OK, RED = (24, 27, 34), (220, 223, 228), (125, 132, 145), (130, 190, 255), (229, 72, 77), (110, 200, 120), (229, 72, 77)

frames, durations = [], []


def render(lines, ms):
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, W - 1, 34], 0, fill=(34, 38, 47))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        dr.ellipse([16 + i * 20, 12, 28 + i * 20, 24], fill=c)
    dr.text((W // 2, 17), "skill-recorder demo  ·  sample data", font=FONT, fill=DIM, anchor="mm")
    y = 34 + PAD // 2
    for text, color, bold in lines[-20:]:
        dr.text((PAD, y), text, font=BOLD if bold else FONT, fill=color)
        y += LH
    frames.append(im)
    durations.append(ms)


L = []  # (text, color, bold)


def add(text="", color=FG, bold=False):
    L.append((text, color, bold))


prompt = "what do I keep repeating in this project?"
for n in (8, 20, 32, len(prompt)):
    render(L + [("> " + prompt[:n] + ("▌" if n < len(prompt) else ""), USER, True)], 120)
add("> " + prompt, USER, True)
add()
add("● skill-recorder  mine  (this project, last 60 days)", ACC, True)
render(L, 900)
add()
add("  #   title                      count  sessions  last seen", DIM)
add("  %-3s %-26s %5d  %8d  %s" % ("1", cand["title_guess"], cand["count"], len(cand["sessions"]), cand["last_seen"]))
add("      steps: " + " → ".join(s.split(":", 1)[-1] for s in cand["typical_tool_sequence"] if s not in ("Read", "Edit")), DIM)
add()
add("  Which one should I record?")
render(L, 2200)
add("> 1", USER, True)
add()
add("● drafting deploy-staging/SKILL.md", ACC, True)
render(L, 900)
body = [ln for ln in draft.splitlines() if ln.strip()][:10]
for ln in body:
    add("  " + (ln if len(ln) < 98 else ln[:95] + "..."), FG if not ln.startswith(("---", "name", "description")) else DIM)
render(L, 2600)
add()
add("● skill-recorder  lint", ACC, True)
render(L, 700)
add("  " + lint_line, OK, True)
render(L, 1600)
add()
add("  Save to ~/.claude/skills/deploy-staging/SKILL.md?  (only after you approve)")
render(L, 3500)

out = os.path.join(REPO, "docs", "demo.gif")
os.makedirs(os.path.dirname(out), exist_ok=True)
pal = [f.convert("P", palette=Image.ADAPTIVE, colors=128) for f in frames]
pal[0].save(out, save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)
print(out, os.path.getsize(out), "bytes,", len(frames), "frames; candidate:", json.dumps(cand["title_guess"]), "| lint:", lint_line)
