"""File access for the tools: project-only, no secrets, no overwrites."""

import os
import re
from fnmatch import fnmatch
from pathlib import Path

# Larger than what fits in local-codegen's 65,536-token context. The gateway
# enforces the real limit; this only avoids loading huge files.
MAX_TOTAL_BYTES = 400_000

SECRET_NAMES = (
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks",
    "id_rsa*", "id_ed25519*", "id_ecdsa*", ".netrc", ".npmrc", ".pypirc",
    ".git-credentials", ".htpasswd", "*.tfstate", "*.tfvars",
)
ENV_TEMPLATES = (".env.example", ".env.sample", ".env.template")
# Names that suggest secrets, blocked only for data files so that code such as
# tokenizer.py stays readable.
SECRET_WORDS = ("secret", "credential", "token", "password")
DATA_SUFFIXES = ("", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".txt")
BLOCKED_DIRS = {".git", ".ssh", ".aws", ".gnupg", ".kube", ".docker"}


class FileAccessError(Exception):
    """A path the tools refuse to touch. The message is shown to Claude."""


def project_root() -> Path:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()
    if Path.home().resolve().is_relative_to(root):
        raise FileAccessError(
            f"File access is off because the project is {root}, which contains the "
            "whole home directory. Start Claude Code inside a project."
        )
    return root


def _resolve(root: Path, path: str) -> Path:
    resolved = (root / path).resolve()  # follows symlinks and ..
    if not resolved.is_relative_to(root):
        raise FileAccessError(f"{path} is outside the project ({root}).")
    return resolved


def _is_secret(path: Path) -> bool:
    name = path.name.lower()
    if name in ENV_TEMPLATES:
        return False
    if any(fnmatch(name, pattern) for pattern in SECRET_NAMES):
        return True
    return path.suffix.lower() in DATA_SUFFIXES and any(w in name for w in SECRET_WORDS)


def read_files(paths: list[str]) -> dict[str, str]:
    """Return each file's text, keyed by its path in the project."""
    root = project_root()
    total = 0
    contents = {}
    for path in paths:
        resolved = _resolve(root, path)
        relative = resolved.relative_to(root)
        if _is_secret(resolved) or BLOCKED_DIRS & set(relative.parts):
            raise FileAccessError(f"{path} may hold secrets, so it can't be read.")
        if not resolved.is_file():
            raise FileAccessError(f"{path} is not a file.")
        total += resolved.stat().st_size
        if total > MAX_TOTAL_BYTES:
            raise FileAccessError(
                f"The files total more than {MAX_TOTAL_BYTES:,} bytes. "
                "Pass fewer files, or save a filtered part to a file first."
            )
        data = resolved.read_bytes()
        if b"\0" in data:
            raise FileAccessError(f"{path} is a binary file.")
        contents[str(relative)] = data.decode("utf-8", errors="replace")
    return contents


def as_prompt(contents: dict[str, str]) -> str:
    return "\n\n".join(f"=== FILE: {path} ===\n{text}" for path, text in contents.items())


def locate_quotes(answer: str, contents: dict[str, str], max_lines: int = 5) -> str:
    """Look up each `quoted` passage of the answer in the files.

    The model quotes accurately but gets line numbers wrong, so the server finds them.
    """
    # Short quotes are mostly names, which match all over the place.
    quotes = dict.fromkeys(q.strip() for q in re.findall(r"`([^`\n]+)`", answer))
    quotes = [q for q in quotes if len(q) >= 12 and q not in contents]
    if not quotes:
        return "No quotes to check, so nothing in this answer was verified."
    out = ["Quotes checked against the files:"]
    for quote in quotes:
        hits = [
            f"{path}:{n}"
            for path, text in contents.items()
            for n, line in enumerate(text.splitlines(), 1)
            if quote in line
        ]
        more = f" and {len(hits) - max_lines} more" if len(hits) > max_lines else ""
        where = ", ".join(hits[:max_lines]) + more if hits else "NOT FOUND, don't trust it"
        out.append(f"- `{quote}`: {where}")
    return "\n".join(out)


def check_output_path(path: str) -> Path:
    """Validate a path for a new file before any model time is spent on it."""
    root = project_root()
    resolved = _resolve(root, path)
    if _is_secret(resolved) or any(
        part.startswith(".") for part in resolved.relative_to(root).parts
    ):
        raise FileAccessError(f"{path} is a hidden or secret path, so it can't be written.")
    if resolved.exists():
        raise FileAccessError(f"{path} already exists. This tool only creates new files.")
    if not resolved.parent.is_dir():
        raise FileAccessError(f"The folder for {path} doesn't exist.")
    return resolved


def write_new_file(path: Path, text: str) -> None:
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(text.rstrip("\n") + "\n")
    except FileExistsError as e:
        raise FileAccessError(f"{path} already exists. This tool only creates new files.") from e
