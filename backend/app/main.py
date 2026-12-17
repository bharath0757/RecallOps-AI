"""RecallOps HTTP boundary. Run: python -m uvicorn backend.app.main:app."""

import hmac
import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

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
LOG = logging.getLogger("recallops.requests")
if not LOG.handlers:
    LOG.addHandler(logging.StreamHandler())
LOG.setLevel(logging.INFO)
LOG.propagate = False
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


class RequestBoundary:
    """ASGI receive/send middleware, with a bounded replay of the request body."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex
        started = time.monotonic()
        status = 500

        async def send_response(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = list(message.get("headers", [])) + [
                    (k.lower().encode(), v.encode()) for k, v in {**HEADERS, "X-Request-ID": request_id}.items()
                ]
            await send(message)

        try:
            headers = dict(scope["headers"])
            length = headers.get(b"content-length", b"0")
            if not length.isdigit() or int(length) > 65536:
                await JSONResponse({"detail": "Request too large"}, status_code=413)(scope, receive, send_response)
                return
            if scope["method"] in {"POST", "PUT", "PATCH"}:
                body = bytearray()
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    body.extend(message.get("body", b""))
                    if len(body) > 65536:
                        await JSONResponse({"detail": "Request too large"}, status_code=413)(
                            scope, receive, send_response
                        )
                        return
                    if not message.get("more_body"):
                        break
                delivered = False

                async def replay():
                    nonlocal delivered
                    if delivered:
                        return await receive()
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}

                await self.app(scope, replay, send_response)
            else:
                await self.app(scope, receive, send_response)
        finally:
            LOG.info(
                json.dumps(
                    {
                        "request_id": request_id,
                        "method": scope["method"],
                        "status": status,
                        "elapsed_ms": round((time.monotonic() - started) * 1000),
                    }
                )
            )


def create_app(settings=None, schema=None):
    settings = settings or Settings.from_env()
    settings.validate()

    def workspace(demo=False):
        scoped = replace(settings, bank=settings.demo_bank) if demo else settings
        scoped_schema = (schema + "_demo" if demo else schema) if schema else None
        store = Store(settings.database, settings.database_url, demo=demo, schema=scoped_schema)
        memory = HindsightMemory(scoped) if settings.memory_provider == "hindsight" else DemoMemory(store)
        return SimpleNamespace(
            store=store, memory=memory, agent=Agent(scoped, memory), bank=scoped.bank, lock=threading.Lock(), demo=demo
        )

    primary = workspace()
    # Offline local mode retains the original seed workflow. Live and judge data use a separate workspace.
    demo = workspace(True) if settings.memory_provider == "hindsight" or settings.judge_key else primary
    app = FastAPI(
        title="RecallOps AI",
        version="2.0.0",
        docs_url=None if settings.production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.production else "/openapi.json",
    )
    app.state.store, app.state.agent, app.state.memory = primary.store, primary.agent, primary.memory
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key", "X-Workspace"],
    )
    app.add_middleware(RequestBoundary)
    calls = defaultdict(deque)
    rate_lock = threading.Lock()
    expensive = threading.BoundedSemaphore(4)

    def authorize(request: Request):
        key = request.headers.get("x-api-key", "").encode()
        admin = not settings.api_key or hmac.compare_digest(key, settings.api_key.encode())
        judge = bool(settings.judge_key) and hmac.compare_digest(key, settings.judge_key.encode())
        if not admin and not judge:
            raise HTTPException(401, "Valid application API key required")
        request.state.role = "admin" if admin else "judge"
        request.state.ctx = demo if judge or request.headers.get("x-workspace") == "demo" else primary
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin not in settings.origins:
                raise HTTPException(403, "Origin not allowed")
            host = request.client.host if request.client else "unknown"
            if settings.trust_proxy:
                host = request.headers.get("x-forwarded-for", host).split(",")[0].strip()[:128] or host
            with rate_lock:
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
        return {"status": "ok", "version": "2.0.0"}

    @app.get("/api/auth")
    def auth_info():
        return {"auth_required": bool(settings.api_key)}

    @app.get("/api/datasets/status")
    def public_dataset_status():
        # Intentionally public: only counts of the approved public datasets and
        # aggregate offline import evidence. All record APIs remain authenticated.
        counts = primary.store.public_dataset_counts()
        report = ROOT / "results" / "dataset-import-summary.json"
        offline = json.loads(report.read_text(encoding="utf-8"))["rcaeval"] if report.is_file() else {}
        counts["rcaeval"] = {
            "offline_cases_imported": offline.get("offline_cases_imported"),
            "duplicate_cases_on_rerun": offline.get("duplicate_cases_on_rerun"),
            "model_accuracy_measured": False,
        }
        return counts

    @app.get("/api/settings", dependencies=[Depends(authorize)])
    def configuration(request: Request):
        ctx = request.state.ctx
        return {
            "memory_provider": settings.memory_provider,
            "memory_label": ctx.memory.label,
            "llm_provider": settings.llm_provider,
            "model": settings.llm_model if settings.llm_provider != "none" else "deterministic-demo",
            "fallback_model": (
                settings.fallback_model
                if settings.llm_provider == "groq"
                or (settings.llm_provider == "gemini" and settings.fallback_model.startswith("gemini-"))
                else None
            ),
            "bank": ctx.bank,
            "workspace": "demo" if ctx is demo else "live",
            "role": request.state.role,
            "auth_required": bool(settings.api_key),
        }

    @app.get("/api/readiness", dependencies=[Depends(authorize), Depends(capacity)])
    def readiness(request: Request):
        try:
            return request.state.ctx.memory.health()
        except ProviderUnavailable as exc:
            return JSONResponse(
                {"available": False, "mode": settings.memory_provider, "detail": str(exc)}, status_code=503
            )

    @app.get("/api/stats", dependencies=[Depends(authorize)])
    def stats(request: Request):
        return request.state.ctx.store.stats()

    @app.get("/api/incidents", dependencies=[Depends(authorize)])
    def incidents(request: Request, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
        return request.state.ctx.store.list_incidents(limit, offset)

    @app.post("/api/incidents", status_code=201, dependencies=[Depends(authorize)])
    def create(request: Request, body: IncidentInput):
        return request.state.ctx.store.create({k: redact(v) for k, v in body.model_dump().items()})

    @app.get("/api/incidents/{identifier}", dependencies=[Depends(authorize)])
    def incident(request: Request, identifier: str):
        return request.state.ctx.store.get(identifier)

    @app.get("/api/incidents/{identifier}/history", dependencies=[Depends(authorize)])
    def history(request: Request, identifier: str, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
        return request.state.ctx.store.history(identifier, limit, offset)

    @app.post("/api/incidents/{identifier}/investigate", dependencies=[Depends(authorize), Depends(capacity)])
    def investigate(request: Request, identifier: str):
        ctx = request.state.ctx
        incident = ctx.store.get(identifier)
        if incident["status"] == "resolved":
            raise Conflict("Resolved incident cannot be reinvestigated")
        result = ctx.agent.investigate(incident)
        ctx.store.analysis(identifier, result, incident["version"])
        return ctx.store.get(identifier)

    def sync_pending(ctx, specific=None):
        if not ctx.lock.acquire(blocking=False):
            raise Conflict("Memory sync already running")
        try:
            expected = "synced" if settings.memory_provider == "hindsight" else "local"
            items = [ctx.store.memory(specific)] if specific else ctx.store.memories(limit=5, pending_for=expected)
            for item in items:
                if item["sync_state"] == expected:
                    continue
                try:
                    state = ctx.memory.retain(item)
                    ctx.store.sync_result(item["id"], state, content=item["content"])
                except ProviderUnavailable:
                    ctx.store.sync_result(
                        item["id"], "failed", "Hindsight retention failed; retry sync", item["content"]
                    )
                    break
        finally:
            ctx.lock.release()
        counts = ctx.store.stats()
        return {"synced": counts["synced"], "pending": counts["pending"]}

    @app.post("/api/incidents/{identifier}/feedback", dependencies=[Depends(authorize), Depends(capacity)])
    def feedback(request: Request, identifier: str, body: FeedbackInput):
        ctx = request.state.ctx
        payload = {k: redact(v) if isinstance(v, str) else v for k, v in body.model_dump().items()}
        memory_id = ctx.store.feedback(identifier, payload)
        try:
            sync_pending(ctx, memory_id)
        except Conflict:
            pass
        return {"incident": ctx.store.get(identifier), "sync": ctx.store.memory(memory_id)["sync_state"]}

    @app.get("/api/memories", dependencies=[Depends(authorize)])
    def memories(
        request: Request,
        q: str = Query("", max_length=500),
        limit: int = Query(100, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ):
        return request.state.ctx.store.memories(limit, offset, q)

    @app.post("/api/memories/sync", dependencies=[Depends(authorize), Depends(capacity)])
    def sync(request: Request):
        return sync_pending(request.state.ctx)

    @app.post("/api/compare", dependencies=[Depends(authorize), Depends(capacity)])
    def compare(request: Request, body: CompareInput):
        ctx = request.state.ctx
        incident = ctx.store.get(body.incident_id)
        baseline = ctx.agent.investigate(incident, use_memory=False)
        enhanced = ctx.agent.investigate(incident, use_memory=True)
        return {
            "baseline": baseline,
            "enhanced": enhanced,
            "qualification": "Same incident and configured planner; check actual model labels if fallback occurred. Qualitative comparison, not an accuracy benchmark.",
        }

    @app.post("/api/demo/seed", dependencies=[Depends(authorize), Depends(capacity)])
    def seed():
        ctx = demo
        data = json.loads((ROOT / "datasets" / "historical_incidents.json").read_text(encoding="utf-8"))
        for item in data:
            incident = ctx.store.create(item["incident"], item["id"])
            if item.get("feedback") and not incident["feedback"]:
                try:
                    ctx.store.feedback(item["id"], {**item["feedback"], "version": incident["version"]})
                except Conflict:
                    pass
        sync_pending(ctx)
        return ctx.store.stats()

    @app.post("/api/demo/reset", dependencies=[Depends(authorize), Depends(capacity)])
    def reset(request: Request):
        if request.state.role != "admin":
            raise HTTPException(403, "Only administrators can reset the demo")
        if not demo.lock.acquire(blocking=False):
            raise Conflict("Memory sync already running")
        try:
            demo.memory.reset()
            demo.store.reset()
        finally:
            demo.lock.release()
        return {"reset": True}

    @app.get("/api/evaluation", dependencies=[Depends(authorize)])
    def evaluation():
        paths = sorted((ROOT / "results").glob("eval-*.json"), reverse=True)
        if not paths:
            return {"available": False}
        return {"available": True, "result": json.loads(paths[0].read_text(encoding="utf-8"))}

    frontend = ROOT / "public"
    if frontend.is_dir() and os.getenv("VERCEL") != "1":
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(frontend / "index.html")

    return app


app = create_app()
