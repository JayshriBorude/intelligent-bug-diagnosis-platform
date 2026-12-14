from fastapi import APIRouter, Query
from typing import Optional

from backend.services.analytics_agent import get_overview, get_distributions, get_trends, get_exception_counts

router = APIRouter(prefix="/analytics", tags=["analytics"])

@router.get("/overview")
def overview():
    return get_overview()

@router.get("/distributions")
def distributions(component: Optional[str] = Query(None), severity: Optional[str] = Query(None), priority: Optional[str] = Query(None)):
    data = get_distributions(component=component, severity=severity, priority=priority)
    data["exception_counts"] = get_exception_counts()
    return data

@router.get("/trends")
def trends(start_date: Optional[str] = Query(None), end_date: Optional[str] = Query(None)):
    return get_trends(start_date=start_date, end_date=end_date)