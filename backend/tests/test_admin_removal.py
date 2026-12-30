from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from app.routers import admin


def test_removal_requires_preview_and_handles_storage(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(admin, "get_supabase_client", lambda: client)
    team, pid = uuid4(), uuid4()
    user = {"id": str(uuid4()), "role": "admin", "roles": ["admin"]}
    settings = SimpleNamespace(auth_mode="supabase")
    def call(**args):
        return admin.participant_removal(team, admin.ParticipantRemoval(**args), settings, user)

    with pytest.raises(HTTPException):
        call(action="delete", participant_id=pid)
    with pytest.raises(HTTPException):
        call(action="force_delete", participant_id=pid, email="test@example.org", revision="rev", phrase="DELETE")
    client.rpc.assert_not_called()
    client.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [{"participant_id":str(pid)}]
    rpc = client.rpc.return_value.execute.return_value
    rpc.data = {"id": str(pid)}
    assert call(action="preview") == {"members":[rpc.data]}
    assert "confirmation" not in client.rpc.call_args.args[1]
    client.storage.from_.assert_not_called()
    key = "sb-" + "a"*32 + "_test.pdf"
    rpc.data = {"deleted":True,"receipt":str(uuid4()),"files":[key]}
    remove = client.storage.from_.return_value.remove
    remove.side_effect = RuntimeError()
    args = dict(action="delete",participant_id=pid,email="test@example.org",revision="rev")
    assert call(**args)["cleanupPending"]
    remove.side_effect = None
    remove.return_value = [{"name":key}]
    assert not call(**args)["cleanupPending"]
    assert not call(**{**args, "action":"force_delete", "phrase":"FORCE DELETE"})["cleanupPending"]
    assert client.rpc.call_args.args[0] == "admin_force_delete_participant"
    assert client.rpc.call_args.args[1]["phrase"] == "FORCE DELETE"
    remove.reset_mock()
    rpc.data["files"] = ["../external"]
    assert call(**args)["cleanupPending"]
    remove.assert_not_called()
    user.update(role="participant",roles=["participant"])
    with pytest.raises(HTTPException):
        call(**args)
