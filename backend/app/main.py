"""RecallOps HTTP boundary. Run: python -m uvicorn backend.app.main:app."""

import hmac
import json
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent import Agent
from .config import Settings
from .memory import DemoMemory, HindsightMemory, ProviderUnavailable
from .models import CompareInput, FeedbackInput, IncidentInput
from .security import redact
from .store import Conflict, Store

ROOT = Path(__file__).resolve().parents[2]


def create_app(settings=None):
    settings = settings or Settings.from_env()
    Path(settings.database).parent.mkdir(parents=True, exist_ok=True)
    store = Store(settings.database)
    memory = HindsightMemory(settings) if settings.memory_provider == "hindsight" else DemoMemory(store)
    agent = Agent(settings, memory)
    app = FastAPI(
        title="RecallOps AI", version="1.0.0", docs_url=None if settings.production else "/docs", redoc_url=None
    )
    app.state.store, app.state.agent, app.state.memory = store, agent, memory
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
    )
    calls = defaultdict(deque)
    rate_lock = threading.Lock()
    sync_lock = threading.Lock()
    expensive = threading.BoundedSemaphore(4)

    @app.middleware("http")
    async def limits(request: Request, call_next):
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > 65536:
            return JSONResponse({"detail": "Request too large"}, status_code=413)
        # Also bound chunked requests, before Pydantic parses the body.
        if request.method == "POST":
            chunks = []
            received = 0
            async for chunk in request.stream():
                received += len(chunk)
                if received > 65536:
                    return JSONResponse({"detail": "Request too large"}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            }
        )
        return response

    def authorize(request: Request):
        if settings.api_key and not hmac.compare_digest(request.headers.get("x-api-key", ""), settings.api_key):
            raise HTTPException(401, "Valid application API key required")
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin not in settings.origins:
                raise HTTPException(403, "Origin not allowed")
            host = request.client.host if request.client else "unknown"
            with rate_lock:
                # Bound the limiter map as well as per-client queues.
                if len(calls) > 4096:
                    calls.clear()
                queue = calls[host]
                current = time.monotonic()
                while queue and queue[0] < current - 60:
                    queue.popleft()
                if len(queue) >= 30:
                    raise HTTPException(429, "Too many writes; retry in one minute")
                queue.append(current)

    def capacity():
        if not expensive.acquire(blocking=False):
            raise HTTPException(429, "Investigation capacity reached; retry shortly")
        try:
            yield
        finally:
            expensive.release()

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Incident not found"}, status_code=404)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {"detail": "Invalid request fields", "fields": [list(e["loc"]) for e in exc.errors()]}, status_code=422
        )

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ProviderUnavailable)
    async def unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/healthz")
    def health():
        return {"status": "ok", "version": "1.0.0"}

    @app.get("/api/settings", dependencies=[Depends(authorize)])
    def configuration():
        return {
            "memory_provider": settings.memory_provider,
            "memory_label": memory.label,
            "llm_provider": settings.llm_provider,
            "model": settings.llm_model,
            "bank": settings.bank,
            "auth_required": bool(settings.api_key),
        }

    @app.get("/api/readiness", dependencies=[Depends(authorize), Depends(capacity)])
    def readiness():
        try:
            return memory.health()
        except ProviderUnavailable as exc:
            return JSONResponse(
                {"available": False, "mode": settings.memory_provider, "detail": str(exc)}, status_code=503
            )

    @app.get("/api/stats", dependencies=[Depends(authorize)])
    def stats():
        return store.stats()

    @app.get("/api/incidents", dependencies=[Depends(authorize)])
    def incidents(limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
        return store.list_incidents(limit, offset)

    @app.post("/api/incidents", status_code=201, dependencies=[Depends(authorize)])
    def create(body: IncidentInput):
        return store.create({k: redact(v) for k, v in body.model_dump().items()})

    @app.get("/api/incidents/{identifier}", dependencies=[Depends(authorize)])
    def incident(identifier: str):
        return store.get(identifier)

    @app.post("/api/incidents/{identifier}/investigate", dependencies=[Depends(authorize), Depends(capacity)])
    def investigate(identifier: str):
        incident = store.get(identifier)
        if incident["status"] == "resolved":
            raise Conflict("Resolved incident cannot be reinvestigated")
        result = agent.investigate(incident)
        store.analysis(identifier, result, incident["version"])
        return store.get(identifier)

    def sync_pending():
        if not sync_lock.acquire(blocking=False):
            raise Conflict("Memory sync already running")
        try:
            for item in store.memories():
                expected = "synced" if settings.memory_provider == "hindsight" else "local"
                if item["sync_state"] == expected:
                    continue
                try:
                    state = memory.retain(item)
                    store.sync_result(item["incident_id"], state, content=item["content"])
                except ProviderUnavailable:
                    store.sync_result(item["incident_id"], "failed", "Hindsight retention failed; retry sync")
                    break
        finally:
            sync_lock.release()
        return {
            "synced": store.stats()["synced"],
            "pending": sum(m["sync_state"] in {"pending", "failed"} for m in store.memories()),
        }

    @app.post("/api/incidents/{identifier}/feedback", dependencies=[Depends(authorize), Depends(capacity)])
    def feedback(identifier: str, body: FeedbackInput):
        payload = {k: redact(v) if isinstance(v, str) else v for k, v in body.model_dump().items()}
        store.feedback(identifier, payload)
        try:
            sync_pending()
        except Conflict:
            pass  # The transactional outbox remains pending for the next retry.
        return {
            "incident": store.get(identifier),
            "sync": next(m["sync_state"] for m in store.memories() if m["incident_id"] == identifier),
        }

    @app.get("/api/memories", dependencies=[Depends(authorize)])
    def memories(q: str = Query("", max_length=500)):
        return [m for m in store.memories() if q.lower() in m["content"].lower()]

    @app.post("/api/memories/sync", dependencies=[Depends(authorize), Depends(capacity)])
    def sync():
        return sync_pending()

    @app.post("/api/compare", dependencies=[Depends(authorize), Depends(capacity)])
    def compare(body: CompareInput):
        incident = store.get(body.incident_id)
        baseline = agent.investigate(incident, use_memory=False)
        enhanced = agent.investigate(incident, use_memory=True)
        return {
            "baseline": baseline,
            "enhanced": enhanced,
            "qualification": "Same planner and incident. Memory context changes. Timing includes retrieval and reflection; this is a qualitative comparison, not an accuracy benchmark.",
        }

    @app.post("/api/demo/seed", dependencies=[Depends(authorize), Depends(capacity)])
    def seed():
        if settings.memory_provider != "demo":
            raise HTTPException(
                409, "Synthetic seed is restricted to demo mode; use the explicit import script for Hindsight"
            )
        data = json.loads((ROOT / "datasets" / "historical_incidents.json").read_text(encoding="utf-8"))
        for item in data:
            try:
                store.get(item["id"])
            except KeyError:
                incident = store.create(item["incident"], item["id"])
                if item.get("feedback"):
                    store.feedback(item["id"], {**item["feedback"], "version": incident["version"]})
        sync_pending()
        return store.stats()

    frontend = ROOT / "frontend"
    app.mount("/assets", StaticFiles(directory=frontend), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(frontend / "index.html")

    return app


app = create_app()
