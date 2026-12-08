"""GET /usage: the spend report; a 404 unless the setting turns it on."""

from fastapi import APIRouter, Query, Request

from app.agent.runs import RUNS_DB
from app.api.errors import ApiError
from app.llm.usage import MAX_LATEST, UsageReport, usage_report

router = APIRouter()


@router.get("/usage", response_model=UsageReport)
def usage(request: Request, latest: int = Query(50, ge=0, le=MAX_LATEST)) -> UsageReport:
    settings = request.app.state.settings
    if settings.usage_dashboard != "on" or settings.demo == "on":
        raise ApiError(404, "not_found", "not found")  # as if the route did not exist
    return usage_report(settings.runs_dir / RUNS_DB, latest)
