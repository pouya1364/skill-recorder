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
from skill_recorder import lint_skill, mine_sessions  # noqa: E402

# --- real data -------------------------------------------------------------
test_mine.MinerTest.setUpClass()
cand = test_mine.MinerTest.report["candidates"][0]
table_lines = mine_sessions.table(test_mine.MinerTest.report).splitlines()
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


def typed(cmd):
    for n in range(8, len(cmd), 10):
        render(L + [("$ " + cmd[:n] + "▌", USER, True)], 120)
    add("$ " + cmd, USER, True)
    render(L, 700)


typed("skill-recorder mine --table")
for ln in table_lines:
    add("  " + (ln if len(ln) < 92 else ln[:89] + "..."), DIM if ln.startswith(("#", "|", " ")) else FG)
render(L, 3000)
add()
typed("cat deploy-staging/SKILL.md")
for ln in [x for x in draft.splitlines() if x.strip()][:10]:
    add("  " + (ln if len(ln) < 92 else ln[:89] + "..."), DIM if ln.startswith(("---", "name", "description")) else FG)
render(L, 2600)
add()
typed("skill-recorder lint deploy-staging/SKILL.md")
add("  " + lint_line, OK, True)
render(L, 3500)

out = os.path.join(REPO, "docs", "demo.gif")
os.makedirs(os.path.dirname(out), exist_ok=True)
pal = [f.convert("P", palette=Image.ADAPTIVE, colors=128) for f in frames]
pal[0].save(out, save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)
print(out, os.path.getsize(out), "bytes,", len(frames), "frames; candidate:", json.dumps(cand["title_guess"]), "| lint:", lint_line)
