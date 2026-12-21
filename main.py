"""
KitchenFlow FastAPI Backend — Connected Multi-Device Sync & REST API (/api/v1)
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

app = FastAPI(
    title="KitchenFlow API",
    description="Smart Kitchen & Business Management System REST + WebSocket API",
    version="1.0.0",
)

# In-memory store for lightweight local demo / reference; replace with SQLAlchemy PostgreSQL session in production.
SYNC_OPS: Dict[str, dict] = {}
ORDERS: Dict[str, dict] = {}
QR_ASSIGNMENTS: Dict[str, str] = {}
ACTIVE_CONNECTIONS: List[WebSocket] = []


class CostCalcRequest(BaseModel):
    item_name: str
    base_cost_paise: int = Field(gt=0)
    commission_rate_pct: float = Field(ge=0, lt=100)
    target_margin_pct: float = Field(ge=0, lt=100)
    selling_price_paise: Optional[int] = None


class SyncOperationPayload(BaseModel):
    operation_id: str
    entity_type: str
    entity_id: str
    action: str
    payload: dict = {}


class QrAssignRequest(BaseModel):
    token: str
    order_id: str


@app.get("/health")
def health():
    return {"status": "ok", "service": "kitchenflow-api", "time": datetime.now(timezone.utc).isoformat()}


@app.post("/api/v1/recipes/calculate-cost")
def calculate_recipe_cost(req: CostCalcRequest):
    comm = req.commission_rate_pct / 100.0
    margin = req.target_margin_pct / 100.0
    denom = 1.0 - comm - margin
    if denom <= 0:
        raise HTTPException(status_code=400, detail="Commission + Target Margin must be less than 100%.")
    rec_price = round(req.base_cost_paise / denom)
    break_even = round(req.base_cost_paise / (1.0 - comm))
    active = req.selling_price_paise or rec_price
    comm_amt = round(active * comm)
    contrib = active - req.base_cost_paise - comm_amt
    contrib_margin = round((contrib / active) * 100.0, 2) if active > 0 else 0.0
    return {
        "item_name": req.item_name,
        "recommended_price_paise": rec_price,
        "break_even_price_paise": break_even,
        "commission_amount_paise": comm_amt,
        "contribution_paise": contrib,
        "contribution_margin_pct": contrib_margin,
    }


@app.post("/api/v1/sync")
def sync_operations(ops: List[SyncOperationPayload]):
    accepted = []
    skipped = []
    for op in ops:
        if op.operation_id in SYNC_OPS:
            skipped.append(op.operation_id)
            continue
        SYNC_OPS[op.operation_id] = op.model_dump()
        if op.entity_type == "ORDER":
            ORDERS[op.entity_id] = op.payload
        accepted.append(op.operation_id)
    return {"accepted": accepted, "skipped_duplicates": skipped}


@app.get("/api/v1/orders")
def list_orders():
    return {"orders": list(ORDERS.values()), "count": len(ORDERS)}


@app.post("/api/v1/qr/assign")
def assign_qr(req: QrAssignRequest):
    existing = QR_ASSIGNMENTS.get(req.token)
    if existing and existing != req.order_id:
        raise HTTPException(status_code=409, detail=f"QR token already assigned to order {existing}")
    QR_ASSIGNMENTS[req.token] = req.order_id
    return {"token": req.token, "order_id": req.order_id, "status": "assigned"}


@app.websocket("/api/v1/ws/kitchen")
async def kitchen_updates(ws: WebSocket):
    await ws.accept()
    ACTIVE_CONNECTIONS.append(ws)
    try:
        while True:
            data = await ws.receive_text()
            for conn in list(ACTIVE_CONNECTIONS):
                if conn != ws:
                    await conn.send_text(data)
    except WebSocketDisconnect:
        if ws in ACTIVE_CONNECTIONS:
            ACTIVE_CONNECTIONS.remove(ws)
