import base64
import pytest
from starlette.testclient import TestClient

import app.database as db_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, new_id, utc_now_iso  # noqa: E402
from tests.test_websocket_realtime import SyncAwareFakeCollection  # noqa: E402
from tests.test_risk_prediction import RiskFakeDB  # noqa: E402


class CommFakeCollection(SyncAwareFakeCollection):
    async def delete_many(self, query):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._matches(d, query)]
        return type("Res", (), {"deleted_count": before - len(self.docs)})()

    async def update_many(self, query, update):
        count = 0
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                if "$set" in update:
                    self.docs[idx].update(dict(update["$set"]))
                if "$addToSet" in update:
                    for k, v in update["$addToSet"].items():
                        arr = list(self.docs[idx].get(k) or [])
                        if v not in arr:
                            arr.append(v)
                        self.docs[idx][k] = arr
                count += 1
        return type("Res", (), {"matched_count": count, "modified_count": count})()


class CommFakeDB(RiskFakeDB):
    def __init__(self):
        super().__init__()
        for attr in (
            "users",
            "projects",
            "project_requests",
            "project_briefs",
            "deliverables",
            "clarifications",
            "feature_proposals",
            "scope_versions",
            "estimation_configs",
            "project_estimates",
            "activity_logs",
            "notifications",
            "risk_configs",
            "project_risk_assessments",
            "project_risk_actions",
        ):
            setattr(self, attr, CommFakeCollection())
        self.project_messages = CommFakeCollection()
        self.project_ideas = CommFakeCollection()


