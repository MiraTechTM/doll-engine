"""Where speech looks. This package is the engine. The client and the assets are siblings.

Chatterbox lives here, inside the engine. It is the voice. Cache and other
files this process creates go under the launching user's home, never under ROOT.
"""

import os
from pathlib import Path

SPEECH = Path(__file__).resolve().parent
ENGINE = SPEECH.parent
ROOT = ENGINE.parent
CLIENT = ROOT / "doll"
ASSETS = ROOT / "doll-assets"


def user_cache() -> Path:
    """$DOLL_CACHE, else $XDG_CACHE_HOME/MiraTech/Doll, else ~/.cache/MiraTech/Doll."""
    root = os.environ.get("DOLL_CACHE")
    if root:
        return Path(root)
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "MiraTech" / "Doll"


def zonos_dir() -> Path:
    """Zonos3-Mini stays with the client. The studio also passes DOLL_ZONOS."""
    return CLIENT / ".tools" / "ZONOS3-Mini" / "servers" / "ggml"
