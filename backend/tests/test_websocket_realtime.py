import os
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

os.environ["AI_MODE"] = "rule_based"

import app.database as db_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, new_id, utc_now_iso  # noqa: E402
from tests.test_estimation_engine import FakeCollection, FakeDB  # noqa: E402


class SyncAwareFakeCollection(FakeCollection):
    """Extends FakeCollection with insert_many and find_one_and_update for full proposal/brief tests."""

    async def insert_many(self, docs):
        for d in docs:
            await self.insert_one(d)

    async def find_one_and_update(self, query, update, projection=None, return_document=None):
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                if "$set" in update:
                    self.docs[idx].update(dict(update["$set"]))
                return self._project(self.docs[idx], projection)
        return None


class FullFakeDB(FakeDB):
    def __init__(self):
        self.users = SyncAwareFakeCollection()
        self.projects = SyncAwareFakeCollection()
        self.project_requests = SyncAwareFakeCollection()
        self.project_briefs = SyncAwareFakeCollection()
        self.deliverables = SyncAwareFakeCollection()
        self.estimation_configs = SyncAwareFakeCollection()
        self.project_estimates = SyncAwareFakeCollection()
        self.activity_logs = SyncAwareFakeCollection()
        self.notifications = SyncAwareFakeCollection()
        self.feature_proposals = SyncAwareFakeCollection()
        self.clarifications = SyncAwareFakeCollection()
        self.scope_versions = SyncAwareFakeCollection()


@pytest.fixture
def ws_env():
    fake_db = FullFakeDB()
    now = utc_now_iso()

    fl_id = new_id()
    cl_id = new_id()
    other_id = new_id()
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
                "name": "Client Alpha",
                "email": "alpha@client.com",
                "password_hash": hash_password("Pass123!"),
                "role": "client",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": other_id,
                "name": "Unauthorized Beta",
                "email": "beta@client.com",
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
            "name": "E-Commerce Website Development",
            "client_name": "Client Alpha",
            "client_email": "alpha@client.com",
            "client_id": cl_id,
            "freelancer_id": fl_id,
            "freelancer_name": "Freelancer Maya",
            "description": "Online store",
            "currency": "₹",
            "original_budget": 16000.0,
            "budget": 16000.0,
            "original_duration_days": 20,
            "duration_days": 20,
            "original_deadline": "2026-12-28",
            "deadline": "2026-12-28",
            "status": "brief_pending",
            "initial_scope_status": "not_shared",
            "current_version": 0,
            "created_at": now,
            "updated_at": now,
        }
    )

    fake_db.project_briefs.docs.append(
        {
            "id": new_id(),
            "project_id": pid,
            "raw_client_request": "I need an e-commerce site.",
            "ai_mode": "rule_based",
            "ai_model": "briefready-nlp-v2",
            "original_snapshot": {"confirmed_requirements": ["E-commerce storefront"], "deliverables_checklist": []},
            "current_brief": {"confirmed_requirements": ["E-commerce storefront"], "deliverables_checklist": []},
            "created_by": fl_id,
            "created_at": now,
            "updated_at": now,
        }
    )

    app.dependency_overrides[db_mod.get_db] = lambda: fake_db

    with TestClient(app) as tc:
        yield {
            "tc": tc,
            "pid": pid,
            "fl_token": create_access_token(fl_id, "maya@dev.com", "freelancer"),
            "cl_token": create_access_token(cl_id, "alpha@client.com", "client"),
            "other_token": create_access_token(other_id, "beta@client.com", "client"),
        }

    app.dependency_overrides.clear()


