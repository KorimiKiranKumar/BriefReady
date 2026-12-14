import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from motor.motor_asyncio import AsyncIOMotorDatabase
from .auth_service import hash_password, utc_now_iso
from .estimation_service import generate_project_estimate
from .risk_service import generate_risk_assessment

DEMO_CLIENT_ID = "demo-client-briefready"
DEMO_CLIENT_EMAIL = "demo.client@briefready.demo"

DEMO_FREELANCER_ID = "demo-freelancer-briefready"
DEMO_FREELANCER_EMAIL = "demo.freelancer@briefready.demo"

DEMO_SECONDARY_FREELANCER_ID = "demo-freelancer-kavya"
DEMO_SECONDARY_FREELANCER_EMAIL = "kavya.demo@briefready.demo"

_demo_seed_lock = asyncio.Lock()


def _date_offset(days: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()


def _iso_offset(hours: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


async def _insert_if_missing(coll: Any, doc: Dict[str, Any]) -> bool:
    """Insert a deterministic demo record only if neither its ID nor unique keys exist."""
    if coll is None:
        return False
    existing = await coll.find_one({"id": doc["id"]}, {"_id": 1})
    if existing:
        return False
    await coll.insert_one(dict(doc))
    return True


async def _ensure_demo_user(db: AsyncIOMotorDatabase, doc: Dict[str, Any]) -> Dict[str, Any]:
    """Create a demo user safely without ever modifying or overwriting any real user record."""
    existing_by_id = await db.users.find_one({"id": doc["id"]}, {"_id": 0, "password_hash": 0})
    if existing_by_id:
        return existing_by_id

    existing_by_email = await db.users.find_one({"email": doc["email"]}, {"_id": 0, "password_hash": 0})
    if existing_by_email:
        # Safety check: if a non-demo record somehow owns this email, never overwrite or hijack it.
        if not existing_by_email.get("is_demo"):
            raise RuntimeError(f"Reserved demo email collision detected for {doc['email']}")
        return existing_by_email

    to_insert = dict(doc)
    if not to_insert.get("password_hash"):
        to_insert["password_hash"] = hash_password(secrets.token_urlsafe(32))
    await db.users.insert_one(to_insert)
    sanitized = dict(to_insert)
    sanitized.pop("password_hash", None)
    return sanitized


async def ensure_demo_accounts_seeded(db: AsyncIOMotorDatabase) -> Dict[str, Any]:
    """
    Idempotently seed two completely separate demo accounts (Demo Client & Demo Freelancer)
    plus isolated sample projects, briefs, proposals, clarifications, estimates, risks,
    messages, ideas, and notifications.

    Guarantees:
    - Never deletes, renames, resets, or modifies any real user account or real user data.
    - Generates high-entropy random password hashes so no hardcoded password is needed.
    """
    async with _demo_seed_lock:
        # Fast path: if demo users, projects, and final seed notification already exist, skip 60+ round-trips.
        c_exists, f_exists, f2_exists, proj_count, tail_notif = await asyncio.gather(
            db.users.find_one({"id": DEMO_CLIENT_ID, "is_demo": True}, {"_id": 1}),
            db.users.find_one({"id": DEMO_FREELANCER_ID, "is_demo": True}, {"_id": 1}),
            db.users.find_one({"id": DEMO_SECONDARY_FREELANCER_ID, "is_demo": True}, {"_id": 1}),
            db.projects.count_documents(
                {"id": {"$in": ["demo-proj-ecommerce", "demo-proj-ai-support", "demo-proj-analytics"]}}
            ),
            db.notifications.find_one({"id": "demo-notif-f2"}, {"_id": 1}),
        )
        if c_exists and f_exists and f2_exists and proj_count == 3 and tail_notif:
            return {
                "client_id": DEMO_CLIENT_ID,
                "freelancer_id": DEMO_FREELANCER_ID,
            }

        now = utc_now_iso()

        demo_client_doc = {
            "id": DEMO_CLIENT_ID,
            "name": "Aarav Mehta",
            "email": DEMO_CLIENT_EMAIL,
            "role": "client",
            "company": "NovaCommerce Labs",
            "title": "Head of Product (Demo Client)",
            "skills": [],
            "experience": "",
            "experience_years": 0,
            "portfolio_url": "",
            "availability": "available",
            "bio": (
                "Product leader at NovaCommerce Labs evaluating B2B storefronts, AI customer triage tools, "
                "and transparent scope governance on BriefReady."
            ),
            "is_demo": True,
            "created_at": _iso_offset(-240),
            "updated_at": now,
        }

        demo_freelancer_doc = {
            "id": DEMO_FREELANCER_ID,
            "name": "Priya Nair",
            "email": DEMO_FREELANCER_EMAIL,
            "role": "freelancer",
            "company": "",
            "title": "Senior Full-Stack & AI Product Engineer",
            "skills": [
                "React",
                "FastAPI",
                "Python",
                "MongoDB",
                "Tailwind CSS",
                "Razorpay / Stripe",
                "WebSockets",
                "LLM Integration",
            ],
            "experience": (
                "6+ years building SaaS dashboards, B2B e-commerce checkouts, and AI automation pipelines. "
                "Portfolio Samples: (1) MediTrack Telehealth Portal (React + FastAPI scheduling & billing); "
                "(2) FinPulse SaaS Analytics (Real-time MRR tracking & automated PDF invoicing); "
                "(3) ShopSwift Checkout Engine (Multi-vendor catalog with Razorpay webhooks & SLA alerts)."
            ),
            "experience_years": 6,
            "portfolio_url": "https://brief-ready-umber.vercel.app",
            "availability": "available",
            "bio": (
                "Senior Full-Stack Engineer specializing in scope-disciplined product delivery, React + FastAPI "
                "platforms, payment gateways, and transparent budget/risk planning. Portfolio highlights include "
                "MediTrack Telehealth, FinPulse Analytics, and ShopSwift Checkout."
            ),
            "is_demo": True,
            "created_at": _iso_offset(-360),
            "updated_at": now,
        }

        demo_secondary_freelancer_doc = {
            "id": DEMO_SECONDARY_FREELANCER_ID,
            "name": "Kavya Deshmukh",
            "email": DEMO_SECONDARY_FREELANCER_EMAIL,
            "role": "freelancer",
            "company": "",
            "title": "UI/UX Systems & React Native Specialist",
            "skills": ["Figma", "React Native", "TypeScript", "Design Systems", "WCAG Accessibility"],
            "experience": (
                "4+ years designing mobile fintech and loyalty wallet apps. "
                "Portfolio Samples: EduSpark Learning App, PayEase Wallet Design System."
            ),
            "experience_years": 4,
            "portfolio_url": "https://brief-ready-umber.vercel.app",
            "availability": "part_time",
            "bio": "Product UI/UX designer and mobile engineer crafting high-conversion workflows.",
            "is_demo": True,
            "created_at": _iso_offset(-320),
            "updated_at": now,
        }

        client_user = await _ensure_demo_user(db, demo_client_doc)
        freelancer_user = await _ensure_demo_user(db, demo_freelancer_doc)
        await _ensure_demo_user(db, demo_secondary_freelancer_doc)

        # Sample Project IDs (all strictly prefixed with demo-)
        p1_id = "demo-proj-ecommerce"
        p2_id = "demo-proj-ai-support"
        p3_id = "demo-proj-analytics"

        req1_id = "demo-req-ecommerce"
        req2_id = "demo-req-ai-support"
        req3_id = "demo-req-pending-wallet"

        # ------------------------------------------------------------------
        # 1. Project Requests (2 accepted -> projects, 1 pending for live test)
        # ------------------------------------------------------------------
        req1_doc = {
            "id": req1_id,
            "client_id": DEMO_CLIENT_ID,
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_company": demo_client_doc["company"],
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "freelancer_email": DEMO_FREELANCER_EMAIL,
            "project_title": "NovaCommerce B2B Storefront & Checkout",
            "project_description": (
                "Build a B2B wholesale storefront with tiered dealer pricing, Razorpay checkout integration, "
                "order tracking, and role-based inventory admin controls."
            ),
            "detailed_requirements": (
                "We need a React + FastAPI B2B storefront for wholesale buyers. Core scope covers catalog search "
                "and filtering, dealer login authentication, shopping cart with bulk quantity discounts, Razorpay "
                "payment gateway checkout, order status tracking dashboard, and an admin panel to manage SKUs. "
                "Deadline is within 30 days and starting budget is INR 75,000."
            ),
            "required_skills": ["React", "FastAPI", "MongoDB", "Razorpay / Stripe"],
            "expected_deliverables": [
                "Dealer Auth & Role Access",
                "B2B Catalog & Bulk Cart",
                "Razorpay Checkout Integration",
                "Admin Inventory & Order Panel",
            ],
            "currency": "₹",
            "budget": 75000.0,
            "expected_deadline": _date_offset(24),
            "duration_days": 30,
            "attachments": [],
            "status": "accepted",
            "rejection_reason": "",
            "project_id": p1_id,
            "created_at": _iso_offset(-168),
            "updated_at": _iso_offset(-140),
        }

        req2_doc = {
            "id": req2_id,
            "client_id": DEMO_CLIENT_ID,
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_company": demo_client_doc["company"],
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "freelancer_email": DEMO_FREELANCER_EMAIL,
            "project_title": "AI Customer Support Triage & SLA Portal",
            "project_description": (
                "Web portal that categorizes incoming support tickets using AI, tracks SLA timers, "
                "and notifies account managers of escalations."
            ),
            "detailed_requirements": (
                "Build an AI-assisted ticket inbox with Gemini/LLM auto-tagging, priority queue filtering, "
                "real-time WebSocket notifications for SLA breaches, role-based agent dashboard, and CSV/PDF "
                "weekly exports. Budget target is INR 45,000 in 20 days."
            ),
            "required_skills": ["React", "FastAPI", "LLM Integration", "WebSockets"],
            "expected_deliverables": [
                "AI Ticket Classification Pipeline",
                "Agent Triage Queue UI",
                "SLA Escalation Alerts",
            ],
            "currency": "₹",
            "budget": 45000.0,
            "expected_deadline": _date_offset(14),
            "duration_days": 20,
            "attachments": [],
            "status": "accepted",
            "rejection_reason": "",
            "project_id": p2_id,
            "created_at": _iso_offset(-96),
            "updated_at": _iso_offset(-72),
        }

        req3_doc = {
            "id": req3_id,
            "client_id": DEMO_CLIENT_ID,
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_company": demo_client_doc["company"],
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "freelancer_email": DEMO_FREELANCER_EMAIL,
            "project_title": "Mobile Loyalty & Referral Wallet",
            "project_description": (
                "Customer loyalty points wallet with QR redemption codes, referral tracking, and coupon campaign analytics."
            ),
            "detailed_requirements": (
                "Clients earn reward credits on B2B repeat orders and redeem promo vouchers at checkout. "
                "Requires points ledger API, referral link attribution, and merchant campaign rules."
            ),
            "required_skills": ["React", "FastAPI", "MongoDB"],
            "expected_deliverables": [
                "Points Ledger Backend",
                "Referral Attribution Link Flow",
                "Merchant Campaign Dashboard",
            ],
            "currency": "₹",
            "budget": 55000.0,
            "expected_deadline": _date_offset(28),
            "duration_days": 28,
            "attachments": [],
            "status": "pending",
            "rejection_reason": "",
            "project_id": None,
            "created_at": _iso_offset(-6),
            "updated_at": _iso_offset(-6),
        }

        for rdoc in (req1_doc, req2_doc, req3_doc):
            await _insert_if_missing(db.project_requests, rdoc)

        # ------------------------------------------------------------------
        # 2. Sample Projects (active, scope_review, completed)
        # ------------------------------------------------------------------
        p1_doc = {
            "id": p1_id,
            "request_id": req1_id,
            "name": "NovaCommerce B2B Storefront & Checkout",
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_id": DEMO_CLIENT_ID,
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "description": req1_doc["project_description"],
            "required_skills": req1_doc["required_skills"],
            "currency": "₹",
            "original_budget": 75000.0,
            "budget": 89000.0,
            "original_duration_days": 30,
            "duration_days": 36,
            "original_deadline": _date_offset(24),
            "deadline": _date_offset(30),
            "status": "active",
            "initial_scope_status": "approved",
            "initial_scope_comments": "Initial storefront scope confirmed. Proceed with milestone 1 and checkout.",
            "initial_scope_approved_at": _iso_offset(-120),
            "current_version": 2,
            "created_at": _iso_offset(-140),
            "updated_at": _iso_offset(-2),
        }

        p2_doc = {
            "id": p2_id,
            "request_id": req2_id,
            "name": "AI Customer Support Triage & SLA Portal",
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_id": DEMO_CLIENT_ID,
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "description": req2_doc["project_description"],
            "required_skills": req2_doc["required_skills"],
            "currency": "₹",
            "original_budget": 45000.0,
            "budget": 45000.0,
            "original_duration_days": 20,
            "duration_days": 20,
            "original_deadline": _date_offset(14),
            "deadline": _date_offset(14),
            "status": "scope_review",
            "initial_scope_status": "pending_client_approval",
            "initial_scope_comments": "",
            "initial_scope_approved_at": None,
            "current_version": 0,
            "created_at": _iso_offset(-72),
            "updated_at": _iso_offset(-4),
        }

        p3_doc = {
            "id": p3_id,
            "request_id": None,
            "name": "SaaS Onboarding & Analytics Dashboard v1",
            "client_name": demo_client_doc["name"],
            "client_email": DEMO_CLIENT_EMAIL,
            "client_id": DEMO_CLIENT_ID,
            "freelancer_id": DEMO_FREELANCER_ID,
            "freelancer_name": demo_freelancer_doc["name"],
            "description": (
                "Completed telemetry dashboard with cohort retention charts, workspace onboarding wizard, "
                "and CSV/PDF executive summary exports."
            ),
            "required_skills": ["React", "FastAPI", "MongoDB", "Tailwind CSS"],
            "currency": "₹",
            "original_budget": 60000.0,
            "budget": 60000.0,
            "original_duration_days": 25,
            "duration_days": 25,
            "original_deadline": _date_offset(-5),
            "deadline": _date_offset(-5),
            "status": "completed",
            "initial_scope_status": "approved",
            "initial_scope_approved_at": _iso_offset(-600),
            "initial_scope_comments": "All KPI widgets and onboarding flow verified in production.",
            "current_version": 1,
            "created_at": _iso_offset(-650),
            "updated_at": _iso_offset(-120),
        }

        for pdoc in (p1_doc, p2_doc, p3_doc):
            await _insert_if_missing(db.projects, pdoc)

        # ------------------------------------------------------------------
        # 3. Project Briefs
        # ------------------------------------------------------------------
        p1_brief_snapshot = {
            "confirmed_requirements": [
                "Dealer authentication with JWT role isolation and tiered wholesale catalog pricing",
                "Shopping cart supporting bulk SKU quantity discounts and minimum order quantities",
                "Razorpay payment gateway integration with verified checkout callbacks",
                "Admin panel for SKU stock updates, pricing tiers, and order fulfillment tracking",
            ],
            "unclear_requirements": [
                "Exact dealer credit-limit terms (net-15 vs upfront payment only)",
            ],
            "missing_information": [
                "Shipping carrier webhook credentials for live dispatch tracking",
            ],
            "original_client_quotes": [
                "We need a React + FastAPI B2B storefront for wholesale buyers.",
                "Core scope covers catalog search, dealer login, bulk cart, Razorpay checkout, and SKU admin panel.",
            ],
            "deliverables_checklist": [
                {"title": "Dealer Auth & Role Access", "description": "JWT login and tiered catalog visibility", "category": "Backend"},
                {"title": "B2B Catalog & Bulk Cart", "description": "Searchable product grid with MOQ pricing rules", "category": "Frontend"},
                {"title": "Razorpay Checkout Integration", "description": "Order creation and webhook verification", "category": "Integration"},
                {"title": "Admin Inventory & Order Panel", "description": "SKU stock editor and fulfillment status board", "category": "Core"},
            ],
            "questions_for_client": [
                "Should dealer accounts support GSTIN capture during checkout?",
                "Which shipping courier API should be connected post-launch?",
            ],
            "suggested_assumptions": [
                "Standard INR currency formatting with single warehouse inventory deduction at order confirmation.",
            ],
            "extracted_metadata": {
                "target_platform": "Responsive Web (React + FastAPI)",
                "mentioned_budget": "₹75,000",
                "mentioned_timeline": "30 days",
                "client_goal_summary": "Launch a reliable B2B storefront with controlled scope and verified Razorpay checkout.",
            },
            "approved_features": [],
        }

        p1_brief_current = {
            **p1_brief_snapshot,
            "confirmed_requirements": p1_brief_snapshot["confirmed_requirements"]
            + ["Automated GST Invoice PDF Export with HSN tax summary on completed orders"],
            "deliverables_checklist": p1_brief_snapshot["deliverables_checklist"]
            + [
                {
                    "title": "GST Invoice PDF Template & Export API",
                    "description": "Downloadable tax invoice PDF with CGST/SGST breakdown per order",
                    "category": "Scope Change",
                }
            ],
            "approved_features": ["Automated GST Invoice PDF Export"],
        }

        brief1_doc = {
            "id": "demo-brief-ecommerce",
            "project_id": p1_id,
            "raw_client_request": req1_doc["detailed_requirements"],
            "ai_mode": "rule_based",
            "ai_model": "briefready-nlp-v1",
            "original_snapshot": p1_brief_snapshot,
            "current_brief": p1_brief_current,
            "created_by": DEMO_FREELANCER_ID,
            "created_at": _iso_offset(-136),
            "updated_at": _iso_offset(-48),
        }

        p2_brief_content = {
            "confirmed_requirements": [
                "Incoming support ticket ingestion and AI category + urgency tagging",
                "Agent triage queue with SLA countdown badges and priority sorting",
                "Real-time WebSocket breach alerts for high-priority client tickets",
            ],
            "unclear_requirements": [
                "Whether agents reply directly from email inside BriefReady or redirect to Zendesk",
            ],
            "missing_information": [
                "Expected daily ticket volume and LLM monthly token quota preference",
                "Exact SLA escalation matrix for P1 vs P2 incidents",
            ],
            "original_client_quotes": [
                "AI-assisted ticket inbox with auto-tagging, priority queue filtering, and WebSocket notifications.",
            ],
            "deliverables_checklist": [
                {"title": "AI Ticket Classification Pipeline", "description": "Prompt + fallback rule engine", "category": "AI"},
                {"title": "Agent Triage Queue UI", "description": "SLA badge filters and ticket inspection view", "category": "Frontend"},
                {"title": "SLA Escalation Alerts", "description": "WebSocket push notifications before breach", "category": "Backend"},
            ],
            "questions_for_client": [
                "What are your exact response SLA targets (hours) for High vs Urgent tickets?",
                "Do you already have an OpenAI/Gemini API key or should rule-based fallback run by default?",
            ],
            "suggested_assumptions": [
                "Supports webhook ingestion and deterministic rule fallback when LLM quota is unavailable.",
            ],
            "extracted_metadata": {
                "target_platform": "Web Portal",
                "mentioned_budget": "₹45,000",
                "mentioned_timeline": "20 days",
                "client_goal_summary": "Reduce ticket response times with AI triage and live SLA escalation alerts.",
            },
            "approved_features": [],
        }

        brief2_doc = {
            "id": "demo-brief-ai-support",
            "project_id": p2_id,
            "raw_client_request": req2_doc["detailed_requirements"],
            "ai_mode": "rule_based",
            "ai_model": "briefready-nlp-v1",
            "original_snapshot": p2_brief_content,
            "current_brief": p2_brief_content,
            "created_by": DEMO_FREELANCER_ID,
            "created_at": _iso_offset(-68),
            "updated_at": _iso_offset(-64),
        }

        p3_brief_content = {
            "confirmed_requirements": [
                "Guided multi-step workspace onboarding checklist",
                "Cohort retention analytics and MRR summary charts",
                "CSV & PDF executive report download",
            ],
            "unclear_requirements": [],
            "missing_information": [],
            "original_client_quotes": [
                "Telemetry dashboard with cohort retention charts and onboarding wizard.",
            ],
            "deliverables_checklist": [
                {"title": "Onboarding Wizard Flow", "description": "4-step setup wizard with state persistence", "category": "Frontend"},
                {"title": "Cohort Analytics API", "description": "Aggregated retention queries in MongoDB", "category": "Backend"},
                {"title": "Executive Report Export", "description": "Clean PDF and CSV export", "category": "Core"},
            ],
            "questions_for_client": [],
            "suggested_assumptions": ["UTC-aligned weekly cohort grouping."],
            "extracted_metadata": {
                "target_platform": "SaaS Web App",
                "mentioned_budget": "₹60,000",
                "mentioned_timeline": "25 days",
                "client_goal_summary": "Deliver actionable onboarding funnel and cohort retention visibility.",
            },
            "approved_features": [],
        }

        brief3_doc = {
            "id": "demo-brief-analytics",
            "project_id": p3_id,
            "raw_client_request": p3_doc["description"],
            "ai_mode": "rule_based",
            "ai_model": "briefready-nlp-v1",
            "original_snapshot": p3_brief_content,
            "current_brief": p3_brief_content,
            "created_by": DEMO_FREELANCER_ID,
            "created_at": _iso_offset(-640),
            "updated_at": _iso_offset(-120),
        }

        for bdoc in (brief1_doc, brief2_doc, brief3_doc):
            await _insert_if_missing(db.project_briefs, bdoc)

        # ------------------------------------------------------------------
        # 4. Deliverables (mix of completed, in_progress, pending)
        # ------------------------------------------------------------------
        deliverables_seed: List[Dict[str, Any]] = [
            {
                "id": "demo-deliv-1",
                "project_id": p1_id,
                "title": "Dealer Auth & Role Access",
                "description": "JWT login and tiered catalog visibility",
                "category": "Backend",
                "status": "completed",
                "is_completed": True,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 1,
                "created_at": _iso_offset(-120),
                "updated_at": _iso_offset(-96),
            },
            {
                "id": "demo-deliv-2",
                "project_id": p1_id,
                "title": "B2B Catalog & Bulk Cart",
                "description": "Searchable product grid with MOQ pricing rules",
                "category": "Frontend",
                "status": "completed",
                "is_completed": True,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 1,
                "created_at": _iso_offset(-120),
                "updated_at": _iso_offset(-72),
            },
            {
                "id": "demo-deliv-3",
                "project_id": p1_id,
                "title": "Razorpay Checkout Integration",
                "description": "Order creation and webhook verification",
                "category": "Integration",
                "status": "in_progress",
                "is_completed": False,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 1,
                "created_at": _iso_offset(-120),
                "updated_at": _iso_offset(-12),
            },
            {
                "id": "demo-deliv-4",
                "project_id": p1_id,
                "title": "GST Invoice PDF Template & Export API",
                "description": "Downloadable tax invoice PDF with CGST/SGST breakdown",
                "category": "Scope Change",
                "status": "pending",
                "is_completed": False,
                "source": "approved_proposal",
                "proposal_id": "demo-prop-gst-invoice",
                "version_added": 2,
                "created_at": _iso_offset(-48),
                "updated_at": _iso_offset(-48),
            },
            {
                "id": "demo-deliv-5",
                "project_id": p2_id,
                "title": "AI Ticket Classification Pipeline",
                "description": "Prompt + fallback rule engine",
                "category": "AI",
                "status": "pending",
                "is_completed": False,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 0,
                "created_at": _iso_offset(-64),
                "updated_at": _iso_offset(-64),
            },
            {
                "id": "demo-deliv-6",
                "project_id": p2_id,
                "title": "Agent Triage Queue UI",
                "description": "SLA badge filters and ticket inspection view",
                "category": "Frontend",
                "status": "pending",
                "is_completed": False,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 0,
                "created_at": _iso_offset(-64),
                "updated_at": _iso_offset(-64),
            },
            {
                "id": "demo-deliv-7",
                "project_id": p3_id,
                "title": "Onboarding Wizard Flow",
                "description": "4-step setup wizard with state persistence",
                "category": "Frontend",
                "status": "completed",
                "is_completed": True,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 1,
                "created_at": _iso_offset(-600),
                "updated_at": _iso_offset(-160),
            },
            {
                "id": "demo-deliv-8",
                "project_id": p3_id,
                "title": "Cohort Analytics API & Executive PDF",
                "description": "Aggregated retention queries and PDF summary",
                "category": "Backend",
                "status": "completed",
                "is_completed": True,
                "source": "initial_brief",
                "proposal_id": None,
                "version_added": 1,
                "created_at": _iso_offset(-600),
                "updated_at": _iso_offset(-120),
            },
        ]
        for ddoc in deliverables_seed:
            await _insert_if_missing(db.deliverables, ddoc)

        # ------------------------------------------------------------------
        # 5. Clarifications
        # ------------------------------------------------------------------
        clarifications_seed = [
            {
                "id": "demo-clar-1",
                "project_id": p1_id,
                "question": "Should dealer checkout capture business GSTIN numbers for B2B tax compliance?",
                "context": "Impacts checkout form fields and invoice storage schema.",
                "answer": "Yes, require valid 15-character GSTIN for B2B orders above INR 10,000.",
                "client_clarification_request": "",
                "thread": [
                    {
                        "sender_role": "freelancer",
                        "sender_name": demo_freelancer_doc["name"],
                        "message": "Should dealer checkout capture business GSTIN numbers for B2B tax compliance?",
                        "created_at": _iso_offset(-130),
                    },
                    {
                        "sender_role": "client",
                        "sender_name": demo_client_doc["name"],
                        "message": "Yes, require valid 15-character GSTIN for B2B orders above INR 10,000.",
                        "created_at": _iso_offset(-124),
                    },
                ],
                "status": "applied_to_brief",
                "asked_by_id": DEMO_FREELANCER_ID,
                "asked_by_name": demo_freelancer_doc["name"],
                "answered_by_id": DEMO_CLIENT_ID,
                "answered_by_name": demo_client_doc["name"],
                "answered_at": _iso_offset(-124),
                "applied_at": _iso_offset(-122),
                "created_at": _iso_offset(-130),
                "updated_at": _iso_offset(-122),
            },
            {
                "id": "demo-clar-2",
                "project_id": p1_id,
                "question": "Which logistics partner API (Shiprocket or Delhivery) should provide tracking updates?",
                "context": "Detected as missing specification in original brief.",
                "answer": "",
                "client_clarification_request": "",
                "thread": [
                    {
                        "sender_role": "freelancer",
                        "sender_name": demo_freelancer_doc["name"],
                        "message": "Which logistics partner API (Shiprocket or Delhivery) should provide tracking updates?",
                        "created_at": _iso_offset(-10),
                    }
                ],
                "status": "pending",
                "asked_by_id": DEMO_FREELANCER_ID,
                "asked_by_name": demo_freelancer_doc["name"],
                "answered_by_id": None,
                "answered_by_name": None,
                "answered_at": None,
                "applied_at": None,
                "created_at": _iso_offset(-10),
                "updated_at": _iso_offset(-10),
            },
            {
                "id": "demo-clar-3",
                "project_id": p2_id,
                "question": "What exact SLA response time thresholds should trigger Urgent vs High escalation alerts?",
                "context": "Required before locking initial AI Support Portal scope.",
                "answer": "",
                "client_clarification_request": "",
                "thread": [
                    {
                        "sender_role": "freelancer",
                        "sender_name": demo_freelancer_doc["name"],
                        "message": "What exact SLA response time thresholds should trigger Urgent vs High escalation alerts?",
                        "created_at": _iso_offset(-18),
                    }
                ],
                "status": "pending",
                "asked_by_id": DEMO_FREELANCER_ID,
                "asked_by_name": demo_freelancer_doc["name"],
                "answered_by_id": None,
                "answered_by_name": None,
                "answered_at": None,
                "applied_at": None,
                "created_at": _iso_offset(-18),
                "updated_at": _iso_offset(-18),
            },
        ]
        for cdoc in clarifications_seed:
            await _insert_if_missing(db.clarifications, cdoc)

        # ------------------------------------------------------------------
        # 6. Feature Proposals (approved, pending_approval, modification_requested, draft)
        # ------------------------------------------------------------------
        proposals_seed = [
            {
                "id": "demo-prop-gst-invoice",
                "project_id": p1_id,
                "title": "Automated GST Invoice PDF Export",
                "description": (
                    "Generate compliant B2B tax invoices with dealer GSTIN, HSN codes, and itemized CGST/SGST "
                    "tax breakdown immediately after Razorpay payment confirmation."
                ),
                "reason": "Client requested B2B GSTIN capture after initial brief; wholesale buyers need tax invoices.",
                "client_benefits": "Eliminates manual accounting exports and speeds up B2B buyer reconciliation.",
                "estimated_days": 6,
                "estimated_cost": 14000.0,
                "additional_deliverables": [
                    {
                        "title": "GST Invoice PDF Template & Export API",
                        "description": "Downloadable tax invoice PDF with CGST/SGST breakdown",
                    }
                ],
                "supporting_notes": "Adds +6 days and +INR 14,000 cleanly tracked via Scope Version v2.",
                "status": "approved",
                "proposed_by_id": DEMO_FREELANCER_ID,
                "proposed_by_name": demo_freelancer_doc["name"],
                "decided_by_id": DEMO_CLIENT_ID,
                "decided_by_name": demo_client_doc["name"],
                "decided_at": _iso_offset(-48),
                "client_comments": "Approved! GST invoice generation is essential for wholesale accounts.",
                "ai_suggestion_origin": False,
                "created_at": _iso_offset(-72),
                "updated_at": _iso_offset(-48),
            },
            {
                "id": "demo-prop-whatsapp-alerts",
                "project_id": p1_id,
                "title": "WhatsApp Live Order Alerts & Dispatch Tracking",
                "description": (
                    "Send automated WhatsApp status updates to wholesale dealers when orders are confirmed, "
                    "packed, and dispatched with courier tracking links."
                ),
                "reason": "Out-of-scope messaging integration requested during milestone 2 check-in.",
                "client_benefits": "Reduces support follow-up calls by ~40% and keeps B2B buyers informed automatically.",
                "estimated_days": 5,
                "estimated_cost": 12500.0,
                "additional_deliverables": [
                    {
                        "title": "WhatsApp Cloud API Webhook Adapter",
                        "description": "Template message sender + delivery status log",
                    },
                    {
                        "title": "Dispatch Tracking Opt-In Toggle",
                        "description": "Client notification preferences on checkout",
                    },
                ],
                "supporting_notes": "Requires Meta Business template approval; does not change official scope until approved.",
                "status": "pending_approval",
                "proposed_by_id": DEMO_FREELANCER_ID,
                "proposed_by_name": demo_freelancer_doc["name"],
                "decided_by_id": None,
                "decided_by_name": None,
                "decided_at": None,
                "client_comments": "",
                "ai_suggestion_origin": True,
                "created_at": _iso_offset(-14),
                "updated_at": _iso_offset(-14),
            },
            {
                "id": "demo-prop-slack-digest",
                "project_id": p2_id,
                "title": "Slack & Teams Daily SLA Digest Bot",
                "description": (
                    "Post automated morning SLA risk summaries and unanswered P1 ticket counts directly into "
                    "leadership Slack channels."
                ),
                "reason": "Requested during stakeholder review to surface daily SLA health without opening the portal.",
                "client_benefits": "Keeps ops leadership updated automatically every morning at 9 AM.",
                "estimated_days": 4,
                "estimated_cost": 9500.0,
                "additional_deliverables": [
                    {
                        "title": "Slack Incoming Webhook Digest Job",
                        "description": "Scheduled summary formatter and retry queue",
                    }
                ],
                "supporting_notes": "Awaiting revised scope without Microsoft Teams connector.",
                "status": "modification_requested",
                "proposed_by_id": DEMO_FREELANCER_ID,
                "proposed_by_name": demo_freelancer_doc["name"],
                "decided_by_id": DEMO_CLIENT_ID,
                "decided_by_name": demo_client_doc["name"],
                "decided_at": _iso_offset(-20),
                "client_comments": "Please scope Slack-only for Phase 1 so cost stays under INR 7,000.",
                "ai_suggestion_origin": True,
                "created_at": _iso_offset(-30),
                "updated_at": _iso_offset(-20),
            },
            {
                "id": "demo-prop-draft-sso",
                "project_id": p2_id,
                "title": "Google Workspace SAML / SSO Login",
                "description": "Allow internal support managers to sign in using corporate Google Workspace SSO.",
                "reason": "Drafted from AI suggestion for enterprise IT compliance.",
                "client_benefits": "Centralizes employee offboarding and role management.",
                "estimated_days": 4,
                "estimated_cost": 11000.0,
                "additional_deliverables": [
                    {"title": "OIDC / SAML Auth Middleware", "description": "Enterprise identity provider handshake"}
                ],
                "supporting_notes": "Saved as freelancer draft pending initial scope lock.",
                "status": "draft",
                "proposed_by_id": DEMO_FREELANCER_ID,
                "proposed_by_name": demo_freelancer_doc["name"],
                "decided_by_id": None,
                "decided_by_name": None,
                "decided_at": None,
                "client_comments": "",
                "ai_suggestion_origin": True,
                "created_at": _iso_offset(-8),
                "updated_at": _iso_offset(-8),
            },
        ]
        for prdoc in proposals_seed:
            await _insert_if_missing(db.feature_proposals, prdoc)

        # ------------------------------------------------------------------
        # 7. Scope Versions (v1 & v2 on p1, v1 on p3 -> real Change-Order PDF)
        # ------------------------------------------------------------------
        versions_seed = [
            {
                "id": "demo-ver-p1-v1",
                "project_id": p1_id,
                "version_number": 1,
                "version_label": "v1 — Initial Scope",
                "change_type": "initial_brief",
                "feature_name": "Initial Approved Project Scope",
                "proposal_id": None,
                "freelancer_name": demo_freelancer_doc["name"],
                "client_name": demo_client_doc["name"],
                "decision_date": _iso_offset(-120),
                "budget_before": 75000.0,
                "budget_after": 75000.0,
                "deadline_before": _date_offset(24),
                "deadline_after": _date_offset(24),
                "duration_days_before": 30,
                "duration_days_after": 30,
                "previous_scope": {
                    "confirmed_requirements": p1_brief_snapshot["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p1_brief_snapshot["deliverables_checklist"]],
                    "approved_features": [],
                    "budget": 75000.0,
                    "duration_days": 30,
                    "deadline": _date_offset(24),
                },
                "updated_scope": {
                    "confirmed_requirements": p1_brief_snapshot["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p1_brief_snapshot["deliverables_checklist"]],
                    "approved_features": [],
                    "budget": 75000.0,
                    "duration_days": 30,
                    "deadline": _date_offset(24),
                },
                "comments": p1_doc["initial_scope_comments"],
                "created_at": _iso_offset(-120),
            },
            {
                "id": "demo-ver-p1-v2",
                "project_id": p1_id,
                "version_number": 2,
                "version_label": "v2 — Approved Change Order",
                "change_type": "feature_approved",
                "feature_name": "Automated GST Invoice PDF Export",
                "proposal_id": "demo-prop-gst-invoice",
                "freelancer_name": demo_freelancer_doc["name"],
                "client_name": demo_client_doc["name"],
                "decision_date": _iso_offset(-48),
                "budget_before": 75000.0,
                "budget_after": 89000.0,
                "deadline_before": _date_offset(24),
                "deadline_after": _date_offset(30),
                "duration_days_before": 30,
                "duration_days_after": 36,
                "previous_scope": {
                    "confirmed_requirements": p1_brief_snapshot["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p1_brief_snapshot["deliverables_checklist"]],
                    "approved_features": [],
                    "budget": 75000.0,
                    "duration_days": 30,
                    "deadline": _date_offset(24),
                },
                "updated_scope": {
                    "confirmed_requirements": p1_brief_current["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p1_brief_current["deliverables_checklist"]],
                    "approved_features": ["Automated GST Invoice PDF Export"],
                    "budget": 89000.0,
                    "duration_days": 36,
                    "deadline": _date_offset(30),
                },
                "comments": "Approved! GST invoice generation is essential for wholesale accounts.",
                "created_at": _iso_offset(-48),
            },
            {
                "id": "demo-ver-p3-v1",
                "project_id": p3_id,
                "version_number": 1,
                "version_label": "v1 — Initial Scope",
                "change_type": "initial_brief",
                "feature_name": "Initial Approved Project Scope",
                "proposal_id": None,
                "freelancer_name": demo_freelancer_doc["name"],
                "client_name": demo_client_doc["name"],
                "decision_date": _iso_offset(-600),
                "budget_before": 60000.0,
                "budget_after": 60000.0,
                "deadline_before": _date_offset(-5),
                "deadline_after": _date_offset(-5),
                "duration_days_before": 25,
                "duration_days_after": 25,
                "previous_scope": {
                    "confirmed_requirements": p3_brief_content["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p3_brief_content["deliverables_checklist"]],
                    "approved_features": [],
                    "budget": 60000.0,
                    "duration_days": 25,
                    "deadline": _date_offset(-5),
                },
                "updated_scope": {
                    "confirmed_requirements": p3_brief_content["confirmed_requirements"],
                    "deliverables": [d["title"] for d in p3_brief_content["deliverables_checklist"]],
                    "approved_features": [],
                    "budget": 60000.0,
                    "duration_days": 25,
                    "deadline": _date_offset(-5),
                },
                "comments": "Initial approved baseline.",
                "created_at": _iso_offset(-600),
            },
        ]
        for vdoc in versions_seed:
            await _insert_if_missing(db.scope_versions, vdoc)

        # ------------------------------------------------------------------
        # 8. Two-Way Messages & Project Ideas
        # ------------------------------------------------------------------
        messages_seed = [
            {
                "id": "demo-msg-1",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "sender_id": DEMO_FREELANCER_ID,
                "sender_name": demo_freelancer_doc["name"],
                "sender_role": "freelancer",
                "recipient_id": DEMO_CLIENT_ID,
                "content": "Hi Aarav! Dealer Auth and Bulk Cart milestones are completed. Razorpay webhook testing is underway.",
                "attachments": [],
                "read_by": [DEMO_FREELANCER_ID, DEMO_CLIENT_ID],
                "created_at": _iso_offset(-24),
            },
            {
                "id": "demo-msg-2",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "sender_id": DEMO_CLIENT_ID,
                "sender_name": demo_client_doc["name"],
                "sender_role": "client",
                "recipient_id": DEMO_FREELANCER_ID,
                "content": "Great progress Priya! Can you also confirm how WhatsApp dispatch alerts would impact timeline?",
                "attachments": [],
                "read_by": [DEMO_CLIENT_ID],
                "created_at": _iso_offset(-15),
            },
            {
                "id": "demo-msg-3",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "sender_id": DEMO_FREELANCER_ID,
                "sender_name": demo_freelancer_doc["name"],
                "sender_role": "freelancer",
                "recipient_id": DEMO_CLIENT_ID,
                "content": "I submitted a formal Feature Proposal for WhatsApp Live Order Alerts (+5 days, +INR 12,500) so you can inspect the exact scope impact before approving.",
                "attachments": [],
                "read_by": [DEMO_FREELANCER_ID],
                "created_at": _iso_offset(-13),
            },
        ]
        for mdoc in messages_seed:
            await _insert_if_missing(db.project_messages, mdoc)

        ideas_seed = [
            {
                "id": "demo-idea-1",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "title": "Repeat-Order One-Click Reorder Button",
                "description": "Allow B2B buyers to duplicate last month's wholesale cart in one click from their order history.",
                "status": "Pending",
                "submitted_by_id": DEMO_FREELANCER_ID,
                "submitted_by_name": demo_freelancer_doc["name"],
                "submitted_by_role": "freelancer",
                "target_role": "client",
                "decided_by_id": None,
                "decided_by_name": None,
                "decision_note": "",
                "decided_at": None,
                "created_at": _iso_offset(-9),
                "updated_at": _iso_offset(-9),
            },
            {
                "id": "demo-idea-2",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "title": "Dealer CSV Quick-Order Upload",
                "description": "Let procurement managers upload SKU + quantity CSV sheets straight into the cart.",
                "status": "Approved",
                "submitted_by_id": DEMO_CLIENT_ID,
                "submitted_by_name": demo_client_doc["name"],
                "submitted_by_role": "client",
                "target_role": "freelancer",
                "decided_by_id": DEMO_FREELANCER_ID,
                "decided_by_name": demo_freelancer_doc["name"],
                "decision_note": "Added to post-checkout roadmap backlog.",
                "decided_at": _iso_offset(-36),
                "created_at": _iso_offset(-40),
                "updated_at": _iso_offset(-36),
            },
        ]
        for idoc in ideas_seed:
            await _insert_if_missing(db.project_ideas, idoc)

        # ------------------------------------------------------------------
        # 9. Budget Estimates & Risk Assessments (computed via real engines!)
        # ------------------------------------------------------------------
        existing_est_1 = await db.project_estimates.find_one({"project_id": p1_id}, {"_id": 1})
        if not existing_est_1:
            await generate_project_estimate(db, project=p1_doc, current_user=freelancer_user, include_contingency=True)

        existing_est_2 = await db.project_estimates.find_one({"project_id": p2_id}, {"_id": 1})
        if not existing_est_2:
            await generate_project_estimate(db, project=p2_doc, current_user=freelancer_user, include_contingency=True)

        existing_risk_1 = await db.project_risk_assessments.find_one({"project_id": p1_id}, {"_id": 1})
        if not existing_risk_1:
            await generate_risk_assessment(db, project=p1_doc, current_user=freelancer_user, use_ai_explanation=False)

        existing_risk_2 = await db.project_risk_assessments.find_one({"project_id": p2_id}, {"_id": 1})
        if not existing_risk_2:
            await generate_risk_assessment(db, project=p2_doc, current_user=freelancer_user, use_ai_explanation=False)

        # ------------------------------------------------------------------
        # 10. Activity Logs & Unread Notifications (strictly valid Literal types)
        # ------------------------------------------------------------------
        activities_seed = [
            {
                "id": "demo-act-1",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "actor_id": DEMO_CLIENT_ID,
                "actor_name": demo_client_doc["name"],
                "actor_role": "client",
                "action": "proposal_approved",
                "summary": "Approved feature proposal 'Automated GST Invoice PDF Export' (+6 days, +₹14,000) -> Version v2",
                "metadata": {"proposal_id": "demo-prop-gst-invoice"},
                "created_at": _iso_offset(-48),
            },
            {
                "id": "demo-act-2",
                "project_id": p1_id,
                "project_name": p1_doc["name"],
                "actor_id": DEMO_FREELANCER_ID,
                "actor_name": demo_freelancer_doc["name"],
                "actor_role": "freelancer",
                "action": "proposal_submitted",
                "summary": "Submitted feature proposal 'WhatsApp Live Order Alerts & Dispatch Tracking' (+5 days, +₹12,500)",
                "metadata": {"proposal_id": "demo-prop-whatsapp-alerts"},
                "created_at": _iso_offset(-14),
            },
            {
                "id": "demo-act-3",
                "project_id": p2_id,
                "project_name": p2_doc["name"],
                "actor_id": DEMO_FREELANCER_ID,
                "actor_name": demo_freelancer_doc["name"],
                "actor_role": "freelancer",
                "action": "initial_scope_shared",
                "summary": "Shared AI-clarified Initial Scope for client review",
                "metadata": {"project_id": p2_id},
                "created_at": _iso_offset(-64),
            },
        ]
        for adoc in activities_seed:
            await _insert_if_missing(db.activity_logs, adoc)

        notifications_seed = [
            {
                "id": "demo-notif-c1",
                "user_id": DEMO_CLIENT_ID,
                "project_id": p1_id,
                "type": "new_proposal",
                "title": "New Feature Proposal Waiting for Review",
                "message": "Priya Nair submitted 'WhatsApp Live Order Alerts & Dispatch Tracking' (+₹12,500, +5 days).",
                "link": f"/projects/{p1_id}/portal",
                "is_read": False,
                "created_at": _iso_offset(-14),
            },
            {
                "id": "demo-notif-c2",
                "user_id": DEMO_CLIENT_ID,
                "project_id": p2_id,
                "type": "initial_scope_shared",
                "title": "Initial Project Scope Ready for Approval",
                "message": "Review deliverables and AI brief for 'AI Customer Support Triage & SLA Portal'.",
                "link": f"/projects/{p2_id}/brief",
                "is_read": False,
                "created_at": _iso_offset(-18),
            },
            {
                "id": "demo-notif-f1",
                "user_id": DEMO_FREELANCER_ID,
                "project_id": req3_id,
                "type": "new_project_request",
                "title": "New Incoming Project Request",
                "message": "Aarav Mehta (NovaCommerce Labs) sent a ₹55,000 request for 'Mobile Loyalty & Referral Wallet'.",
                "link": "/freelancer/requests",
                "is_read": False,
                "created_at": _iso_offset(-6),
            },
            {
                "id": "demo-notif-f2",
                "user_id": DEMO_FREELANCER_ID,
                "project_id": p2_id,
                "type": "modification_requested",
                "title": "Proposal Modification Requested",
                "message": "Client requested scoping 'Slack & Teams Daily SLA Digest Bot' to Slack-only under ₹7,000.",
                "link": f"/projects/{p2_id}/proposals",
                "is_read": False,
                "created_at": _iso_offset(-20),
            },
        ]
        for ndoc in notifications_seed:
            await _insert_if_missing(db.notifications, ndoc)

        return {
            "client_id": client_user["id"],
            "freelancer_id": freelancer_user["id"],
        }
