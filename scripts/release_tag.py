"""Tag the head of the main branch as the SDK release and push the tag.

Run by the `release-tag` Bitbucket pipeline, which starts from a fresh clone.
The tag is `v<__version__>`, read from `src/mailchannels/version.py`. The
script refuses to tag unless all of these hold:

- `__version__` is `X.Y.Z`, because the release workflow on the GitHub mirror
  ignores any other tag;
- the checked-out commit is the head of the `main` branch on the remote;
- the version is higher than every release tag on the remote, because the
  release workflow only publishes the highest tag.

Pushing the tag is what starts a release; see docs/DEVELOPMENT.md. Any failure
is logged and exits non-zero, so the pipeline fails.
"""

from __future__ import annotations

import logging
import re
import runpy
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "src" / "mailchannels" / "version.py"
REMOTE = "origin"
MAIN_BRANCH = "main"
_RELEASE_VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


class ReleaseTagError(RuntimeError):
    """Raised when the checked-out commit must not be tagged as a release."""


def main() -> int:
    """Create and push the release tag, logging the reason if it cannot."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        tag = _tag_release()
    except (ReleaseTagError, subprocess.CalledProcessError, OSError) as error:
        logger.error("Release tag was not pushed: %s", error)
        return 1
    logger.info("Pushed %s", tag)
    return 0


def _tag_release() -> str:
    """Tag the head of main with the SDK version, push it, and return the tag."""
    version = _sdk_version()
    tag = f"v{version}"
    logger.info("Tagging the checked-out commit as %s", tag)
    _require_main_head()
    _require_newer_than_remote_tags(version)
    _git("tag", "-a", tag, "-m", f"Release {tag}")
    _git("push", REMOTE, f"refs/tags/{tag}")
    return tag


def _sdk_version() -> str:
    """Return `__version__` from the SDK version module, which must be X.Y.Z."""
    version = runpy.run_path(str(VERSION_FILE)).get("__version__")
    if not isinstance(version, str) or not _RELEASE_VERSION.fullmatch(version):
        raise ReleaseTagError(
            f"__version__ {version!r} in {VERSION_FILE} is not X.Y.Z; the "
            "release workflow only publishes vX.Y.Z tags."
        )
    return version


def _require_main_head() -> None:
    """Raise unless the checked-out commit is the head of the remote main branch."""
    _git("fetch", "--no-tags", REMOTE, MAIN_BRANCH)
    checked_out = _git("rev-parse", "HEAD")
    main_head = _git("rev-parse", "FETCH_HEAD")
    if checked_out != main_head:
        raise ReleaseTagError(
            f"The checked-out commit ({checked_out[:12]}) is not the head of "
            f"{REMOTE}/{MAIN_BRANCH} ({main_head[:12]}); run the pipeline on "
            f"{MAIN_BRANCH}."
        )


def _require_newer_than_remote_tags(version: str) -> None:
    """Raise unless the version is higher than every release tag on the remote."""
    listing = _git("ls-remote", "--refs", "--tags", REMOTE, "refs/tags/v*")
    names = [line.rpartition("refs/tags/v")[2] for line in listing.splitlines()]
    released = [name for name in names if _RELEASE_VERSION.fullmatch(name)]
    if not released:
        return
    latest = max(released, key=_version_key)
    if _version_key(version) <= _version_key(latest):
        raise ReleaseTagError(
            f"v{version} is not higher than v{latest}, the latest release tag "
            f"on {REMOTE}; bump __version__ to release again."
        )


def _version_key(version: str) -> tuple[int, ...]:
    """Return the numeric parts of an X.Y.Z version for comparison."""
    return tuple(int(part) for part in version.split("."))


def _git(*args: str) -> str:
    """Run a Git command in the repository root and return its output."""
    result = subprocess.run(
        ["git", *args], cwd=ROOT, check=True, text=True, stdout=subprocess.PIPE
    )
    return result.stdout.strip()


if __name__ == "__main__":
    raise SystemExit(main())
