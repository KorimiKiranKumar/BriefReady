from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project
from ..services.auth_service import decode_access_token, normalize_role
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["WebSocket Collaboration"])


async def _authenticate_ws(token: str, db: AsyncIOMotorDatabase) -> Optional[Dict[str, Any]]:
    if not token or db is None:
        return None
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
        if not user_id:
            return None
        user = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
        if not user:
            return None
        user["role"] = normalize_role(user.get("role"))
        if user["role"] not in ("freelancer", "client"):
            return None
        return user
    except Exception:
        return None


@router.websocket("/api/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Authenticated WebSocket endpoint for real-time Client <-> Freelancer sync.
    Token is supplied via ?token=<jwt> query parameter.
    """
    token = websocket.query_params.get("token", "").strip()
    user = await _authenticate_ws(token, db)
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return

    await ws_manager.connect(websocket, user)
    try:
        await websocket.send_json(
            {
                "type": "ws_connected",
                "user_id": user["id"],
                "role": user["role"],
            }
        )

        while True:
            msg = await websocket.receive_json()
            if not isinstance(msg, dict):
                continue
            action = msg.get("type")

            if action == "ping":
                await websocket.send_json({"type": "pong"})
            elif action == "subscribe_project":
                project_id = str(msg.get("project_id") or "").strip()
                if not project_id:
                    continue
                try:
                    await get_authorized_project(project_id, user, db)
                    await ws_manager.subscribe_project(websocket, project_id)
                    await websocket.send_json(
                        {"type": "subscribed", "project_id": project_id}
                    )
                except HTTPException as exc:
                    await websocket.send_json(
                        {"type": "error", "detail": exc.detail, "project_id": project_id}
                    )
            elif action == "unsubscribe_project":
                project_id = str(msg.get("project_id") or "").strip()
                if project_id:
                    await ws_manager.unsubscribe_project(websocket, project_id)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await ws_manager.disconnect(websocket)
