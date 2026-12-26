"""Secret redaction shared by the miner and the linter. Stdlib only."""
import re

# (name, pattern). Patterns with a group named "v" or "w" redact only that group.
PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{30,}")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("slack-token", re.compile(r"\b(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}")),
    ("stripe-key", re.compile(r"\b[rsp]k_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer", re.compile(r"(?i)\bbearer\s+(?P<v>[A-Za-z0-9._~+/=-]{16,})")),
    ("url-credentials", re.compile(r"://[^/\s:@]*:(?P<v>(?!\[REDACTED\])[^/\s@]+)@")),
    ("url-token", re.compile(r"://(?P<v>[^/\s:@]{20,})@")),
    ("curl-user", re.compile(r"""\bcurl\b[^\n]{0,300}?\s(?:-u|--user)[ =]?["']?[^\s:"']+:(?P<v>(?!\[REDACTED\])[^\s"']+)""")),
    # --password value (the --password=value form is a secret-assignment)
    ("secret-flag", re.compile(
        r"(?i)--[\w-]{0,30}?(?:api-?key|secret|token|passw(?:or)?d|pwd|private-key|access-key)[ \t]+"
        r"""(?P<v>"[^"\n]{4,}"|'[^'\n]{4,}'|(?!-|\$\(|\$\{|<|\[REDACTED\])[^\s"',;]{4,})""")),
    # KEY=value / key: value where the key name looks secret (.env lines, configs, CLI flags).
    # Not: shell substitutions, <placeholders>, values already masked, or code calls like f(x).
    # Unquoted values of 4-5 characters need a digit, so prose like "token: stop" is left alone.
    ("secret-assignment", re.compile(
        r"(?i)(?:api[_-]?key|secret|token|passw(?:or)?d|pwd|private[_-]?key|access[_-]?key)[A-Z0-9_]{0,40}"
        r"""(?:\\?["'])?\s*(?::=|[:=])\s*(?:(?P<v>(?!["'](?:\$\(|\$\{|<|\[REDACTED\]))(?:"[^"\n]{4,}"|'[^'\n]{4,}'))|"""
        r"""(?:\\?["'])?(?P<w>(?!\$\(|\$\{|<|\*\*\*|\[REDACTED\]|[\w.]*\()"""
        r"""(?:[^\s"',;]{6,}|(?=[^\s"',;]*\d)[^\s"',;]{4,5})))""")),
]

MASK = "[REDACTED]"


# Values that are clearly not a real secret. Only the linter uses this; redact() masks them anyway.
PLACEHOLDER = re.compile(
    r"(?i)your[\w-]*|\$\w+|\{\{.*|x{3,}|\*+|\.{3,}|(?:process\.env|os\.environ)\b.*|"
    r"required|optional|string|none|null|true|false|missing|invalid|expired|example|changeme|placeholder|redacted")


def _span(m):
    """(start, end) of the secret part of a match."""
    for g in ("v", "w"):
        if m.re.groupindex.get(g) and m.group(g):
            return m.span(g)
    return m.span()


def _is_placeholder(name, m):
    s, e = _span(m)
    val = m.string[s:e].strip("\"'`.,;:)]}\\")
    if PLACEHOLDER.fullmatch(val) or "…" in val or "..." in m.string[s:e]:  # sk-abc... is cut short
        return True
    if name == "secret-flag":  # prose: "pass --token when needed"
        return not re.search(r"\d", val)
    # max_tokens: 100000 is a limit and 'tokens': some_variable is code
    return bool(re.match(r"(?i)tokens\b", m.group(0)) and re.fullmatch(r"[\d_]+k?|[a-z_]+(?:\.[a-z_]+)*", val))


def find_secrets(text):
    """Return the names of the secret patterns found in text, ignoring obvious placeholders."""
    if not text:
        return []
    return [name for name, pat in PATTERNS
            if any(not _is_placeholder(name, m) for m in pat.finditer(text))]


def redact(text):
    """Replace every known secret format in text with [REDACTED]."""
    if not text:
        return text

    def sub(m):
        s, e = _span(m)
        return m.group(0)[: s - m.start()] + MASK + m.group(0)[e - m.start():]

    for _, pat in PATTERNS:
        text = pat.sub(sub, text)
    return text
