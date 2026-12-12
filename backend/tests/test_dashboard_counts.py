import os
import pytest
from starlette.testclient import TestClient

os.environ["AI_MODE"] = "rule_based"

import app.database as db_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, new_id, utc_now_iso  # noqa: E402
from tests.test_messaging_and_ideas import CommFakeDB  # noqa: E402


@pytest.fixture
def dash_env():
    fake_db = CommFakeDB()
    now = utc_now_iso()

    fl_id = new_id()
    cl_id = new_id()

    fake_db.users.docs.extend(
        [
            {
                "id": fl_id,
                "name": "Freelancer Dev",
                "email": "fl@dash.test",
                "password_hash": hash_password("Pass123!"),
                "role": "freelancer",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": cl_id,
                "name": "Client Owner",
                "email": "cl@dash.test",
                "password_hash": hash_password("Pass123!"),
                "role": "client",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    p_open_1 = "proj-open-1"
    p_open_2 = "proj-open-2"
    p_completed = "proj-done-1"
    p_archived = "proj-arch-1"

    fake_db.projects.docs.extend(
        [
            {
                "id": p_open_1,
                "name": "Open Active Project",
                "client_name": "Client Owner",
                "client_email": "cl@dash.test",
                "client_id": cl_id,
                "freelancer_id": fl_id,
                "freelancer_name": "Freelancer Dev",
                "status": "active",
                "initial_scope_status": "approved",
                "current_version": 1,
                "budget": 50000.0,
                "original_budget": 50000.0,
                "duration_days": 20,
                "original_duration_days": 20,
                "deadline": "2027-02-01",
                "original_deadline": "2027-02-01",
                "currency": "₹",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": p_open_2,
                "name": "Open On Hold Project",
                "client_name": "Client Owner",
                "client_email": "cl@dash.test",
                "client_id": cl_id,
                "freelancer_id": fl_id,
                "freelancer_name": "Freelancer Dev",
                "status": "on_hold",
                "initial_scope_status": "revision_requested",
                "current_version": 0,
                "budget": 30000.0,
                "original_budget": 30000.0,
                "duration_days": 15,
                "original_duration_days": 15,
                "deadline": "2027-02-10",
                "original_deadline": "2027-02-10",
                "currency": "₹",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": p_completed,
                "name": "Completed Project",
                "client_name": "Client Owner",
                "client_email": "cl@dash.test",
                "client_id": cl_id,
                "freelancer_id": fl_id,
                "freelancer_name": "Freelancer Dev",
                "status": "completed",
                "initial_scope_status": "approved",
                "current_version": 1,
                "budget": 20000.0,
                "original_budget": 20000.0,
                "duration_days": 10,
                "original_duration_days": 10,
                "deadline": "2026-10-01",
                "original_deadline": "2026-10-01",
                "currency": "₹",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": p_archived,
                "name": "Archived Legacy Project",
                "client_name": "Client Owner",
                "client_email": "cl@dash.test",
                "client_id": cl_id,
                "freelancer_id": fl_id,
                "freelancer_name": "Freelancer Dev",
                "status": "archived",
                "initial_scope_status": "revision_requested",
                "current_version": 0,
                "budget": 10000.0,
                "original_budget": 10000.0,
                "duration_days": 10,
                "original_duration_days": 10,
                "deadline": "2026-09-01",
                "original_deadline": "2026-09-01",
                "currency": "₹",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    # 3 pending incoming requests + 1 accepted + 1 rejected
    for idx in range(3):
        fake_db.project_requests.docs.append(
            {
                "id": f"req-pend-{idx}",
                "client_id": cl_id,
                "freelancer_id": fl_id,
                "status": "pending",
                "project_title": f"Incoming Req {idx}",
                "created_at": now,
            }
        )
    fake_db.project_requests.docs.extend(
        [
            {"id": "req-acc-1", "client_id": cl_id, "freelancer_id": fl_id, "status": "accepted", "created_at": now},
            {"id": "req-rej-1", "client_id": cl_id, "freelancer_id": fl_id, "status": "rejected", "created_at": now},
        ]
    )

    # Proposals: 1 modification_requested on open project, 1 modification_requested on ARCHIVED (must be ignored),
    # 2 pending_approval (waiting on client -> NOT freelancer pending actions)
    fake_db.feature_proposals.docs.extend(
        [
            {"id": "prop-mod-open", "project_id": p_open_1, "status": "modification_requested", "updated_at": now},
            {"id": "prop-mod-arch", "project_id": p_archived, "status": "modification_requested", "updated_at": now},
            {"id": "prop-pend-c1", "project_id": p_open_1, "status": "pending_approval", "updated_at": now},
            {"id": "prop-pend-c2", "project_id": p_open_2, "status": "pending_approval", "updated_at": now},
        ]
    )

    # Clarifications:
    # - 2 status='pending' across BOTH open projects (multi-project check -> pending_clarifications_project_id should be None)
    # - 1 status='answered' on open project (waiting on FREELANCER to apply -> counts for freelancer)
    # - 1 status='answered' on archived project (ignored)
    fake_db.clarifications.docs.extend(
        [
            {"id": "cl-wait-1", "project_id": p_open_1, "status": "pending"},
            {"id": "cl-wait-2", "project_id": p_open_2, "status": "pending"},
            {"id": "cl-fl-1", "project_id": p_open_1, "status": "answered"},
            {"id": "cl-fl-arch", "project_id": p_archived, "status": "answered"},
        ]
    )

    # Ideas:
    # - 1 sent BY freelancer (target_role='client') -> waiting on CLIENT
    # - 1 sent BY client (target_role='freelancer') -> counts for FREELANCER
    fake_db.project_ideas.docs.extend(
        [
            {
                "id": "idea-c",
                "project_id": p_open_1,
                "status": "Pending",
                "target_role": "client",
                "created_at": now,
            },
            {
                "id": "idea-f",
                "project_id": p_open_1,
                "status": "Pending",
                "target_role": "freelancer",
                "created_at": now,
            },
        ]
    )

    # Messages:
    # - 1 unread message sent by client on open project -> counts for freelancer
    # - 1 unread message sent by freelancer on open project -> NOT unread for freelancer
    # - 1 unread message on archived project -> excluded from active non-archived counts
    fake_db.project_messages.docs.extend(
        [
            {
                "id": "msg-unread-fl",
                "project_id": p_open_1,
                "sender_id": cl_id,
                "sender_name": "Client Owner",
                "content": "Unread for freelancer",
                "read_by": [cl_id],
                "attachments": [],
                "created_at": now,
            },
            {
                "id": "msg-self-fl",
                "project_id": p_open_1,
                "sender_id": fl_id,
                "sender_name": "Freelancer Dev",
                "content": "Sent by freelancer",
                "read_by": [fl_id],
                "attachments": [],
                "created_at": now,
            },
            {
                "id": "msg-arch",
                "project_id": p_archived,
                "sender_id": cl_id,
                "sender_name": "Client Owner",
                "content": "Archived thread",
                "read_by": [cl_id],
                "attachments": [],
                "created_at": now,
            },
        ]
    )

    orig_db = db_mod.mongo.db
    orig_client = db_mod.mongo.client
    app.dependency_overrides[db_mod.get_db] = lambda: fake_db
    db_mod.mongo.db = fake_db
    db_mod.mongo.client = None
    try:
        with TestClient(app) as tc:
            yield {
                "tc": tc,
                "fl_headers": {"Authorization": f"Bearer {create_access_token(fl_id, 'fl@dash.test', 'freelancer')}"},
                "cl_headers": {"Authorization": f"Bearer {create_access_token(cl_id, 'cl@dash.test', 'client')}"},
            }
    finally:
        app.dependency_overrides.clear()
        db_mod.mongo.db = orig_db
        db_mod.mongo.client = orig_client


def test_freelancer_and_client_dashboard_counts_match_real_actionable_records(dash_env):
    tc = dash_env["tc"]

    fl_res = tc.get("/api/dashboard/stats", headers=dash_env["fl_headers"])
    assert fl_res.status_code == 200
    fl_data = fl_res.json()
    kpis = fl_data["kpis"]
    fl_targets = fl_data["action_targets"]

    assert kpis["total_projects"] == 4
    assert kpis["open_projects"] == 2
    assert kpis["active_projects"] == 2
    assert kpis["completed_projects"] == 1
    assert kpis["pending_requests"] == 3
    assert kpis["modification_requested"] == 1
    assert kpis["revision_requested_scopes"] == 1  # p_open_2 only; archived ignored
    assert kpis["freelancer_clarifications"] == 1  # answered only; pending & archived ignored
    assert kpis["pending_clarifications"] == 2
    assert kpis["pending_approvals"] == 2  # client-waiting; NOT added to freelancer pending_actions_total
    assert kpis["pending_ideas_for_me"] == 1  # only target_role='freelancer'
    assert kpis["unread_messages"] == 1
    # Exact sum of real freelancer pending actions: 3 req + 1 mod + 1 rev + 1 clar + 1 idea + 1 msg = 8
    assert kpis["pending_actions_total"] == 8
    assert kpis["pending_action_areas"] == 6
    assert fl_targets["modification_requested_project_id"] == "proj-open-1"
    assert fl_targets["revision_requested_project_id"] == "proj-open-2"
    assert fl_targets["freelancer_clarifications_project_id"] == "proj-open-1"

    cl_res = tc.get("/api/dashboard/stats", headers=dash_env["cl_headers"])
    assert cl_res.status_code == 200
    cl_data = cl_res.json()
    cl_kpis = cl_data["kpis"]
    cl_targets = cl_data["action_targets"]

    assert cl_kpis["pending_approvals"] == 2
    assert cl_kpis["pending_clarifications"] == 2
    assert cl_kpis["pending_ideas_for_me"] == 1
    assert cl_kpis["unread_messages"] == 1
    assert cl_kpis["pending_initial_scope"] == 0
    assert cl_kpis["pending_requests"] == 3
    # Client pending actions MUST NOT include sent pending_requests (waiting on freelancer): 2 app + 2 clar + 1 idea + 1 msg = 6 across 4 areas
    assert cl_kpis["pending_actions_total"] == 6
    assert cl_kpis["pending_action_areas"] == 4
    assert cl_targets["pending_approvals_project_id"] is None
    assert cl_targets["pending_approvals_first_project_id"] == "proj-open-1"
    assert cl_targets["pending_clarifications_project_id"] is None
    assert cl_targets["pending_clarifications_first_project_id"] == "proj-open-1"
    assert cl_targets["pending_ideas_project_id"] == "proj-open-1"

    inbox_fl = tc.get("/api/messages/inbox", headers=dash_env["fl_headers"]).json()
    assert inbox_fl["total_unread_messages"] == kpis["unread_messages"] == 1
    inbox_cl = tc.get("/api/messages/inbox", headers=dash_env["cl_headers"]).json()
    assert inbox_cl["total_unread_messages"] == cl_kpis["unread_messages"] == 1
