import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import create_access_token
from app.db import Base
from app.main import app, get_db


@pytest.fixture
def review_client(tmp_path):
    database_path = (tmp_path / "review-workflow.db").as_posix()
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {create_access_token('reviewer@verity.demo')}"})
    try:
        yield client
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_review_corrections_audit_duplicate_warning_and_exported_checklist(review_client):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Passport\nName: Taylor Morgan\nPassport Number: AB1234567")
    content = pdf.tobytes()

    response = review_client.post(
        "/api/applications",
        data={"applicant_name": "Taylor Morgan", "email": ""},
        files=[
            ("files", ("passport.pdf", content, "application/pdf")),
            ("files", ("passport-copy.pdf", content, "application/pdf")),
        ],
    )
    assert response.status_code == 200
    application = response.json()
    application_id = application["id"]
    assert application["result"]["duplicate_documents"] == [
        {"filename": "passport-copy.pdf", "duplicate_of": "passport.pdf"}
    ]

    correction = review_client.put(
        f"/api/applications/{application_id}/corrections",
        json={"corrections": {"full_name": "Taylor M. Morgan"}, "note": "Compared with original passport"},
    )
    assert correction.status_code == 200
    assert correction.json()["result"]["extracted"]["full_name"]["value"] == "Taylor Morgan"
    assert correction.json()["result"]["reviewer_corrections"]["full_name"] == "Taylor M. Morgan"

    decision = review_client.post(
        f"/api/applications/{application_id}/review",
        json={"decision": "needs_information", "note": "Please provide a clearer copy"},
    )
    assert decision.status_code == 200
    audit = review_client.get(f"/api/applications/{application_id}/audit")
    assert audit.status_code == 200
    assert [event["action"] for event in audit.json()] == [
        "application_created",
        "fields_corrected",
        "decision_recorded",
    ]
    assert audit.json()[1]["details"]["reason"] == "Compared with original passport"
    assert audit.json()[1]["details"]["changes"][0]["original_value"] == "Taylor Morgan"

    report = review_client.get(f"/api/applications/{application_id}/report")
    assert report.status_code == 200
    assert report.content.startswith(b"%PDF")
    report_text = "\n".join(page.get_text() for page in pymupdf.open(stream=report.content, filetype="pdf"))
    assert "Reviewer checklist" in report_text
