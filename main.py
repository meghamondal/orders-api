from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import Optional
import uuid
import time
import base64
import math

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After", "*"],
)

# ----------------------------
# Configuration
# ----------------------------

TOTAL_ORDERS = 59
RATE_LIMIT = 18
WINDOW = 10  # seconds

IDEMPOTENCY_STORE = {}
RATE_LIMIT_STORE = {}

# ----------------------------
# Rate Limiter
# ----------------------------

RATE_LIMIT_STORE = {}

def check_rate_limit(client_id: str):
    now = time.time()

    bucket = RATE_LIMIT_STORE.get(client_id)

    if bucket is None:
        bucket = {
            "window_start": now,
            "count": 0
        }
        RATE_LIMIT_STORE[client_id] = bucket

    # Reset the window after 10 seconds
    if now - bucket["window_start"] >= WINDOW:
        bucket["window_start"] = now
        bucket["count"] = 0

    if bucket["count"] >= RATE_LIMIT:
        retry_after = max(
            1,
            math.ceil(WINDOW - (now - bucket["window_start"]))
        )

        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded"},
            headers={"Retry-After": str(retry_after)}
        )

    bucket["count"] += 1
    return None


# ----------------------------
# POST /orders
# ----------------------------

@app.post("/orders", status_code=201)
def create_order(
    idempotency_key: Optional[str] = Header(
        None,
        alias="Idempotency-Key"
    ),
    client_id: Optional[str] = Header(
        "default",
        alias="X-Client-Id"
    )
):
    if not idempotency_key:
        raise HTTPException(
            status_code=400,
            detail="Missing Idempotency-Key"
        )

    response = check_rate_limit(client_id)
    if response is not None:
        return response

    if idempotency_key in IDEMPOTENCY_STORE:
        return JSONResponse(
            status_code=201,
            content=IDEMPOTENCY_STORE[idempotency_key]
        )

    order = {
        "id": str(uuid.uuid4())
    }

    IDEMPOTENCY_STORE[idempotency_key] = order

    return JSONResponse(
        status_code=201,
        content=order
    )

# ----------------------------
# GET /orders
# ----------------------------

@app.get("/orders")
def list_orders(
    limit: int = 10,
    cursor: Optional[str] = None,
    client_id: Optional[str] = Header(
        "default",
        alias="X-Client-Id"
    )
):
    response = check_rate_limit(client_id)
    if response is not None:
        return response

    if limit < 1:
        raise HTTPException(
            status_code=400,
            detail="limit must be >= 1"
        )

    start = 1

    if cursor:
        try:
            start = int(
                base64.b64decode(cursor.encode()).decode()
            )
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Invalid cursor"
            )

    end = min(start + limit - 1, TOTAL_ORDERS)

    items = [{"id": i} for i in range(start, end + 1)]

    next_cursor = None
    if end < TOTAL_ORDERS:
        next_cursor = base64.b64encode(
            str(end + 1).encode()
        ).decode()

    return {
        "items": items,
        "next_cursor": next_cursor
    }