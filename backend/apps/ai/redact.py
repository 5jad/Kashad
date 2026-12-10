"""Design §9.2: a diff goes to Claude without secret files and without secret-looking values."""

import re

SECRET_FILE = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|.*\.p12|.*\.pfx|id_rsa.*|id_ed25519.*|\.npmrc|\.pypirc|"
    r"credentials(\.json)?|secrets?\.(json|ya?ml|toml)|.*\.keystore)$",
    re.IGNORECASE,
)
SECRET_VALUE = re.compile(
    r"(sk-ant-[\w-]{10,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[\w]{20,}|AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|re_[A-Za-z0-9]{20,})"
)
ASSIGNMENT = re.compile(
    r"""((?:password|passwd|secret|api[_-]?key|token|private[_-]?key)\w*\s*[:=]\s*)(['"]?)[^\s'"]{6,}\2""",
    re.IGNORECASE,
)


def split_files(diff: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?m)^(?=diff --git )", diff)
    out = []
    for part in parts:
        if not part.strip():
            continue
        m = re.match(r"diff --git a/(\S+) b/(\S+)", part)
        out.append((m.group(2) if m else "?", part))
    return out


def clean(diff: str) -> tuple[str, list[str]]:
    """Returns the diff that may be sent, and the files left out of it."""
    kept, skipped = [], []
    for path, chunk in split_files(diff):
        if SECRET_FILE.search(path):
            skipped.append(path)
            continue
        chunk = SECRET_VALUE.sub("[REDACTED]", chunk)
        chunk = ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]{m.group(2)}", chunk)
        kept.append(chunk)
    return "".join(kept), skipped