def test_websocket_auth_isolation_and_realtime_collaboration(ws_env):
    tc = ws_env["tc"]
    pid = ws_env["pid"]
    fl_token = ws_env["fl_token"]
    cl_token = ws_env["cl_token"]
    other_token = ws_env["other_token"]
    fl_headers = {"Authorization": f"Bearer {fl_token}"}
    cl_headers = {"Authorization": f"Bearer {cl_token}"}

    # 1. Invalid token must be rejected
    with pytest.raises(WebSocketDisconnect):
        with tc.websocket_connect("/api/ws?token=invalid-jwt-token"):
            pass

    # 2. Connect Freelancer, Client, and Unauthorized User simultaneously
    with (
        tc.websocket_connect(f"/api/ws?token={fl_token}") as fl_ws,
        tc.websocket_connect(f"/api/ws?token={cl_token}") as cl_ws,
        tc.websocket_connect(f"/api/ws?token={other_token}") as other_ws,
    ):
        assert fl_ws.receive_json()["type"] == "ws_connected"
        assert cl_ws.receive_json()["type"] == "ws_connected"
        assert other_ws.receive_json()["type"] == "ws_connected"

        # Heartbeat ping/pong
        fl_ws.send_json({"type": "ping"})
        assert fl_ws.receive_json()["type"] == "pong"

        # Unauthorized user cannot subscribe to project
        other_ws.send_json({"type": "subscribe_project", "project_id": pid})
        err_frame = other_ws.receive_json()
        assert err_frame["type"] == "error"

        # Authorized subscriptions succeed
        fl_ws.send_json({"type": "subscribe_project", "project_id": pid})
        assert fl_ws.receive_json()["type"] == "subscribed"
        cl_ws.send_json({"type": "subscribe_project", "project_id": pid})
        assert cl_ws.receive_json()["type"] == "subscribed"

        # 3. Freelancer sends clarification -> Client receives instantly
        c_res = tc.post(
            f"/api/projects/{pid}/clarifications",
            headers=fl_headers,
            json={"questions": [{"question": "Which payment gateway should we integrate?"}]},
        )
        assert c_res.status_code == 201
        qid = c_res.json()[0]["id"]
        assert fl_ws.receive_json()["event"] == "clarification_asked"
        cl_evt = cl_ws.receive_json()
        assert cl_evt["event"] == "clarification_asked"
        assert cl_evt["project_id"] == pid

        # 4. Client answers -> Freelancer receives instantly
        a_res = tc.post(
            f"/api/projects/{pid}/clarifications/{qid}/answer",
            headers=cl_headers,
            json={"answer": "Use Razorpay"},
        )
        assert a_res.status_code == 200
        assert cl_ws.receive_json()["event"] == "clarification_answered"
        fl_evt = fl_ws.receive_json()
        assert fl_evt["event"] == "clarification_answered"

        # 5. Scope share, revision unlock, and Version 1 lock sync
        assert tc.post(f"/api/projects/{pid}/brief/share-scope", headers=fl_headers).status_code == 200
        assert fl_ws.receive_json()["event"] == "initial_scope_shared"
        assert cl_ws.receive_json()["event"] == "initial_scope_shared"

        assert (
            tc.post(
                f"/api/projects/{pid}/brief/decide-initial-scope",
                headers=cl_headers,
                json={"decision": "revision_requested", "comments": "Clarify shipping"},
            ).status_code
            == 200
        )
        assert cl_ws.receive_json()["event"] == "initial_scope_revision_requested"
        assert fl_ws.receive_json()["event"] == "initial_scope_revision_requested"

        assert (
            tc.post(
                f"/api/projects/{pid}/brief/decide-initial-scope",
                headers=cl_headers,
                json={"decision": "approved", "comments": "Confirmed v1"},
            ).status_code
            == 200
        )
        assert cl_ws.receive_json()["event"] == "initial_scope_approved"
        fl_v1_evt = fl_ws.receive_json()
        assert fl_v1_evt["event"] == "initial_scope_approved"
        assert fl_v1_evt["data"]["current_version"] == 1

        # 6. Proposal submit & approval -> budget & deadline updates broadcast immediately
        prop_res = tc.post(
            f"/api/projects/{pid}/proposals",
            headers=fl_headers,
            json={
                "title": "AI Chatbot",
                "description": "Floating chat widget",
                "reason": "24/7 customer help",
                "client_benefits": "Higher conversions",
                "estimated_days": 3,
                "estimated_cost": 2000,
                "additional_deliverables": [{"title": "Chatbot UI", "description": "Widget"}],
                "submit_immediately": True,
            },
        )
        assert prop_res.status_code == 201
        prop_id = prop_res.json()["id"]
        assert fl_ws.receive_json()["event"] == "proposal_submitted"
        assert cl_ws.receive_json()["event"] == "proposal_submitted"

        app_res = tc.post(
            f"/api/projects/{pid}/proposals/{prop_id}/decide",
            headers=cl_headers,
            json={"decision": "approved", "comments": "Approved!"},
        )
        assert app_res.status_code == 200
        assert cl_ws.receive_json()["event"] == "proposal_approved"
        fl_app_evt = fl_ws.receive_json()
        assert fl_app_evt["event"] == "proposal_approved"
        assert fl_app_evt["data"]["budget"] == 18000.0
        assert fl_app_evt["data"]["duration_days"] == 23
        assert fl_app_evt["data"]["current_version"] == 2

        # 7. Freelancer updates project deadline -> Client receives deadline_updated
        upd_res = tc.put(
            f"/api/projects/{pid}",
            headers=fl_headers,
            json={"deadline": "2027-01-05"},
        )
        assert upd_res.status_code == 200
        assert fl_ws.receive_json()["event"] == "deadline_updated"
        cl_dl_evt = cl_ws.receive_json()
        assert cl_dl_evt["event"] == "deadline_updated"
        assert cl_dl_evt["data"]["deadline"] == "2027-01-05"
