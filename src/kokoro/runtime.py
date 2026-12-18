"""Paths and identifiers shared by the launcher, runtime and Codex client."""

import hashlib
import os
import re
import uuid
from pathlib import Path

MODULES = Path(__file__).resolve().parents[1]
PROJECT = MODULES.parent
# Checkouts keep their existing portable Space layout. Wheels contain only defaults.
BUNDLED = MODULES / "kokoro/_defaults"
SHARED = BUNDLED if BUNDLED.is_dir() else PROJECT / "shared"
DATA = Path.home() / ".local/share/kokoro" if SHARED == BUNDLED else SHARED
WEB_VERSION = "0.12.0"


def uid():
    return uuid.uuid4().hex


def space_dir(workdir):
    key = hashlib.sha256(os.fsencode(workdir.resolve())).hexdigest()[:24]
    return Path(os.getenv("KOKORO_SPACES", DATA / "state/spaces")).expanduser().resolve() / key


def public_dir(workdir):
    private = space_dir(workdir)
    base = private.parent / "public" if os.getenv("KOKORO_SPACES") else DATA / "spaces"
    name = re.sub(r"[^\w.-]", "_", workdir.resolve().name)[:48] or "root"
    return base / f"{name}-{private.name[:10]}"
