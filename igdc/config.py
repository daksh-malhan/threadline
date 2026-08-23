from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

class ConfigError(Exception):
    """Configuration is missing or malformed. Raised at boot, never at runtime."""

@dataclass(frozen=True)
class Config:
    discord_token: str
    guild_id: int
    inbox_channel_id: int
    control_channel_id: int
    owner_user_id: int
    ig_username: str
    db_path: Path
    session_path: Path
    log_dir: Path
    media_cache_dir: Path
    poll_active: tuple[float, float]
    poll_idle: tuple[float, float]
    active_window_seconds: float
    min_call_gap_seconds: float
    inbox_thread_limit: int
    sidebar_threads: int
    backfill_messages: int
    catchup_cap_per_thread: int
    attachment_limit_bytes: int
    sends_per_hour: int
    new_convos_per_day: int
    log_level: str

def _req(env: Mapping[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise ConfigError(f"Missing required config key: {key} (see .env.example)")
    return value

def _int(env: Mapping[str, str], key: str, default: int | None = None) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        if default is None:
            raise ConfigError(f"Missing required config key: {key} (see .env.example)")
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"Config key {key} must be an integer, got {raw!r}") from exc

def _float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"Config key {key} must be a number, got {raw!r}") from exc

def load_config(env: Mapping[str, str]) -> Config:
    return Config(
        discord_token=_req(env, "DISCORD_TOKEN"),
        guild_id=_int(env, "DISCORD_GUILD_ID"),
        inbox_channel_id=_int(env, "INBOX_CHANNEL_ID"),
        control_channel_id=_int(env, "CONTROL_CHANNEL_ID"),
        owner_user_id=_int(env, "OWNER_USER_ID"),
        ig_username=_req(env, "IG_USERNAME"),
        db_path=Path(env.get("DB_PATH", "./igdc.sqlite3")),
        session_path=Path(env.get("SESSION_PATH", "./session.json")),
        log_dir=Path(env.get("LOG_DIR", "./logs")),
        media_cache_dir=Path(env.get("MEDIA_CACHE_DIR", "./media_cache")),
        poll_active=(_float(env, "POLL_ACTIVE_MIN", 8.0), _float(env, "POLL_ACTIVE_MAX", 12.0)),
        poll_idle=(_float(env, "POLL_IDLE_MIN", 90.0), _float(env, "POLL_IDLE_MAX", 150.0)),
        active_window_seconds=_float(env, "ACTIVE_WINDOW_SECONDS", 300.0),
        min_call_gap_seconds=_float(env, "MIN_CALL_GAP_SECONDS", 1.2),
        inbox_thread_limit=_int(env, "INBOX_THREAD_LIMIT", 20),
        sidebar_threads=_int(env, "SIDEBAR_THREADS", 5),
        backfill_messages=_int(env, "BACKFILL_MESSAGES", 25),
        catchup_cap_per_thread=_int(env, "CATCHUP_CAP_PER_THREAD", 50),
        attachment_limit_bytes=_int(env, "DISCORD_ATTACHMENT_LIMIT_MB", 8) * 1024 * 1024,
        sends_per_hour=_int(env, "SENDS_PER_HOUR", 30),
        new_convos_per_day=_int(env, "NEW_CONVOS_PER_DAY", 3),
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
    )

if __name__ == "__main__":  # python -m igdc.config
    import os, sys
    from dotenv import load_dotenv
    load_dotenv()
    try:
        cfg = load_config(os.environ)
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print("config OK")
    for field, value in cfg.__dict__.items():
        shown = "***" if "token" in field else value
        print(f"  {field} = {shown}")
