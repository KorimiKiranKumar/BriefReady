import copy
import os
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

os.environ["AI_MODE"] = "rule_based"

from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, new_id, utc_now_iso  # noqa: E402


class FakeCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction=1):
        reverse = direction == -1
        self._docs.sort(key=lambda d: d.get(field, ""), reverse=reverse)
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length=100):
        return [copy.deepcopy(d) for d in self._docs[:length]]


class FakeCollection:
    def __init__(self):
        self.docs = []

    def _matches(self, doc, query):
        for k, v in (query or {}).items():
            if k == "$or":
                if not any(self._matches(doc, sub) for sub in v):
                    return False
                continue
            val = doc.get(k)
            if isinstance(v, dict):
                if "$in" in v and val not in v["$in"]:
                    return False
                if "$ne" in v and val == v["$ne"]:
                    return False
            elif val != v:
                return False
        return True

    def _project(self, doc, projection):
        out = copy.deepcopy(doc)
        if projection and projection.get("_id") == 0:
            out.pop("_id", None)
        return out

    async def find_one(self, query=None, projection=None, sort=None):
        matches = [d for d in self.docs if self._matches(d, query)]
        if sort:
            field, direction = sort[0]
            matches.sort(key=lambda d: d.get(field, ""), reverse=(direction == -1))
        if not matches:
            return None
        return self._project(matches[0], projection)

    def find(self, query=None, projection=None):
        matches = [self._project(d, projection) for d in self.docs if self._matches(d, query)]
        return FakeCursor(matches)

    async def insert_one(self, doc):
        self.docs.append(copy.deepcopy(doc))

    async def update_one(self, query, update, upsert=False):
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                if "$set" in update:
                    self.docs[idx].update(copy.deepcopy(update["$set"]))
                return
        if upsert:
            new_doc = copy.deepcopy(query)
            if "$set" in update:
                new_doc.update(copy.deepcopy(update["$set"]))
            self.docs.append(new_doc)

    async def count_documents(self, query=None):
        return sum(1 for d in self.docs if self._matches(d, query))


class FakeDB:
    def __init__(self):
        self.users = FakeCollection()
        self.projects = FakeCollection()
        self.project_requests = FakeCollection()
        self.project_briefs = FakeCollection()
        self.deliverables = FakeCollection()
        self.estimation_configs = FakeCollection()
        self.project_estimates = FakeCollection()
        self.activity_logs = FakeCollection()
        self.notifications = FakeCollection()
        self.feature_proposals = FakeCollection()
        self.clarifications = FakeCollection()
        self.scope_versions = FakeCollection()


@pytest_asyncio.fixture
async def test_env():
    fake_db = FakeDB()
    now = utc_now_iso()

    freelancer_id = new_id()
    client_id = new_id()
    other_client_id = new_id()

    await fake_db.users.insert_one(
        {
            "id": freelancer_id,
            "name": "Freelancer Maya",
            "email": "maya@dev.com",
            "password_hash": hash_password("Pass123!"),
            "role": "freelancer",
            "created_at": now,
            "updated_at": now,
        }
    )
    await fake_db.users.insert_one(
        {
            "id": client_id,
            "name": "Client Alpha",
            "email": "alpha@client.com",
            "password_hash": hash_password("Pass123!"),
            "role": "client",
            "created_at": now,
            "updated_at": now,
        }
    )
    await fake_db.users.insert_one(
        {
            "id": other_client_id,
            "name": "Other Client",
            "email": "other@client.com",
            "password_hash": hash_password("Pass123!"),
            "role": "client",
            "created_at": now,
            "updated_at": now,
        }
    )

    app.dependency_overrides[get_db] = lambda: fake_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield {
            "client": ac,
            "db": fake_db,
            "freelancer_id": freelancer_id,
            "client_id": client_id,
            "fl_headers": {"Authorization": f"Bearer {create_access_token(freelancer_id, 'maya@dev.com', 'freelancer')}"},
            "cl_headers": {"Authorization": f"Bearer {create_access_token(client_id, 'alpha@client.com', 'client')}"},
            "other_headers": {"Authorization": f"Bearer {create_access_token(other_client_id, 'other@client.com', 'client')}"},
        }
    app.dependency_overrides.clear()


