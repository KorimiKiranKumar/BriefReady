import os
import pytest
from starlette.testclient import TestClient

os.environ["AI_MODE"] = "rule_based"

import app.database as db_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import hash_password, new_id, utc_now_iso  # noqa: E402
from app.services.demo_service import (  # noqa: E402
    DEMO_CLIENT_EMAIL,
    DEMO_CLIENT_ID,
    DEMO_FREELANCER_EMAIL,
    DEMO_FREELANCER_ID,
)
from tests.test_messaging_and_ideas import CommFakeDB  # noqa: E402


@pytest.fixture
def demo_env():
    fake_db = CommFakeDB()
    now = utc_now_iso()

    real_client_id = new_id()
    real_freelancer_id = new_id()
    real_project_id = new_id()

    fake_db.users.docs.extend(
        [
            {
                "id": real_client_id,
                "name": "Real Client Owner",
                "email": "real.owner@example.com",
                "password_hash": hash_password("RealClientSecret99!"),
                "role": "client",
                "company": "Owner Studio",
                "title": "Founder",
                "skills": [],
                "experience": "",
                "experience_years": 0,
                "portfolio_url": "",
                "availability": "available",
                "bio": "Original real client account.",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": real_freelancer_id,
                "name": "Real Freelancer Friend",
                "email": "real.friend@example.com",
                "password_hash": hash_password("RealFriendSecret99!"),
                "role": "freelancer",
                "company": "",
                "title": "Lead Engineer",
                "skills": ["React", "Python"],
                "experience": "5 years",
                "experience_years": 5,
                "portfolio_url": "https://example.org/portfolio",
                "availability": "available",
                "bio": "Original real freelancer account.",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    fake_db.projects.docs.append(
        {
            "id": real_project_id,
            "request_id": None,
            "name": "Real Private Production Project",
            "client_name": "Real Client Owner",
            "client_email": "real.owner@example.com",
            "client_id": real_client_id,
            "freelancer_id": real_freelancer_id,
            "freelancer_name": "Real Freelancer Friend",
            "description": "Private real project.",
            "required_skills": ["React", "Python"],
            "currency": "₹",
            "original_budget": 50000.0,
            "budget": 50000.0,
            "original_duration_days": 20,
            "duration_days": 20,
            "original_deadline": "2027-01-15",
            "deadline": "2027-01-15",
            "status": "active",
            "initial_scope_status": "approved",
            "initial_scope_comments": "",
            "initial_scope_approved_at": now,
            "current_version": 1,
            "created_at": now,
            "updated_at": now,
        }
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
                "db": fake_db,
                "real_client_id": real_client_id,
                "real_freelancer_id": real_freelancer_id,
                "real_project_id": real_project_id,
            }
    finally:
        app.dependency_overrides.clear()
        db_mod.mongo.db = orig_db
        db_mod.mongo.client = orig_client


def test_demo_accounts_login_isolation_and_real_accounts_preserved(demo_env):
    fake_db = demo_env["db"]
    client = demo_env["tc"]
    real_client_snapshot = dict(next(u for u in fake_db.users.docs if u["id"] == demo_env["real_client_id"]))
    real_freelancer_snapshot = dict(next(u for u in fake_db.users.docs if u["id"] == demo_env["real_freelancer_id"]))

    if True:
        # 1. Authenticate as Demo Client
        res_dc = client.post("/api/auth/demo-login", json={"role": "client"})
        assert res_dc.status_code == 200, res_dc.text
        dc_payload = res_dc.json()
        assert dc_payload["token_type"] == "bearer"
        assert dc_payload["user"]["id"] == DEMO_CLIENT_ID
        assert dc_payload["user"]["email"] == DEMO_CLIENT_EMAIL
        assert dc_payload["user"]["role"] == "client"
        assert dc_payload["user"]["is_demo"] is True
        dc_headers = {"Authorization": f"Bearer {dc_payload['access_token']}"}

        # Verify Demo Client dashboard & sample projects + proposals
        me_dc = client.get("/api/auth/me", headers=dc_headers)
        assert me_dc.status_code == 200
        assert me_dc.json()["id"] == DEMO_CLIENT_ID

        dc_dash = client.get("/api/dashboard/stats", headers=dc_headers)
        assert dc_dash.status_code == 200
        assert dc_dash.json()["kpis"]["total_projects"] >= 2

        dc_projects = client.get("/api/projects", headers=dc_headers).json()
        dc_statuses = {p["status"] for p in dc_projects}
        assert len(dc_projects) >= 2
        assert len(dc_statuses) >= 2
        assert all(p["id"].startswith("demo-") for p in dc_projects)
        assert demo_env["real_project_id"] not in {p["id"] for p in dc_projects}

        dc_proposals = client.get("/api/proposals", headers=dc_headers).json()
        assert len(dc_proposals) >= 2
        assert {"approved", "pending_approval"}.issubset({pr["status"] for pr in dc_proposals})

        # Verify Demo Client directory hides real users' private accounts
        dc_fl_list = client.get("/api/freelancers", headers=dc_headers).json()
        assert any(f["id"] == DEMO_FREELANCER_ID for f in dc_fl_list)
        assert all(f["is_demo"] is True for f in dc_fl_list)
        assert "real.friend@example.com" not in {f["email"] for f in dc_fl_list}

        # 2. Authenticate as Demo Freelancer
        res_df = client.post("/api/auth/demo-login", json={"role": "freelancer"})
        assert res_df.status_code == 200, res_df.text
        df_payload = res_df.json()
        assert df_payload["user"]["id"] == DEMO_FREELANCER_ID
        assert df_payload["user"]["email"] == DEMO_FREELANCER_EMAIL
        assert df_payload["user"]["role"] == "freelancer"
        assert df_payload["user"]["is_demo"] is True
        assert len(df_payload["user"]["skills"]) >= 5
        assert df_payload["user"]["experience_years"] >= 4
        assert df_payload["user"]["portfolio_url"]
        df_headers = {"Authorization": f"Bearer {df_payload['access_token']}"}

        df_dash = client.get("/api/dashboard/stats", headers=df_headers)
        assert df_dash.status_code == 200
        assert df_dash.json()["kpis"]["total_projects"] >= 2

        df_proposals = client.get("/api/proposals", headers=df_headers).json()
        assert len(df_proposals) >= 3
        assert len({pr["status"] for pr in df_proposals}) >= 3

        df_reqs = client.get("/api/project-requests", headers=df_headers).json()
        assert any(r["status"] == "pending" for r in df_reqs)

        # 3. Verify idempotent repeat demo login does NOT duplicate users/projects
        user_count_before = len(fake_db.users.docs)
        proj_count_before = len(fake_db.projects.docs)
        res_dc_again = client.post("/api/auth/demo-login", json={"role": "client"})
        assert res_dc_again.status_code == 200
        assert len(fake_db.users.docs) == user_count_before
        assert len(fake_db.projects.docs) == proj_count_before

        # 4. Verify real Client & real Freelancer logins still work and stay isolated
        login_real_client = client.post(
            "/api/auth/login",
            json={"email": "real.owner@example.com", "password": "RealClientSecret99!"},
        )
        assert login_real_client.status_code == 200
        rc_headers = {"Authorization": f"Bearer {login_real_client.json()['access_token']}"}

        rc_projects = client.get("/api/projects", headers=rc_headers).json()
        assert [p["id"] for p in rc_projects] == [demo_env["real_project_id"]]

        rc_fl_list = client.get("/api/freelancers", headers=rc_headers).json()
        assert [f["id"] for f in rc_fl_list] == [demo_env["real_freelancer_id"]]
        assert DEMO_FREELANCER_EMAIL not in {f["email"] for f in rc_fl_list}

        # Real user cannot submit cross-boundary project request to demo freelancer
        cross_req = client.post(
            "/api/project-requests",
            headers=rc_headers,
            json={
                "freelancer_id": DEMO_FREELANCER_ID,
                "project_title": "Cross boundary test",
                "project_description": "Should be blocked across real/demo isolation",
                "detailed_requirements": "Cross mode isolation check",
                "budget": 10000,
                "expected_deadline": "2027-02-01",
            },
        )
        assert cross_req.status_code == 403

        login_real_fl = client.post(
            "/api/auth/login",
            json={"email": "real.friend@example.com", "password": "RealFriendSecret99!"},
        )
        assert login_real_fl.status_code == 200

    # 5. Assert real user DB records were completely untouched
    real_client_after = next(u for u in fake_db.users.docs if u["id"] == demo_env["real_client_id"])
    real_freelancer_after = next(u for u in fake_db.users.docs if u["id"] == demo_env["real_freelancer_id"])
    assert real_client_after == real_client_snapshot
    assert real_freelancer_after == real_freelancer_snapshot
