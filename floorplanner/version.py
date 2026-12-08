"""A running-code identity string for the UI corner badge.

Answers one question at a glance: *which code am I actually running?* -- the
git branch, the short HEAD, a `*` when the working tree is dirty, and a
content fingerprint (`code:xxxxxx`) over the package's `.py` files that changes
whenever ANY source changes, so an uncommitted edit is still distinguishable
from the last commit. Pure + Qt-free (the UI wraps it in a QLabel); every
lookup is best-effort and never raises -- a missing git or a read error just
drops that field.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PKG_DIR = Path(__file__).resolve().parent


def _git(root: Path, *args: str) -> str | None:
    """Run a git command under `root`, returning stripped stdout or None.
    Never raises -- no git, not a repo, or a slow call all yield None."""
    try:
        out = subprocess.run(
            ["git", *args], cwd=str(root), capture_output=True,
            text=True, timeout=3.0,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def code_fingerprint(pkg_dir: Path = _PKG_DIR) -> str:
    """A short hex digest over the CONTENTS of every `.py` under the package,
    sorted by path. Changes on any source edit -- committed or not -- so the
    badge tracks the live tree, not just the last commit. Empty string if the
    directory cannot be walked."""
    h = hashlib.sha1()
    try:
        for p in sorted(pkg_dir.rglob("*.py")):
            try:
                h.update(p.relative_to(pkg_dir).as_posix().encode("utf-8"))
                h.update(p.read_bytes())
            except OSError:
                continue
    except OSError:
        return ""
    return h.hexdigest()[:6]


def version_info(root: Path = _REPO_ROOT, pkg_dir: Path = _PKG_DIR) -> dict:
    """The fields behind the badge: branch, commit (short), dirty (bool), uid
    (code fingerprint). Any field may be None/'' when it cannot be read."""
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    commit = _git(root, "rev-parse", "--short", "HEAD")
    status = _git(root, "status", "--porcelain")
    dirty = bool(status) if status is not None else False
    return {
        "branch": branch,
        "commit": commit,
        "dirty": dirty,
        "uid": code_fingerprint(pkg_dir),
    }


def version_label(root: Path = _REPO_ROOT, pkg_dir: Path = _PKG_DIR) -> str:
    """A one-line badge, e.g. `soundscape-s1 @ 0067b23* | code:ab12cd`. ASCII
    only (the console is cp1252). Parts that cannot be read are dropped rather
    than shown blank."""
    info = version_info(root, pkg_dir)
    parts = []
    head = info["branch"] or "?"
    if info["commit"]:
        head = f"{head} @ {info['commit']}"
    if info["dirty"]:
        head += "*"
    parts.append(head)
    if info["uid"]:
        parts.append(f"code:{info['uid']}")
    return "  |  ".join(parts)
