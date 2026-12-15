import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.services.analytics_agent import get_overview, get_distributions, get_trends
client=TestClient(app)

pytestmark = pytest.mark.database

def test_overview_no_double_count():
    o=get_overview()
    assert o["combined_total"] >= o["historical_total"]

def test_distributions():
    d=get_distributions()
    assert isinstance(d["severity_counts"], dict)

def test_trends():
    t=get_trends()
    assert isinstance(t["monthly_counts"], dict)

def test_api_endpoints():
    assert client.get("/analytics/overview").status_code==200
    assert client.get("/analytics/distributions").status_code==200
    assert client.get("/analytics/trends").status_code==200

def test_filter():
    r=client.get("/analytics/distributions?component=Database")
    assert r.status_code==200

def test_empty_safe():
    assert get_trends(start_date="9999-01-01")["monthly_counts"]=={}