import os
from datetime import datetime, timedelta, timezone
import pytest
from starlette.testclient import TestClient

os.environ["AI_MODE"] = "rule_based"

import app.database as db_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, new_id, utc_now_iso  # noqa: E402
from tests.test_estimation_engine import FakeCollection, FakeDB  # noqa: E402


class RiskFakeCollection(FakeCollection):
    async def insert_many(self, docs):
        for d in docs:
            await self.insert_one(d)

    async def delete_many(self, query):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._matches(d, query)]
        return type("Res", (), {"deleted_count": before - len(self.docs)})()


class RiskFakeDB(FakeDB):
    def __init__(self):
        super().__init__()
        self.project_requests = RiskFakeCollection()
        self.project_briefs = RiskFakeCollection()
        self.deliverables = RiskFakeCollection()
        self.clarifications = RiskFakeCollection()
        self.feature_proposals = RiskFakeCollection()
        self.scope_versions = RiskFakeCollection()
        self.risk_configs = RiskFakeCollection()
        self.project_risk_assessments = RiskFakeCollection()
        self.project_risk_actions = RiskFakeCollection()


def _future_date(days: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()


def _past_iso(hours_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


@pytest.fixture
def risk_env():
    fake_db = RiskFakeDB()
    now = utc_now_iso()

    fl_id = new_id()
    cl_id = new_id()
    outsider_id = new_id()

    fake_db.users.docs.extend(
        [
            {
                "id": fl_id,
                "name": "Freelancer Arjun",
                "email": "arjun@dev.com",
                "password_hash": hash_password("Pass123!"),
                "role": "freelancer",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": cl_id,
                "name": "Client Priya",
                "email": "priya@client.com",
                "password_hash": hash_password("Pass123!"),
                "role": "client",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": outsider_id,
                "name": "Outsider User",
                "email": "outsider@other.com",
                "password_hash": hash_password("Pass123!"),
                "role": "freelancer",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    async def override_get_db():
        return fake_db

    app.dependency_overrides[db_mod.get_db] = override_get_db
    client = TestClient(app)

    fl_headers = {"Authorization": f"Bearer {create_access_token(fl_id, 'freelancer', 'arjun@dev.com')}"}
    cl_headers = {"Authorization": f"Bearer {create_access_token(cl_id, 'client', 'priya@client.com')}"}
    out_headers = {"Authorization": f"Bearer {create_access_token(outsider_id, 'freelancer', 'outsider@other.com')}"}

    yield {
        "db": fake_db,
        "client": client,
        "fl_id": fl_id,
        "cl_id": cl_id,
        "fl_headers": fl_headers,
        "cl_headers": cl_headers,
        "out_headers": out_headers,
        "now": now,
    }
    app.dependency_overrides.clear()


def _seed_project(env, *, name="Test Project", budget=60000.0, duration_days=30, deadline=None, status="active", init_status="approved", version=1):
    pid = new_id()
    doc = {
        "id": pid,
        "name": name,
        "client_name": "Client Priya",
        "client_email": "priya@client.com",
        "client_id": env["cl_id"],
        "freelancer_id": env["fl_id"],
        "freelancer_name": "Freelancer Arjun",
        "description": "Custom web software development project.",
        "required_skills": ["React", "FastAPI"],
        "currency": "₹",
        "original_budget": budget,
        "budget": budget,
        "original_duration_days": duration_days,
        "duration_days": duration_days,
        "original_deadline": deadline or _future_date(duration_days),
        "deadline": deadline or _future_date(duration_days),
        "status": status,
        "initial_scope_status": init_status,
        "current_version": version,
        "created_at": env["now"],
        "updated_at": env["now"],
    }
    env["db"].projects.docs.append(doc)
    return pid


def _seed_brief(env, pid, *, unclear=None, missing=None):
    env["db"].project_briefs.docs.append(
        {
            "id": new_id(),
            "project_id": pid,
            "raw_client_request": "Build platform",
            "current_brief": {
                "project_summary": "Platform build",
                "confirmed_requirements": ["User auth", "Dashboard"],
                "unclear_requirements": unclear or [],
                "missing_information": missing or [],
                "deliverables_checklist": ["Core app"],
            },
            "created_at": env["now"],
            "updated_at": env["now"],
        }
    )


def _seed_estimate(
    env,
    pid,
    *,
    budget_status="ALIGNED",
    client_budget=60000.0,
    est_min=55000.0,
    est_max=65000.0,
    variance_pct=0.0,
    contingency=5000.0,
    timeline_status="FEASIBLE",
    req_days=30,
    est_work=20,
    est_cal=26,
    hours=160.0,
    modules=None,
    missing_reqs=None,
):
    env["db"].project_estimates.docs.append(
        {
            "id": new_id(),
            "project_id": pid,
            "total_engineering_hours": hours,
            "modules": modules
            or [
                {"module_name": "Auth", "complexity": "Low", "estimated_hours": 16},
                {"module_name": "Core UI", "complexity": "Medium", "estimated_hours": 40},
            ],
            "missing_requirements": missing_reqs or [],
            "contingency_amount": contingency,
            "budget_variance": {
                "status": budget_status,
                "client_budget": client_budget,
                "estimated_min_cost": est_min,
                "estimated_max_cost": est_max,
                "variance_percent": variance_pct,
            },
            "timeline_feasibility": {
                "status": timeline_status,
                "requested_duration_days": req_days,
                "estimated_working_days": est_work,
                "estimated_calendar_days": est_cal,
            },
            "created_at": env["now"],
        }
    )


# 1. Insufficient Budget
def test_scenario_1_insufficient_budget(risk_env):
    pid = _seed_project(risk_env, name="E-Commerce Underfunded", budget=25000.0)
    _seed_brief(risk_env, pid)
    _seed_estimate(
        risk_env,
        pid,
        budget_status="UNDER-SCOPED",
        client_budget=25000.0,
        est_min=75000.0,
        est_max=92000.0,
        variance_pct=-66.7,
    )
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "budget_insufficiency" in keys
    budget_cat = next(c for c in body["category_scores"] if c["key"] == "budget")
    assert budget_cat["score"] >= 80.0
    factor = next(f for f in body["risk_factors"] if f["risk_key"] == "budget_insufficiency")
    assert factor["severity"] in ("High", "Critical")
    assert "25,000" in factor["actual_data"]
    assert factor["reason"] and factor["consequence"] and factor["prevention"]
    assert "not a statistically validated failure probability" in body["disclaimer"]


# 2. Unrealistic Deadlines
def test_scenario_2_unrealistic_deadline(risk_env):
    pid = _seed_project(risk_env, name="Rush Marketplace", duration_days=7, deadline=_future_date(7))
    _seed_brief(risk_env, pid)
    _seed_estimate(
        risk_env,
        pid,
        timeline_status="UNREALISTIC",
        req_days=7,
        est_work=25,
        est_cal=34,
        hours=200.0,
    )
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "unrealistic_deadline" in keys
    dl_cat = next(c for c in body["category_scores"] if c["key"] == "deadline")
    assert dl_cat["score"] >= 75.0


# 3. Incomplete Requirements & Unanswered Clarifications
def test_scenario_3_incomplete_requirements(risk_env):
    pid = _seed_project(risk_env, name="Ambiguous SaaS", init_status="not_shared", version=0)
    _seed_brief(
        risk_env,
        pid,
        unclear=["Handle users properly", "Fast loading maybe", "Mobile friendly dashboard"],
        missing=["Hosting provider", "Payment gateway", "Auth roles", "Email service", "SLA target", "Backup policy"],
    )
    risk_env["db"].clarifications.docs.extend(
        [
            {"id": new_id(), "project_id": pid, "question": "Which payment gateway?", "status": "pending", "created_at": risk_env["now"]},
            {"id": new_id(), "project_id": pid, "question": "Admin permissions?", "status": "pending", "created_at": risk_env["now"]},
        ]
    )
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "requirement_ambiguity" in keys
    req_cat = next(c for c in body["category_scores"] if c["key"] == "requirement")
    assert req_cat["score"] >= 60.0


# 4. Many High-Complexity Modules
def test_scenario_4_high_complexity_modules(risk_env):
    pid = _seed_project(risk_env, name="Enterprise FinTech")
    _seed_brief(risk_env, pid)
    heavy_modules = [
        {"module_name": "Payment Gateway", "complexity": "High", "estimated_hours": 32},
        {"module_name": "Real-time Ledger", "complexity": "High", "estimated_hours": 40},
        {"module_name": "KYC AI Verification", "complexity": "High", "estimated_hours": 36},
        {"module_name": "Multi-Tenant RBAC", "complexity": "High", "estimated_hours": 28},
        {"module_name": "Third-Party ERP Sync", "complexity": "High", "estimated_hours": 30},
        {"module_name": "Reporting Engine", "complexity": "Medium", "estimated_hours": 24},
        {"module_name": "Audit Log Pipeline", "complexity": "Medium", "estimated_hours": 20},
        {"module_name": "Admin Console", "complexity": "Medium", "estimated_hours": 24},
    ]
    _seed_estimate(risk_env, pid, modules=heavy_modules, hours=234.0)
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "high_complexity_modules" in keys
    tech_cat = next(c for c in body["category_scores"] if c["key"] == "technical")
    assert tech_cat["score"] >= 55.0


# 5. Repeated Scope Changes
def test_scenario_5_repeated_scope_changes(risk_env):
    pid = _seed_project(risk_env, name="Growing Portal", budget=110000.0, duration_days=50, version=4)
    risk_env["db"].projects.docs[-1]["original_budget"] = 60000.0
    risk_env["db"].projects.docs[-1]["original_duration_days"] = 30
    _seed_brief(risk_env, pid)
    _seed_estimate(risk_env, pid, client_budget=110000.0, est_min=95000.0, est_max=115000.0)
    for i in range(3):
        risk_env["db"].feature_proposals.docs.append(
            {
                "id": new_id(),
                "project_id": pid,
                "title": f"Extra Feature {i+1}",
                "status": "approved" if i < 2 else "pending_approval",
                "estimated_cost": 25000.0,
                "estimated_days": 8,
                "created_at": risk_env["now"],
            }
        )
    for v in range(1, 5):
        risk_env["db"].scope_versions.docs.append({"id": new_id(), "project_id": pid, "version_number": v})

    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "scope_creep_expansion" in keys
    sc_cat = next(c for c in body["category_scores"] if c["key"] == "scope_creep")
    assert sc_cat["score"] >= 55.0


# 6. Delayed Client Approvals & Aged Clarifications
def test_scenario_6_delayed_client_approvals(risk_env):
    pid = _seed_project(risk_env, name="Blocked Approval App", init_status="pending_client_approval", version=0)
    _seed_brief(risk_env, pid)
    old_ts = _past_iso(96)
    risk_env["db"].clarifications.docs.extend(
        [
            {"id": new_id(), "project_id": pid, "question": "Confirm color theme", "status": "pending", "created_at": old_ts},
            {"id": new_id(), "project_id": pid, "question": "Confirm tax rules", "status": "pending", "created_at": old_ts},
        ]
    )
    risk_env["db"].feature_proposals.docs.append(
        {"id": new_id(), "project_id": pid, "title": "Analytics Module", "status": "pending_approval", "created_at": old_ts}
    )
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "delayed_client_approvals" in keys
    comm_cat = next(c for c in body["category_scores"] if c["key"] == "communication")
    assert comm_cat["score"] >= 60.0


# 7. Pending Deliverables Near Target Timeline
def test_scenario_7_pending_deliverables(risk_env):
    pid = _seed_project(risk_env, name="Due Tomorrow App", deadline=_future_date(2), duration_days=14)
    _seed_brief(risk_env, pid)
    for idx in range(5):
        risk_env["db"].deliverables.docs.append(
            {
                "id": new_id(),
                "project_id": pid,
                "title": f"Deliverable {idx+1}",
                "status": "completed" if idx == 0 else "pending",
                "is_completed": idx == 0,
            }
        )
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "incomplete_deliverables" in keys
    deliv_cat = next(c for c in body["category_scores"] if c["key"] == "delivery")
    assert deliv_cat["score"] >= 60.0


# 8. Multiple Simultaneous Risks (Critical Risk)
def test_scenario_8_multiple_simultaneous_risks(risk_env):
    pid = _seed_project(
        risk_env,
        name="High Risk Crisis Project",
        budget=15000.0,
        duration_days=5,
        deadline=_future_date(2),
        init_status="pending_client_approval",
        version=0,
    )
    risk_env["db"].projects.docs[-1]["original_budget"] = 10000.0
    _seed_brief(
        risk_env,
        pid,
        unclear=["Unclear search filter", "Make UI intuitive", "Scalable backend"],
        missing=["Payment API", "Email SMTP", "Hosting", "Admin access", "Shipping API", "Analytics"],
    )
    _seed_estimate(
        risk_env,
        pid,
        budget_status="UNDER-SCOPED",
        client_budget=15000.0,
        est_min=85000.0,
        est_max=105000.0,
        variance_pct=-82.0,
        timeline_status="UNREALISTIC",
        req_days=5,
        est_work=30,
        est_cal=42,
        hours=240.0,
        modules=[
            {"module_name": "Gateway", "complexity": "High", "estimated_hours": 40},
            {"module_name": "Sync", "complexity": "High", "estimated_hours": 40},
            {"module_name": "ML Search", "complexity": "High", "estimated_hours": 40},
            {"module_name": "Auth", "complexity": "High", "estimated_hours": 24},
        ],
    )
    old_ts = _past_iso(96)
    risk_env["db"].clarifications.docs.extend(
        [
            {"id": new_id(), "project_id": pid, "question": "Q1", "status": "pending", "created_at": old_ts},
            {"id": new_id(), "project_id": pid, "question": "Q2", "status": "pending", "created_at": old_ts},
        ]
    )
    for i in range(4):
        risk_env["db"].deliverables.docs.append(
            {"id": new_id(), "project_id": pid, "title": f"Task {i}", "status": "pending", "is_completed": False}
        )
    for i in range(2):
        risk_env["db"].feature_proposals.docs.append(
            {"id": new_id(), "project_id": pid, "title": f"Add-on {i}", "status": "pending_approval", "created_at": old_ts}
        )

    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    assert body["overall_score"] >= 70.0
    assert body["risk_category"] in ("High Risk", "Critical Risk")
    assert len(body["risk_factors"]) >= 5
    # Sorted descending by severity
    severities = [f["severity"] for f in body["risk_factors"]]
    assert severities[0] in ("Critical", "High")


# 9. Insufficient Data Marked as Unknown (never fabricated)
def test_scenario_9_insufficient_data_marked_unknown(risk_env):
    pid = _seed_project(risk_env, name="Empty Brand New Project", budget=0.0, duration_days=0, deadline="")
    res = risk_env["client"].post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert res.status_code == 200
    body = res.json()
    comp = body["data_completeness"]
    assert comp["project_brief"] == "Unknown"
    assert comp["feasibility_estimate"] == "Unknown"
    assert comp["deliverables"] == "Unknown"
    keys = {f["risk_key"] for f in body["risk_factors"]}
    assert "insufficient_project_data" in keys
    assert "missing_structured_brief" in keys


# 10. Resolved Risks + Action Tracking + History Trend + RBAC + Configurable Weights
def test_scenario_10_risk_resolution_history_rbac_and_weights(risk_env):
    pid = _seed_project(risk_env, name="Evolving Web App", budget=30000.0)
    _seed_brief(risk_env, pid)
    _seed_estimate(
        risk_env,
        pid,
        budget_status="UNDER-SCOPED",
        client_budget=30000.0,
        est_min=65000.0,
        est_max=80000.0,
        variance_pct=-53.8,
    )

    client = risk_env["client"]
    # Initial assessment
    r1 = client.post(f"/api/projects/{pid}/risks/analyze", headers=risk_env["fl_headers"])
    assert r1.status_code == 200
    snap1 = r1.json()
    assert snap1["trend"] == "initial"

    # Client cannot configure weights or update freelancer mitigation actions (403)
    bad_cfg = client.put(
        "/api/risks/config",
        json={"project_id": pid, "weights": {"budget_weight": 40, "deadline_weight": 10, "requirement_weight": 10, "technical_weight": 10, "scope_creep_weight": 10, "communication_weight": 10, "delivery_weight": 10}},
        headers=risk_env["cl_headers"],
    )
    assert bad_cfg.status_code == 403

    # Outsider cannot read project risks (403)
    bad_read = client.get(f"/api/projects/{pid}/risks/latest", headers=risk_env["out_headers"])
    assert bad_read.status_code == 403

    # Freelancer tries to resolve without resolution note -> 400
    no_note = client.patch(
        f"/api/projects/{pid}/risks/actions/budget_insufficiency",
        json={"status": "resolved", "resolution_note": ""},
        headers=risk_env["fl_headers"],
    )
    assert no_note.status_code == 400

    # Mark in_progress
    in_prog = client.patch(
        f"/api/projects/{pid}/risks/actions/budget_insufficiency",
        json={"status": "in_progress", "resolution_note": "Discussing phased rollout with client."},
        headers=risk_env["fl_headers"],
    )
    assert in_prog.status_code == 200

    # Mark resolved with evidence note -> score improves & recorded in resolved_risks
    resolved = client.patch(
        f"/api/projects/{pid}/risks/actions/budget_insufficiency",
        json={"status": "resolved", "resolution_note": "Client signed Phase 1 budget revision to ₹75,000."},
        headers=risk_env["fl_headers"],
    )
    assert resolved.status_code == 200
    snap2 = resolved.json()["assessment"]
    assert snap2["overall_score"] < snap1["overall_score"]
    assert snap2["score_delta"] < 0
    assert snap2["trend"] == "improving"
    assert any("Budget" in t for t in snap2["resolved_risks"])

    # Client sees updated assessment synced via REST
    cl_latest = client.get(f"/api/projects/{pid}/risks/latest", headers=risk_env["cl_headers"])
    assert cl_latest.status_code == 200
    assert cl_latest.json()["overall_score"] == snap2["overall_score"]

    # History endpoint returns newest first (3 entries: initial, in_progress refresh, resolved refresh)
    hist = client.get(f"/api/projects/{pid}/risks", headers=risk_env["fl_headers"])
    assert hist.status_code == 200
    assert len(hist.json()) == 3

    # Freelancer updates custom risk weights
    cfg_res = client.put(
        "/api/risks/config",
        json={
            "project_id": pid,
            "weights": {
                "budget_weight": 35,
                "deadline_weight": 15,
                "requirement_weight": 10,
                "technical_weight": 10,
                "scope_creep_weight": 10,
                "communication_weight": 10,
                "delivery_weight": 10,
            },
        },
        headers=risk_env["fl_headers"],
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["weights"]["budget_weight"] == 35
