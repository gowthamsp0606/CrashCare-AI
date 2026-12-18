"""API router aggregation for CrashCare AI."""

from fastapi import APIRouter

from backend.app.routes import (
    ambulances,
    analytics,
    cctv,
    data_sources,
    dispatch,
    events,
    external_data,
    hospital_matching,
    hospitals,
    incidents,
    ingest,
    intelligence,
    simulation,
)

api_router = APIRouter()
api_router.include_router(incidents.router)
api_router.include_router(events.router)
api_router.include_router(ambulances.router)
api_router.include_router(dispatch.router)
api_router.include_router(hospitals.router)
api_router.include_router(hospital_matching.router)
api_router.include_router(external_data.router)
api_router.include_router(data_sources.v1_router)
api_router.include_router(analytics.router)
api_router.include_router(cctv.router)
api_router.include_router(intelligence.router)
api_router.include_router(ingest.router)
api_router.include_router(simulation.router)

__all__ = ["api_router"]