async def _seed_project(env, *, name, description, budget, duration_days, deadline="2026-12-28", currency="₹"):
    pid = new_id()
    now = utc_now_iso()
    await env["db"].projects.insert_one(
        {
            "id": pid,
            "name": name,
            "client_name": "Client Alpha",
            "client_email": "alpha@client.com",
            "client_id": env["client_id"],
            "freelancer_id": env["freelancer_id"],
            "freelancer_name": "Freelancer Maya",
            "description": description,
            "currency": currency,
            "original_budget": float(budget),
            "budget": float(budget),
            "original_duration_days": int(duration_days),
            "duration_days": int(duration_days),
            "original_deadline": deadline,
            "deadline": deadline,
            "status": "active",
            "initial_scope_status": "approved",
            "current_version": 1,
            "created_at": now,
            "updated_at": now,
        }
    )
    return pid


@pytest.mark.asyncio
async def test_low_medium_high_complexity_and_calculation_accuracy(test_env):
    ac = test_env["client"]
    fl_headers = test_env["fl_headers"]

    # 1. LOW complexity landing site (aligned budget & comfortable timeline)
    low_pid = await _seed_project(
        test_env,
        name="Portfolio Landing Page",
        description="Simple home page and blog articles section.",
        budget=21000,
        duration_days=25,
    )
    low_res = await ac.post(f"/api/projects/{low_pid}/estimates/generate", headers=fl_headers, json={})
    assert low_res.status_code == 201
    low = low_res.json()
    assert low["overall_complexity"] == "Low"
    assert low["budget_variance"]["status"] == "ALIGNED"
    assert low["timeline_feasibility"]["status"] == "COMFORTABLE"
    assert low["is_estimate"] is True
    # Verify exact module math: Cost = Hours * Rate, Subtotal = Sum(Module Costs)
    for mod in low["modules"]:
        assert round(mod["estimated_hours"] * mod["hourly_rate"], 2) == mod["estimated_cost"]
    assert round(sum(m["estimated_cost"] for m in low["modules"]), 2) == low["module_cost_subtotal"]

    # Also verify FEASIBLE and TIGHT timeline statuses explicitly
    est_cal = low["timeline_feasibility"]["estimated_calendar_days"]
    est_work = low["timeline_feasibility"]["estimated_working_days"]
    feasible_pid = await _seed_project(
        test_env,
        name="Portfolio Feasible",
        description="Simple home page and blog articles section.",
        budget=21000,
        duration_days=est_cal,
    )
    feasible_res = await ac.post(f"/api/projects/{feasible_pid}/estimates/generate", headers=fl_headers, json={})
    assert feasible_res.status_code == 201
    assert feasible_res.json()["timeline_feasibility"]["status"] == "FEASIBLE"

    if est_cal > est_work:
        tight_pid = await _seed_project(
            test_env,
            name="Portfolio Tight",
            description="Simple home page and blog articles section.",
            budget=21000,
            duration_days=est_work,
        )
        tight_res = await ac.post(f"/api/projects/{tight_pid}/estimates/generate", headers=fl_headers, json={})
        assert tight_res.status_code == 201
        assert tight_res.json()["timeline_feasibility"]["status"] == "TIGHT"

    # 2. MEDIUM complexity E-Commerce without payment/shipping specified (UNDER-SCOPED + Missing Detection)
    ecom_pid = await _seed_project(
        test_env,
        name="E-Commerce Website Development",
        description="I need an e-commerce website with a home page, about page, contact page, product display, and a simple shopping cart. It should work on mobile and handle orders 5 days a week.",
        budget=16000,
        duration_days=5,
    )
    ecom_res = await ac.post(f"/api/projects/{ecom_pid}/estimates/generate", headers=fl_headers, json={})
    assert ecom_res.status_code == 201
    ecom = ecom_res.json()
    assert ecom["project_type"] == "E-Commerce Web Platform"
    assert ecom["overall_complexity"] == "Medium"
    assert ecom["budget_variance"]["status"] == "UNDER-SCOPED"
    assert ecom["timeline_feasibility"]["status"] == "UNREALISTIC"
    assert len(ecom["why_this_budget"]) >= 3
    # Payment gateway must NOT be silently included in modules, MUST appear as Critical missing requirement
    assert not any(m["module_key"] == "payment_gateway" for m in ecom["modules"])
    missing_titles = " ".join(m["title"].lower() for m in ecom["missing_requirements"])
    assert "payment gateway" in missing_titles
    assert "shipping" in missing_titles
    assert "inventory" in missing_titles
    assert "admin dashboard" in missing_titles

    # Verify official project budget was NEVER modified by estimator
    proj_after = await test_env["db"].projects.find_one({"id": ecom_pid})
    assert proj_after["budget"] == 16000

    # 3. HIGH complexity E-Commerce when optional modules are confirmed or explicitly specified
    high_res = await ac.post(
        f"/api/projects/{ecom_pid}/estimates/generate",
        headers=fl_headers,
        json={"confirmed_optional_modules": ["payment_gateway", "shipping_tracking", "admin_dashboard", "auth_rbac"]},
    )
    assert high_res.status_code == 201
    high = high_res.json()
    assert high["overall_complexity"] == "High"
    assert any(m["module_key"] == "payment_gateway" and m["is_optional_confirmed"] for m in high["modules"])
    assert high["total_engineering_hours"] > ecom["total_engineering_hours"]
    assert high["estimated_cost_midpoint"] > ecom["estimated_cost_midpoint"]


