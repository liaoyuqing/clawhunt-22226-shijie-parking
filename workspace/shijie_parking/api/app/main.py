from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .migrate import run_migrations
from .routers import audit, auth, ledger, lots, reconciliations, sync, webhooks


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_migrations()
    yield


app = FastAPI(title="Shijie Parking Settlement API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "shijie-parking", "version": "0.1.0"}


app.include_router(auth.router)
app.include_router(lots.router)
app.include_router(ledger.router)
app.include_router(sync.router)
app.include_router(reconciliations.router)
app.include_router(audit.router)
app.include_router(webhooks.router)

_dist = config.WEB_DIR / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="web")
else:

    @app.get("/")
    def web_not_built():
        return JSONResponse(
            {"message": "frontend build not found; run npm ci && npm run build inside web"}
        )
