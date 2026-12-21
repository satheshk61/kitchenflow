import os
import time
from typing import Any, Optional
from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

app = FastAPI(title="KitchenFlow Multi-Device Sync")
API_TOKEN = os.getenv("SYNC_API_TOKEN", "").strip()

COLLECTIONS = (
    "menuItems",
    "recipeLines",
    "inventoryItems",
    "orders",
    "orderItems",
    "prepTimers",
    "packagingTasks",
)
# store[collection][record_id] = (updated_cursor_ms, record_dict)
STORE: dict[str, dict[str, tuple[int, dict[str, Any]]]] = {c: {} for c in COLLECTIONS}


def verify_auth(authorization: Optional[str], x_api_key: Optional[str]) -> None:
    if not API_TOKEN:
        return
    bearer = authorization.removeprefix("Bearer ").strip() if authorization and authorization.startswith("Bearer ") else ""
    key = (x_api_key or "").strip()
    if bearer != API_TOKEN and key != API_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing API token")


class SyncPushRequest(BaseModel):
    deviceId: str
    clientTimeEpochMs: int
    sinceCursorEpochMs: int = 0
    menuItems: list[dict[str, Any]] = []
    recipeLines: list[dict[str, Any]] = []
    inventoryItems: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    orderItems: list[dict[str, Any]] = []
    prepTimers: list[dict[str, Any]] = []
    packagingTasks: list[dict[str, Any]] = []


@app.get("/api/v1/health")
def health(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
):
    verify_auth(authorization, x_api_key)
    return {
        "status": "ok",
        "service": "kitchenflow-sync",
        "version": "1.0",
        "serverTimeEpochMs": int(time.time() * 1000),
    }


@app.post("/api/v1/sync/push")
def push_sync(
    payload: SyncPushRequest,
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
):
    verify_auth(authorization, x_api_key)
    now_ms = int(time.time() * 1000)
    data = payload.model_dump()
    accepted = 0
    for col in COLLECTIONS:
        for item in data.get(col, []):
            rec_id = item.get("id")
            if rec_id:
                STORE[col][rec_id] = (now_ms, item)
                accepted += 1
    return {
        "status": "ok",
        "serverCursorEpochMs": now_ms,
        "acceptedCount": accepted,
    }


@app.get("/api/v1/sync/pull")
def pull_sync(
    since: int = Query(default=0),
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
):
    verify_auth(authorization, x_api_key)
    now_ms = int(time.time() * 1000)
    resp: dict[str, Any] = {"serverCursorEpochMs": now_ms}
    for col in COLLECTIONS:
        resp[col] = [rec for (ts, rec) in STORE[col].values() if ts > since]
    return resp
