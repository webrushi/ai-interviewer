from fastapi.testclient import TestClient

from app.database import Base, engine, SessionLocal
from app.main import app
from app.services import calculate_overall_score
from app.avatar import get_avatar_availability


client = TestClient(app)


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def teardown_module():
    Base.metadata.drop_all(bind=engine)


def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_interview_validates_required_fields():
    response = client.post("/api/v1/interviews", json={"candidate_name": " ", "target_role": ""})
    assert response.status_code == 422


def test_create_and_profile_flow():
    created = client.post(
        "/api/v1/interviews",
        json={"candidate_name": "Aarav", "target_role": "Python Developer"},
    )
    assert created.status_code == 201
    interview_id = created.json()["id"]

    confirmed = client.patch(
        f"/api/v1/interviews/{interview_id}/profile",
        json={"confirmed_by_candidate": True},
    )
    assert confirmed.status_code == 404


def test_video_mode_requires_provider():
    created = client.post(
        "/api/v1/interviews",
        json={"candidate_name": "Isha", "target_role": "Backend Engineer"},
    )
    interview_id = created.json()["id"]
    response = client.post(
        f"/api/v1/interviews/{interview_id}/mode",
        json={"mode": "video"},
    )
    assert response.status_code == 409
    assert "text mode" in response.json()["detail"].lower()


def test_avatar_adapter_reports_unavailable_by_default():
    availability = get_avatar_availability()
    assert availability.available is False


def test_weighted_score():
    score = calculate_overall_score({
        "relevance": 4,
        "technical_knowledge": 3,
        "clarity": 4,
        "depth": 3,
        "problem_solving": 4,
    })
    assert score == 71


def test_invalid_weighted_score():
    try:
        calculate_overall_score({
            "relevance": 9,
            "technical_knowledge": 3,
            "clarity": 4,
            "depth": 3,
            "problem_solving": 4,
        })
    except ValueError:
        assert True
    else:
        assert False
