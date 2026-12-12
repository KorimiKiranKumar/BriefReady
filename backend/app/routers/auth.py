from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_current_user
from ..models.user import DemoLoginRequest, PasswordChange, TokenResponse, UserLogin, UserOut, UserRegister, UserUpdate
from ..services.auth_service import (
    create_access_token,
    hash_password,
    new_id,
    normalize_role,
    utc_now_iso,
    verify_password,
)
from ..services.demo_service import (
    DEMO_CLIENT_ID,
    DEMO_FREELANCER_ID,
    ensure_demo_accounts_seeded,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _sanitize_user(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    out.pop("password_hash", None)
    out["role"] = normalize_role(out.get("role"))
    return out


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister, db: AsyncIOMotorDatabase = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    now = utc_now_iso()
    user_id = new_id()
    cleaned_skills = [s.strip() for s in payload.skills if s.strip()]

    user_doc = {
        "id": user_id,
        "name": payload.name.strip(),
        "email": email,
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "company": (payload.company or "").strip() if payload.role == "client" else "",
        "title": (payload.title or "").strip(),
        "skills": cleaned_skills if payload.role == "freelancer" else [],
        "experience": (payload.experience or "").strip() if payload.role == "freelancer" else "",
        "experience_years": int(payload.experience_years or 0) if payload.role == "freelancer" else 0,
        "portfolio_url": (payload.portfolio_url or "").strip() if payload.role == "freelancer" else "",
        "availability": payload.availability if payload.role == "freelancer" else "available",
        "bio": (payload.bio or "").strip(),
        "created_at": now,
        "updated_at": now,
    }
    await db.users.insert_one(dict(user_doc))

    # Automatically link any projects assigned to this client email
    if payload.role == "client":
        await db.projects.update_many(
            {"client_email": email, "client_id": None},
            {"$set": {"client_id": user_id}},
        )

    token = create_access_token(user_id, email, payload.role)
    return {"access_token": token, "token_type": "bearer", "user": _sanitize_user(user_doc)}


@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, db: AsyncIOMotorDatabase = Depends(get_db)):
    email = payload.email.strip().lower()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if normalize_role(user.get("role")) == "client":
        await db.projects.update_many(
            {"client_email": email, "client_id": None},
            {"$set": {"client_id": user["id"]}},
        )

    role_norm = normalize_role(user["role"])
    token = create_access_token(user["id"], email, role_norm)
    return {"access_token": token, "token_type": "bearer", "user": _sanitize_user(user)}


@router.post("/demo-login", response_model=TokenResponse)
async def demo_login(payload: DemoLoginRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Authenticate cleanly as an isolated Demo Client or Demo Freelancer without exposing passwords."""
    await ensure_demo_accounts_seeded(db)
    target_id = DEMO_CLIENT_ID if payload.role == "client" else DEMO_FREELANCER_ID
    user = await db.users.find_one({"id": target_id, "is_demo": True})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo account is currently unavailable.",
        )

    role_norm = normalize_role(user["role"])
    email = user["email"].strip().lower()
    token = create_access_token(user["id"], email, role_norm)
    return {"access_token": token, "token_type": "bearer", "user": _sanitize_user(user)}


@router.get("/me", response_model=UserOut)
async def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserOut)
async def update_me(
    payload: UserUpdate,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    updates: Dict[str, Any] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.company is not None:
        updates["company"] = payload.company.strip()
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.bio is not None:
        updates["bio"] = payload.bio.strip()

    if current_user.get("role") == "freelancer":
        if payload.skills is not None:
            updates["skills"] = [s.strip() for s in payload.skills if s.strip()]
        if payload.experience is not None:
            updates["experience"] = payload.experience.strip()
        if payload.experience_years is not None:
            updates["experience_years"] = int(payload.experience_years)
        if payload.portfolio_url is not None:
            updates["portfolio_url"] = payload.portfolio_url.strip()
        if payload.availability is not None:
            updates["availability"] = payload.availability

    if updates:
        updates["updated_at"] = utc_now_iso()
        await db.users.update_one({"id": current_user["id"]}, {"$set": updates})

    updated = await db.users.find_one({"id": current_user["id"]}, {"_id": 0, "password_hash": 0})
    return updated


@router.post("/change-password")
async def change_password(
    payload: PasswordChange,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    user = await db.users.find_one({"id": current_user["id"]})
    if not user or not verify_password(payload.current_password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    await db.users.update_one(
        {"id": current_user["id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": utc_now_iso()}},
    )
    return {"message": "Password updated successfully."}
