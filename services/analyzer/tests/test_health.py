from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_root_endpoint():
    """Test the root endpoint returns service metadata."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "service" in data
    assert data["docs"] == "/docs"
    assert data["health"] == "/api/v1/health"


def test_health_check_endpoint():
    """Test the /api/v1/health endpoint returns valid system status."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "analyzer"
    assert "version" in data
    assert data["environment"] in ["development", "testing", "production"]
    assert "checks" in data
    assert data["checks"]["ast_parser"] == "ready"
