import pytest
from igdc.config import load_config, ConfigError

BASE = {
    "DISCORD_TOKEN": "t", "DISCORD_GUILD_ID": "1", "INBOX_CHANNEL_ID": "2",
    "CONTROL_CHANNEL_ID": "3", "OWNER_USER_ID": "4", "IG_USERNAME": "me",
}

def test_load_config_applies_defaults():
    cfg = load_config(BASE)
    assert cfg.owner_user_id == 4
    assert cfg.backfill_messages == 25
    assert cfg.poll_active == (8.0, 12.0)

def test_missing_required_key_names_the_key():
    with pytest.raises(ConfigError) as exc:
        load_config({k: v for k, v in BASE.items() if k != "DISCORD_TOKEN"})
    assert "DISCORD_TOKEN" in str(exc.value)

def test_non_numeric_id_is_rejected():
    with pytest.raises(ConfigError) as exc:
        load_config({**BASE, "OWNER_USER_ID": "not-a-number"})
    assert "OWNER_USER_ID" in str(exc.value)


def test_inbox_thread_limit_defaults_and_overrides():
    """How many conversations the poller mirrors at all — the top N by activity."""
    from igdc.config import load_config
    base = {
        "DISCORD_TOKEN": "t", "DISCORD_GUILD_ID": "1", "INBOX_CHANNEL_ID": "2",
        "CONTROL_CHANNEL_ID": "3", "OWNER_USER_ID": "4", "IG_USERNAME": "me",
    }
    assert load_config(base).inbox_thread_limit == 20
    assert load_config({**base, "INBOX_THREAD_LIMIT": "10"}).inbox_thread_limit == 10