@pytest.mark.asyncio
async def test_config_rates_reproducibility_comfortable_budget_and_auth(test_env):
    ac = test_env["client"]
    fl_headers = test_env["fl_headers"]
    cl_headers = test_env["cl_headers"]
    other_headers = test_env["other_headers"]

    pid = await _seed_project(
        test_env,
        name="Booking Portal",
        description="Appointment booking and scheduling portal with contact page and login.",
        budget=150000,
        duration_days=14,
    )

    # Unauthorized user blocked (403)
    assert (await ac.post(f"/api/projects/{pid}/estimates/generate", headers=other_headers, json={})).status_code == 403
    # Client cannot update hourly rate config (403)
    assert (
        await ac.put(
            "/api/estimates/config",
            headers=cl_headers,
            json={"project_id": pid, "currency": "₹"},
        )
    ).status_code == 403

    # Freelancer updates custom hourly rates
    cfg_res = await ac.put(
        "/api/estimates/config",
        headers=fl_headers,
        json={
            "project_id": pid,
            "currency": "₹",
            "hourly_rates": {
                "frontend_rate": 1000,
                "backend_rate": 1200,
                "database_rate": 900,
                "integration_rate": 1300,
                "ui_ux_rate": 800,
                "qa_devops_rate": 750,
            },
            "hours_per_working_day": 6.0,
            "parallel_team_factor": 1.0,
            "contingency_percent": 10.0,
        },
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["is_custom"] is True

    # Run twice with identical inputs -> identical deterministic numbers (reproducible)
    r1 = (await ac.post(f"/api/projects/{pid}/estimates/generate", headers=fl_headers, json={})).json()
    r2 = (await ac.post(f"/api/projects/{pid}/estimates/generate", headers=fl_headers, json={})).json()
    assert r1["total_engineering_hours"] == r2["total_engineering_hours"]
    assert r1["module_cost_subtotal"] == r2["module_cost_subtotal"]
    assert r1["estimated_cost_midpoint"] == r2["estimated_cost_midpoint"]
    assert r1["budget_variance"]["status"] == "COMFORTABLE"

    # Client can view saved estimate history & latest estimate
    hist = await ac.get(f"/api/projects/{pid}/estimates", headers=cl_headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 2
    latest = await ac.get(f"/api/projects/{pid}/estimates/latest", headers=cl_headers)
    assert latest.status_code == 200
    assert latest.json()["id"] == r2["id"]
