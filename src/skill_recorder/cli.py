"""`skill-recorder mine ...` / `skill-recorder lint ...`."""
import sys

from . import __version__, lint_skill, mine_sessions

COMMANDS = {"mine": mine_sessions.main, "lint": lint_skill.main}
USAGE = """usage: skill-recorder {mine,lint} [options]

  mine   rank repeated workflows in ~/.claude/projects transcripts (JSON on stdout)
  lint   score a SKILL.md 0-100; exit 1 below --min-score

Run `skill-recorder <command> -h` for options."""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-V", "--version"):
        print("skill-recorder", __version__)
        return 0
    if not argv or argv[0] not in COMMANDS:
        print(USAGE, file=sys.stderr if argv and argv[0] not in ("-h", "--help") else sys.stdout)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    return COMMANDS[argv[0]](argv[1:])
