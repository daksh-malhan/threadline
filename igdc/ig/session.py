from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

class SessionMissing(Exception):
    """No session file. Run: uv run python -m igdc.ig.session login"""

class SessionInvalid(Exception):
    """Session file exists but Instagram rejected it. Re-run login."""

def _default_factory():
    from instagrapi import Client
    return Client()

def load_session(path: Path, username: str, client_factory: Callable[[], object] = _default_factory):
    """Load a saved session. NEVER regenerates device settings — a changed
    device fingerprint is the fastest way to get an account challenged."""
    path = Path(path)
    if not path.exists():
        raise SessionMissing(f"No session at {path}. Run: uv run python -m igdc.ig.session login")
    client = client_factory()
    client.load_settings(str(path))
    try:
        client.account_info()
    except Exception as exc:
        raise SessionInvalid(f"Saved session rejected by Instagram: {exc}") from exc
    log.info("instagram session loaded for %s", username)
    return client

def interactive_login(path: Path, username: str, password: str, verification_code: str = ""):
    """One-time interactive login. Writes session.json with mode 600."""
    from instagrapi import Client
    client = Client()
    path = Path(path)
    if path.exists():
        # Reuse the existing device fingerprint rather than minting a new one.
        client.load_settings(str(path))
        device = client.get_settings().get("device_settings")
        uuids = client.get_settings().get("uuids")
        client.set_settings({"device_settings": device, "uuids": uuids})
    client.login(username, password, verification_code=verification_code)
    client.dump_settings(str(path))
    os.chmod(path, 0o600)
    log.info("session written to %s", path)
    return client

if __name__ == "__main__":  # uv run python -m igdc.ig.session login
    import getpass, sys
    from dotenv import load_dotenv
    from igdc.config import load_config
    load_dotenv()
    cfg = load_config(os.environ)
    if len(sys.argv) < 2 or sys.argv[1] != "login":
        print("usage: python -m igdc.ig.session login"); raise SystemExit(2)
    pw = getpass.getpass(f"Instagram password for {cfg.ig_username}: ")
    code = input("2FA code (blank if none): ").strip()
    interactive_login(cfg.session_path, cfg.ig_username, pw, code)
    print(f"OK — session saved to {cfg.session_path}")
