import json
import pytest
from igdc.ig.session import load_session, SessionMissing, SessionInvalid

class FakeClient:
    def __init__(self):
        self.settings = {}
        self.loaded = None
        self.logged_in_user = None
    def load_settings(self, path):
        self.loaded = path
        self.settings = json.loads(open(path).read())
    def get_settings(self):
        return self.settings
    def account_info(self):
        if not self.settings.get("device_settings"):
            raise Exception("login_required")
        return {"username": "me"}

def test_missing_session_file_raises_session_missing(tmp_path):
    with pytest.raises(SessionMissing):
        load_session(tmp_path / "nope.json", "me", client_factory=FakeClient)

def test_valid_session_file_is_loaded(tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"device_settings": {"model": "x"}, "uuids": {}}))
    client = load_session(path, "me", client_factory=FakeClient)
    assert client.loaded == str(path)

def test_unusable_session_raises_session_invalid(tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"device_settings": {}}))
    with pytest.raises(SessionInvalid):
        load_session(path, "me", client_factory=FakeClient)
