from pathlib import Path

from fastapi.testclient import TestClient

from shuttle_scholar.main import create_app


def test_lists_explicit_sample_data_with_utc_times(tmp_path: Path) -> None:
    with TestClient(create_app(static_directory=tmp_path / "unbuilt")) as client:
        response = client.get("/api/v1/lessons")

    assert response.status_code == 200
    assert response.json() == {
        "data_mode": "sample",
        "business_timezone": "Asia/Singapore",
        "lessons": [
            {
                "id": "sample-lesson-001",
                "title": "Adult group",
                "starts_at": "2026-12-05T01:00:00Z",
                "ends_at": "2026-12-05T02:00:00Z",
                "venue_name": "Sample Sports Hall",
                "participant_count": 6,
            }
        ],
    }


def test_health_works_without_a_frontend_build(tmp_path: Path) -> None:
    with TestClient(create_app(static_directory=tmp_path / "unbuilt")) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
