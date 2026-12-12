from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_current_user
from ..models.user import FreelancerPublicOut

router = APIRouter(prefix="/api/freelancers", tags=["Freelancer Directory"])


async def _enrich_freelancer(db: AsyncIOMotorDatabase, user: Dict[str, Any]) -> Dict[str, Any]:
    fid = user["id"]
    completed_count = await db.projects.count_documents({"freelancer_id": fid, "status": "completed"})
    active_count = await db.projects.count_documents(
        {"freelancer_id": fid, "status": {"$in": ["brief_pending", "scope_review", "planning", "active"]}}
    )
    return {
        "id": fid,
        "name": user.get("name", ""),
        "email": user.get("email", ""),
        "title": user.get("title", ""),
        "skills": user.get("skills", []),
        "experience": user.get("experience", ""),
        "experience_years": int(user.get("experience_years", 0) or 0),
        "portfolio_url": user.get("portfolio_url", ""),
        "availability": user.get("availability", "available"),
        "bio": user.get("bio", ""),
        "is_demo": bool(user.get("is_demo", False)),
        "completed_projects_count": completed_count,
        "active_projects_count": active_count,
        "created_at": user.get("created_at", ""),
    }


@router.get("", response_model=List[FreelancerPublicOut])
async def list_freelancers(
    q: Optional[str] = Query(default=None, description="Search by name, title, or skills"),
    skill: Optional[str] = Query(default=None, description="Filter by technology/skill"),
    min_experience: Optional[int] = Query(default=None, ge=0, description="Minimum years of experience"),
    availability: Optional[str] = Query(default=None),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """List registered freelancers from MongoDB with search, filtering, and demo-mode isolation."""
    caller_is_demo = bool(current_user.get("is_demo", False))
    query: Dict[str, Any] = {
        "role": "freelancer",
        "is_demo": True if caller_is_demo else {"$ne": True},
    }
    if availability and availability != "all":
        query["availability"] = availability
    if min_experience is not None and min_experience > 0:
        query["experience_years"] = {"$gte": min_experience}

    docs = await db.users.find(query, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(length=500)

    q_lower = (q or "").strip().lower()
    skill_lower = (skill or "").strip().lower()

    results = []
    for doc in docs:
        skills_list = doc.get("skills") or []
        skills_joined = " ".join(skills_list).lower()
        if q_lower:
            haystack = f"{doc.get('name', '')} {doc.get('title', '')} {doc.get('bio', '')} {skills_joined}".lower()
            if q_lower not in haystack:
                continue
        if skill_lower and not any(skill_lower in s.lower() for s in skills_list):
            continue
        results.append(await _enrich_freelancer(db, doc))

    return results


@router.get("/{freelancer_id}", response_model=FreelancerPublicOut)
async def get_freelancer_profile(
    freelancer_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    caller_is_demo = bool(current_user.get("is_demo", False))
    doc = await db.users.find_one(
        {
            "id": freelancer_id,
            "role": "freelancer",
            "is_demo": True if caller_is_demo else {"$ne": True},
        },
        {"_id": 0, "password_hash": 0},
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Freelancer profile not found.")
    return await _enrich_freelancer(db, doc)
