"""
Health Plan Enrollment System
==============================
FastAPI application entrypoint. Wires together the members, plans, and
enrollments routers, initializes the database schema, and serves the
static dashboard frontend.
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.database import Base, engine
from app.routers import members, plans, enrollments

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Health Plan Enrollment System",
    description=(
        "Manages members, dependents, and a health plan catalog, and enforces "
        "enrollment eligibility rules (enrollment windows, dependent eligibility, "
        "coverage tier consistency) with transparent premium calculation."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(members.router)
app.include_router(plans.router)
app.include_router(enrollments.router)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_dashboard():
        return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/api/health", tags=["health"])
def health_check():
    return {"status": "ok"}