@pytest.fixture
def comm_env():
    fake_db = CommFakeDB()
    now = utc_now_iso()

    fl_id = new_id()
    cl_id = new_id()
    outsider_id = new_id()
    pid = new_id()

    fake_db.users.docs.extend(
        [
            {
                "id": fl_id,
                "name": "Freelancer Maya",
                "email": "maya@dev.com",
                "password_hash": hash_password("Pass123!"),
                "role": "freelancer",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": cl_id,
                "name": "Client Rohan",
                "email": "rohan@client.com",
                "password_hash": hash_password("Pass123!"),
                "role": "client",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": outsider_id,
                "name": "Unauthorized Eve",
                "email": "eve@other.com",
                "password_hash": hash_password("Pass123!"),
                "role": "client",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    fake_db.projects.docs.append(
        {
            "id": pid,
            "name": "E-Commerce Portal",
            "client_name": "Client Rohan",
            "client_email": "rohan@client.com",
            "client_id": cl_id,
            "freelancer_id": fl_id,
            "freelancer_name": "Freelancer Maya",
            "description": "Online store build",
            "currency": "₹",
            "original_budget": 50000.0,
            "budget": 50000.0,
            "original_duration_days": 30,
            "duration_days": 30,
            "original_deadline": "2026-12-30",
            "deadline": "2026-12-30",
            "status": "active",
            "initial_scope_status": "approved",
            "current_version": 1,
            "created_at": now,
            "updated_at": now,
        }
    )

    app.dependency_overrides[db_mod.get_db] = lambda: fake_db
    with TestClient(app) as tc:
        fl_token = create_access_token(fl_id, "maya@dev.com", "freelancer")
        cl_token = create_access_token(cl_id, "rohan@client.com", "client")
        out_token = create_access_token(outsider_id, "eve@other.com", "client")
        yield {
            "tc": tc,
            "db": fake_db,
            "pid": pid,
            "fl_id": fl_id,
            "cl_id": cl_id,
            "fl_token": fl_token,
            "cl_token": cl_token,
            "fl_headers": {"Authorization": f"Bearer {fl_token}"},
            "cl_headers": {"Authorization": f"Bearer {cl_token}"},
            "out_headers": {"Authorization": f"Bearer {out_token}"},
        }
    app.dependency_overrides.clear()


def test_two_way_messaging_attachments_unread_notifications_and_ws(comm_env):
    tc = comm_env["tc"]
    pid = comm_env["pid"]

    # Unauthorized user blocked from messages, attachments, and inbox visibility
    assert tc.get(f"/api/projects/{pid}/messages", headers=comm_env["out_headers"]).status_code == 403
    assert (
        tc.post(
            f"/api/projects/{pid}/messages",
            json={"content": "Hi"},
            headers=comm_env["out_headers"],
        ).status_code
        == 403
    )

    # Validation: empty message rejected
    assert (
        tc.post(
            f"/api/projects/{pid}/messages",
            json={"content": "   ", "attachments": []},
            headers=comm_env["fl_headers"],
        ).status_code
        == 422
    )

    # Validation: executable file rejected
    bad_b64 = base64.b64encode(b"echo hello").decode()
    assert (
        tc.post(
            f"/api/projects/{pid}/messages",
            json={
                "content": "See file",
                "attachments": [
                    {
                        "filename": "payload.exe",
                        "content_type": "application/octet-stream",
                        "size_bytes": 10,
                        "data_base64": bad_b64,
                    }
                ],
            },
            headers=comm_env["fl_headers"],
        ).status_code
        == 400
    )

    # Connect Client over WebSocket to verify live notification delivery
    with tc.websocket_connect(f"/api/ws?token={comm_env['cl_token']}") as cl_ws:
        assert cl_ws.receive_json()["type"] == "ws_connected"
        cl_ws.send_json({"type": "subscribe_project", "project_id": pid})
        assert cl_ws.receive_json()["type"] == "subscribed"

        # 1. Freelancer sends message with valid attachment to Client
        spec_bytes = b"BriefReady architecture notes"
        spec_b64 = base64.b64encode(spec_bytes).decode()
        m1 = tc.post(
            f"/api/projects/{pid}/messages",
            json={
                "content": "Hi Rohan, attached the updated checkout specs!",
                "attachments": [
                    {
                        "filename": "checkout_spec.txt",
                        "content_type": "text/plain",
                        "size_bytes": len(spec_bytes),
                        "data_base64": f"data:text/plain;base64,{spec_b64}",
                    }
                ],
            },
            headers=comm_env["fl_headers"],
        )
        assert m1.status_code == 201
        m1_body = m1.json()
        assert m1_body["sender_name"] == "Freelancer Maya"
        assert m1_body["sender_role"] == "freelancer"
        assert len(m1_body["attachments"]) == 1
        att_id = m1_body["attachments"][0]["id"]

        # WebSocket event delivered instantly to Client
        ws_evt = cl_ws.receive_json()
        assert ws_evt["event"] == "project_message_received"
        assert ws_evt["project_id"] == pid

    # Persistent notification & unread message count updated for Client
    cl_notifs = tc.get("/api/notifications", headers=comm_env["cl_headers"]).json()
    assert cl_notifs["unread_count"] == 1
    assert cl_notifs["items"][0]["type"] == "new_message"

    cl_inbox = tc.get("/api/messages/inbox", headers=comm_env["cl_headers"]).json()
    assert cl_inbox["total_unread_messages"] == 1

    cl_dash = tc.get("/api/dashboard/stats", headers=comm_env["cl_headers"]).json()
    assert cl_dash["kpis"]["unread_messages"] == 1
    assert len(cl_dash["recent_messages"]) == 1

    # Client downloads attachment; Outsider blocked (403)
    dl_ok = tc.get(
        f"/api/projects/{pid}/messages/{m1_body['id']}/attachments/{att_id}",
        headers=comm_env["cl_headers"],
    )
    assert dl_ok.status_code == 200
    assert dl_ok.content == spec_bytes
    assert (
        tc.get(
            f"/api/projects/{pid}/messages/{m1_body['id']}/attachments/{att_id}",
            headers=comm_env["out_headers"],
        ).status_code
        == 403
    )

    # Client opens thread with mark_read=true -> unread count resets to 0
    thread = tc.get(f"/api/projects/{pid}/messages?mark_read=true", headers=comm_env["cl_headers"]).json()
    assert len(thread["messages"]) == 1
    assert thread["unread_count"] == 0

    # 2. Client replies to Freelancer
    m2 = tc.post(
        f"/api/projects/{pid}/messages",
        json={"content": "Thanks Maya! Looks great to proceed."},
        headers=comm_env["cl_headers"],
    )
    assert m2.status_code == 201
    assert m2.json()["sender_role"] == "client"

    fl_inbox = tc.get("/api/messages/inbox", headers=comm_env["fl_headers"]).json()
    assert fl_inbox["total_unread_messages"] == 1


def test_two_way_idea_suggestions_permissions_approval_rejection_and_notifications(comm_env):
    tc = comm_env["tc"]
    pid = comm_env["pid"]

    # Unauthorized user blocked
    assert (
        tc.post(
            f"/api/projects/{pid}/ideas",
            json={"title": "Hack", "description": "Unauthorized idea"},
            headers=comm_env["out_headers"],
        ).status_code
        == 403
    )

    # 1. Freelancer submits idea -> Pending -> Client notified -> Client Approves
    i1 = tc.post(
        f"/api/projects/{pid}/ideas",
        json={
            "title": "One-Click Guest Checkout",
            "description": "Allow customers to complete purchases without registering first.",
        },
        headers=comm_env["fl_headers"],
    )
    assert i1.status_code == 201
    i1_data = i1.json()
    assert i1_data["status"] == "Pending"
    assert i1_data["submitted_by_role"] == "freelancer"

    # Freelancer CANNOT approve/reject their own suggestion (403)
    self_decide = tc.post(
        f"/api/projects/{pid}/ideas/{i1_data['id']}/decide",
        json={"decision": "Approved"},
        headers=comm_env["fl_headers"],
    )
    assert self_decide.status_code == 403

    # Client receives notification & approves idea
    cl_notifs = tc.get("/api/notifications", headers=comm_env["cl_headers"]).json()
    assert any(n["type"] == "idea_suggested" for n in cl_notifs["items"])

    app_res = tc.post(
        f"/api/projects/{pid}/ideas/{i1_data['id']}/decide",
        json={"decision": "Approved", "decision_note": "Great UX improvement!"},
        headers=comm_env["cl_headers"],
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "Approved"
    assert app_res.json()["decided_by_name"] == "Client Rohan"

    # Cannot re-decide already approved idea (400)
    redecide = tc.post(
        f"/api/projects/{pid}/ideas/{i1_data['id']}/decide",
        json={"decision": "Rejected"},
        headers=comm_env["cl_headers"],
    )
    assert redecide.status_code == 400

    # 2. Client submits idea -> Pending -> Freelancer notified -> Freelancer Rejects
    i2 = tc.post(
        f"/api/projects/{pid}/ideas",
        json={
            "title": "3D AR Product Try-On",
            "description": "Add augmented reality live camera overlay on mobile.",
        },
        headers=comm_env["cl_headers"],
    )
    assert i2.status_code == 201
    i2_data = i2.json()
    assert i2_data["submitted_by_role"] == "client"

    # Client CANNOT approve own idea
    assert (
        tc.post(
            f"/api/projects/{pid}/ideas/{i2_data['id']}/decide",
            json={"decision": "Approved"},
            headers=comm_env["cl_headers"],
        ).status_code
        == 403
    )

    rej_res = tc.post(
        f"/api/projects/{pid}/ideas/{i2_data['id']}/decide",
        json={"decision": "Rejected", "decision_note": "Requires specialized WebXR pipeline outside timeline."},
        headers=comm_env["fl_headers"],
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "Rejected"

    # Freelancer & Client both receive notifications for decisions
    fl_notifs = tc.get("/api/notifications", headers=comm_env["fl_headers"]).json()
    assert any(n["type"] == "idea_decided" for n in fl_notifs["items"])
    assert any(n["type"] == "idea_suggested" for n in fl_notifs["items"])

    # List endpoint returns both ideas cleanly
    all_ideas = tc.get("/api/ideas", headers=comm_env["fl_headers"]).json()
    assert len(all_ideas) == 2
