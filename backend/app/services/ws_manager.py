import asyncio
import logging
from typing import Any, Dict, Optional, Set
from fastapi import WebSocket
from motor.motor_asyncio import AsyncIOMotorDatabase
from .auth_service import normalize_role, utc_now_iso

logger = logging.getLogger("briefready.ws")


class ConnectionManager:
    """Manages authenticated multi-session WebSocket connections and authorized project broadcasts."""

    def __init__(self) -> None:
        self._user_sockets: Dict[str, Set[WebSocket]] = {}
        self._socket_meta: Dict[WebSocket, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, user: Dict[str, Any]) -> None:
        await websocket.accept()
        user_id = user["id"]
        meta = {
            "user_id": user_id,
            "role": normalize_role(user.get("role")),
            "email": (user.get("email") or "").strip().lower(),
            "name": user.get("name", ""),
            "subscribed_projects": set(),
        }
        async with self._lock:
            self._user_sockets.setdefault(user_id, set()).add(websocket)
            self._socket_meta[websocket] = meta

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            meta = self._socket_meta.pop(websocket, None)
            if meta:
                uid = meta["user_id"]
                sockets = self._user_sockets.get(uid)
                if sockets:
                    sockets.discard(websocket)
                    if not sockets:
                        self._user_sockets.pop(uid, None)

    async def subscribe_project(self, websocket: WebSocket, project_id: str) -> None:
        async with self._lock:
            meta = self._socket_meta.get(websocket)
            if meta is not None:
                meta["subscribed_projects"].add(project_id)

    async def unsubscribe_project(self, websocket: WebSocket, project_id: str) -> None:
        async with self._lock:
            meta = self._socket_meta.get(websocket)
            if meta is not None:
                meta["subscribed_projects"].discard(project_id)

    async def _send_safe(self, websocket: WebSocket, payload: Dict[str, Any]) -> bool:
        try:
            await websocket.send_json(payload)
            return True
        except Exception:
            await self.disconnect(websocket)
            return False

    async def send_to_user(self, user_id: Optional[str], payload: Dict[str, Any]) -> None:
        if not user_id:
            return
        async with self._lock:
            sockets = list(self._user_sockets.get(user_id, set()))
        for ws in sockets:
            await self._send_safe(ws, payload)

    async def broadcast_project_event(
        self,
        db: AsyncIOMotorDatabase,
        *,
        project: Dict[str, Any],
        event: str,
        actor: Optional[Dict[str, Any]] = None,
        title: str = "",
        message: str = "",
        link: str = "",
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Deliver a real-time project event strictly to authorized participants
        (the assigned freelancer and assigned/email-matched client).
        """
        target_user_ids: Set[str] = set()
        if project.get("freelancer_id"):
            target_user_ids.add(project["freelancer_id"])
        if project.get("client_id"):
            target_user_ids.add(project["client_id"])
        else:
            client_email = (project.get("client_email") or "").strip().lower()
            if client_email:
                client_doc = await db.users.find_one(
                    {"email": client_email, "role": "client"}, {"id": 1}
                )
                if client_doc and client_doc.get("id"):
                    target_user_ids.add(client_doc["id"])

        payload = {
            "type": "briefready_event",
            "event": event,
            "project_id": project["id"],
            "project_name": project.get("name", ""),
            "actor_id": actor.get("id", "") if actor else "",
            "actor_name": actor.get("name", "") if actor else "",
            "actor_role": normalize_role(actor.get("role")) if actor else "",
            "title": title,
            "message": message,
            "link": link or f"/projects/{project['id']}",
            "data": data or {},
            "timestamp": utc_now_iso(),
        }

        for uid in target_user_ids:
            await self.send_to_user(uid, payload)

    async def send_request_event(
        self,
        *,
        target_user_ids: Set[str],
        event: str,
        request_doc: Dict[str, Any],
        actor: Dict[str, Any],
        title: str,
        message: str,
        link: str,
    ) -> None:
        payload = {
            "type": "briefready_event",
            "event": event,
            "project_id": request_doc.get("project_id") or request_doc["id"],
            "project_name": request_doc.get("project_title", ""),
            "actor_id": actor.get("id", ""),
            "actor_name": actor.get("name", ""),
            "actor_role": normalize_role(actor.get("role")),
            "title": title,
            "message": message,
            "link": link,
            "data": {
                "request_id": request_doc["id"],
                "project_id": request_doc.get("project_id"),
                "status": request_doc.get("status"),
            },
            "timestamp": utc_now_iso(),
        }
        for uid in target_user_ids:
            await self.send_to_user(uid, payload)


ws_manager = ConnectionManager()
