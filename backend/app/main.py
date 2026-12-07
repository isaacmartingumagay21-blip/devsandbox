"""FastAPI entry point for DevSandbox (supports direct Run/Debug in IntelliJ IDEA / PyCharm)."""

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import init_db
from app.routers import auth, demo, enterprise, intern, learning


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if os.getenv('RETRIEVAL_WARMUP','0') == '1':
        from app.engine.hybrid_retrieval import _eligible, _index
        for role in ('intern','enterprise'):
            _index(_eligible(role,'active_norms'),True)
    yield


app = FastAPI(
    title="职境工坊 DevSandbox API",
    description="基于真实企业工单与多智能体协作的岗位实训和交付能力验证平台",
    version="3.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(enterprise.router)
app.include_router(intern.router)
app.include_router(demo.router)
app.include_router(learning.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "release": "groupbuy-v1-comparison-baseline-v6", "commit": os.getenv("RENDER_GIT_COMMIT", "local")}


FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"

if (FRONTEND_DIST / "index.html").is_file():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            dist_root = FRONTEND_DIST.resolve()
            candidate = (dist_root / full_path).resolve()
            if candidate.is_file() and dist_root in candidate.parents:
                return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")


if __name__ == "__main__":
    import uvicorn

    # Ensure child reloader processes resolve `app.*` regardless of IDE working directory
    os.chdir(BACKEND_DIR)
    os.environ["PYTHONPATH"] = str(BACKEND_DIR)

    # When debugger is attached (e.g. IDEA 🐞 Debug), run in-process so breakpoints hit reliably
    is_debugging = sys.gettrace() is not None or "pydevd" in sys.modules
    if is_debugging:
        uvicorn.run(app, host="127.0.0.1", port=8000)
    else:
        uvicorn.run(
            "app.main:app",
            host="127.0.0.1",
            port=8000,
            reload=True,
            reload_dirs=[str(BACKEND_DIR)],
        )


