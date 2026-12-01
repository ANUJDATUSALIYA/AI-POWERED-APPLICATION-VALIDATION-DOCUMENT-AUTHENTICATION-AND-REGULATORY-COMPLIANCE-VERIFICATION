import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import MAX_FILE_BYTES, SUPPORTED_DOCUMENT_TYPES, DocumentInput, run_pipeline
from app.auth import authenticate, create_access_token, require_reviewer
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.demo_data import (
    DEMO_ADDRESS,
    DEMO_APPLICANT_EMAIL,
    DEMO_APPLICANT_NAME,
    DEMO_APPLICATION_ID,
    DEMO_DATE_OF_BIRTH,
    DEMO_DOCUMENTS,
)
from app.models import Application, ReviewerAuditEvent, utc_now
from app.regulations import CHUNKS, SOURCE_TITLE, SOURCE_URL, retrieve, retrieval_mode, source_catalog
from app.schemas import CorrectionRequest, LoginRequest, ReviewRequest, TokenResponse


def _json(value: str, fallback):
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def _application_record(app: Application) -> dict:
    return {
        "id": app.id,
        "applicant_name": app.applicant_name,
        "email": app.email,
        "status": app.status,
        "risk_score": app.risk_score,
        "created_at": app.created_at.isoformat() if app.created_at else None,
        "updated_at": app.updated_at.isoformat() if app.updated_at else None,
        "documents": _json(app.documents_json, []),
        "result": _json(app.result_json, {}),
        "reviewer_note": app.reviewer_note,
    }


def _audit_record(event: ReviewerAuditEvent) -> dict:
    return {
        "id": event.id,
        "reviewer": event.reviewer,
        "action": event.action,
        "details": _json(event.details_json, {}),
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def _record_audit(
    db: Session,
    application_id: str,
    reviewer: str,
    action: str,
    details: dict,
) -> None:
    db.add(ReviewerAuditEvent(
        application_id=application_id,
        reviewer=reviewer,
        action=action,
        details_json=json.dumps(details),
    ))


def _seed_document_section_application(db: Session) -> None:
    if db.get(Application, DEMO_APPLICATION_ID) is not None:
        return

    sample_documents = []
    document_details = []
    for sample in DEMO_DOCUMENTS[:8]:
        filename = sample["filename"]
        sample_path = Path(__file__).resolve().parent.parent / "sample_documents" / filename
        size_bytes = sample_path.stat().st_size if sample_path.exists() else 2048

        def extracted_field(value: str, label: str) -> dict:
            return {
                "value": value,
                "confidence": 0.95,
                "evidence": [{"document": filename, "page": 1, "excerpt": f"{label}: {value}"}],
            }

        extracted = {
            "full_name": extracted_field(DEMO_APPLICANT_NAME, "Applicant Name"),
            "date_of_birth": extracted_field(DEMO_DATE_OF_BIRTH, "Date of Birth"),
            "address": extracted_field(DEMO_ADDRESS, "Address"),
            "email": extracted_field(DEMO_APPLICANT_EMAIL, "Email"),
        }
        if sample["type"] not in {"utility_bill", "bank_statement"}:
            extracted["id_number"] = extracted_field(sample["identifier"], sample["identifier_label"])

        warnings = ["Synthetic example only; this is not a valid identity document."]
        sample_documents.append({
            "filename": filename,
            "type": sample["type"],
            "content_type": "application/pdf",
            "size_bytes": size_bytes,
            "page_count": 1,
            "status": "checked",
            "warnings": warnings,
        })
        document_details.append({
            "filename": filename,
            "document_type": sample["type"],
            "content_type": "application/pdf",
            "size_bytes": size_bytes,
            "page_count": 1,
            "warnings": warnings,
            "extracted": extracted,
        })

    first_document = DEMO_DOCUMENTS[0]
    evidence_filename = first_document["filename"]
    def evidence_field(value: str, label: str) -> dict:
        return {
            "value": value,
            "confidence": 0.95,
            "evidence": [{"document": evidence_filename, "page": 1, "excerpt": f"{label}: {value}"}],
        }

    cross_document_checks = [
        {
            "field": field,
            "status": "match",
            "observations": [{"document": sample["filename"], "value": value} for sample in DEMO_DOCUMENTS[:8]],
        }
        for field, value in (("full_name", DEMO_APPLICANT_NAME), ("date_of_birth", DEMO_DATE_OF_BIRTH))
    ]
    result = {
        "extracted": {
            "full_name": evidence_field(DEMO_APPLICANT_NAME, "Applicant Name"),
            "date_of_birth": evidence_field(DEMO_DATE_OF_BIRTH, "Date of Birth"),
            "address": evidence_field(DEMO_ADDRESS, "Address"),
            "id_number": evidence_field(first_document["identifier"], first_document["identifier_label"]),
            "email": evidence_field(DEMO_APPLICANT_EMAIL, "Email"),
        },
        "documents": document_details,
        "validation": {
            "passed": True,
            "errors": [],
            "cross_document_checks": cross_document_checks,
            "document_checks": [
                {
                    "filename": sample["filename"],
                    "document_type": sample["type"],
                    "status": "checked",
                    "fields_detected": ["full_name", "date_of_birth", "address"],
                    "findings": [],
                }
                for sample in DEMO_DOCUMENTS[:8]
            ],
        },
        "authenticity": {
            "tamper_risk_score": 0,
            "indicators": [],
            "disclaimer": "Synthetic sample files do not establish identity or document authenticity.",
        },
        "compliance": {
            "status": "reference_match",
            "summary": "Synthetic example record for testing the document upload sections.",
            "citations": [],
        },
        "risk": {
            "score": 0,
            "tier": "low",
            "factors": ["Synthetic example created to demonstrate categorized uploads."],
        },
        "agents": [],
        "limitations": ["All names, addresses, dates, and identifiers are fictional placeholders."],
    }
    db.add(Application(
        id=DEMO_APPLICATION_ID,
        applicant_name=DEMO_APPLICANT_NAME,
        email=DEMO_APPLICANT_EMAIL,
        status="in_review",
        risk_score=0,
        created_at=utc_now() - timedelta(days=1),
        updated_at=utc_now() - timedelta(days=1),
        result_json=json.dumps(result),
        documents_json=json.dumps(sample_documents),
        reviewer_note="Synthetic sample only; identifiers are placeholders, not real identity information.",
    ))


def _seed(db: Session) -> None:
    if not db.scalar(select(Application.id).limit(1)):
        samples = [
            ("Aria Patel", "aria.patel@example.test", "in_review", 28, 1, "Complete fields; address needs a quick visual check.", "12/02/1994", "1111 2222 3333", "12 River Road, Demo City", []),
            ("Noah Williams", "noah.williams@example.test", "needs_information", 57, 2, "Name format differs between proof of identity and address.", "03/09/1988", "2222 3333 4444", "8 Lake Street, Demo City", [{"field": "full_name", "severity": "high", "message": "Name format differs between proof of identity and address; request clarification."}]),
            ("Maya Chen", "maya.chen@example.test", "approved", 12, 4, "Synthetic sample approved after manual document review.", "25/07/1993", "3333 4444 5555", "5 Garden Lane, Demo City", []),
            ("Ibrahim Hassan", "ibrahim.hassan@example.test", "in_review", 71, 5, "Unreadable ID number; request a clearer copy.", "06/11/1991", None, "20 Market Road, Demo City", [{"field": "id_number", "severity": "medium", "message": "Government ID was not extracted; check document readability."}]),
            ("Sofia Garcia", "sofia.garcia@example.test", "approved", 19, 7, "Synthetic sample; all required fields were reviewed.", "11/03/1996", "4444 5555 6666", "3 Hill View, Demo City", []),
        ]
        for name, email, status, score, days, note, dob, id_number, address, errors in samples:
            app_id = str(uuid.uuid4())
            created = utc_now() - timedelta(days=days)
            document_name = "identity-proof.pdf"

            def extracted_field(value: str | None, label: str) -> dict:
                return {
                    "value": value,
                    "confidence": 0.9 if value else 0,
                    "evidence": [{"document": document_name, "page": 1, "excerpt": f"{label}: {value}"}] if value else [],
                }

            result = {
                "extracted": {
                    "full_name": extracted_field(name, "Name"),
                    "date_of_birth": extracted_field(dob, "Date of birth"),
                    "address": extracted_field(address, "Address"),
                    "id_number": extracted_field(id_number, "Government ID"),
                    "email": extracted_field(None, "Email"),
                },
                "validation": {"passed": not errors, "errors": errors, "checked_fields": 5},
                "authenticity": {"tamper_risk_score": 0, "indicators": [], "disclaimer": "Synthetic seeded example."},
                "compliance": {"status": "reference_match", "summary": "Synthetic demonstration record.", "citations": []},
                "risk": {"score": score, "tier": "low" if score < 30 else "moderate" if score < 60 else "high", "factors": ["Synthetic dashboard example; not a real applicant."]},
                "agents": [],
                "limitations": ["Seeded data is synthetic and for demonstration only."],
            }
            db.add(Application(
                id=app_id, applicant_name=name, email=email, status=status, risk_score=score,
                created_at=created, updated_at=created, result_json=json.dumps(result),
                documents_json=json.dumps([{"filename": "identity-proof.pdf", "type": "PDF", "size_bytes": 258_000}]),
                reviewer_note=note,
            ))
    _seed_document_section_application(db)
    db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        _seed(db)
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.frontend_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/api/health")
def health():
    return {"status": "ok", "service": settings.app_name}


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest):
    if not authenticate(payload.username, payload.password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    return TokenResponse(access_token=create_access_token(payload.username), reviewer_name="Alex Morgan")


@app.get("/api/dashboard")
def dashboard(_: str = Depends(require_reviewer), db: Session = Depends(get_db)):
    applications = list(db.scalars(select(Application).order_by(Application.created_at.desc())).all())
    counts = {"total": len(applications), "in_review": 0, "needs_information": 0, "approved": 0, "high_risk": 0}
    for application in applications:
        if application.status in counts:
            counts[application.status] += 1
        if application.risk_score >= 60 and application.status not in {"approved", "rejected"}:
            counts["high_risk"] += 1
    weekly = []
    today = utc_now().date()
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        weekly.append({
            "label": day.strftime("%a"),
            "applications": sum(1 for item in applications if item.created_at and item.created_at.date() == day),
            "approved": sum(1 for item in applications if item.created_at and item.created_at.date() == day and item.status == "approved"),
        })
    return {
        "metrics": counts,
        "weekly": weekly,
        "recent": [_application_record(item) for item in applications[:6]],
        "agents": [
            {"name": name, "status": "operational"}
            for name in ("Intake", "Extraction", "Validation", "Authentication", "Compliance", "Risk scoring", "Review & reporting")
        ],
    }


@app.get("/api/applications")
def list_applications(
    status_filter: str | None = None,
    _: str = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    query = select(Application).order_by(Application.created_at.desc())
    if status_filter and status_filter != "all":
        query = query.where(Application.status == status_filter)
    return [_application_record(item) for item in db.scalars(query).all()]


@app.post("/api/applications")
async def create_application(
    applicant_name: str = Form(..., min_length=2, max_length=160),
    email: str = Form("", max_length=255),
    files: list[UploadFile] = File(...),
    document_types: list[str] | None = Form(None),
    reviewer: str = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    if not files or len(files) > 8:
        raise HTTPException(status_code=400, detail="Upload between 1 and 8 documents")
    if document_types is not None and len(document_types) != len(files):
        raise HTTPException(status_code=400, detail="Provide one document section for each uploaded file")
    if document_types is not None and any(item not in SUPPORTED_DOCUMENT_TYPES for item in document_types):
        raise HTTPException(status_code=400, detail="One or more selected document sections are not supported")
    documents: list[DocumentInput] = []
    for file in files:
        content = await file.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail=f"{file.filename} exceeds the 12 MB per-file limit")
        documents.append({
            "filename": (file.filename or "document").replace("\\", "/").rsplit("/", 1)[-1] or "document",
            "content_type": file.content_type or "application/octet-stream",
            "content": content,
        })
    try:
        result = run_pipeline(
            documents,
            applicant_name.strip(),
            email.strip(),
            document_types=document_types,
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    extracted_name = result["extracted"]["full_name"]["value"]
    name = extracted_name or applicant_name.strip()
    doc_summaries = [
        {
            "filename": item["filename"],
            "type": item["document_type"],
            "content_type": item["content_type"],
            "size_bytes": item["size_bytes"],
            "page_count": item["page_count"],
            "status": item["status"],
            "warnings": item["warnings"],
        }
        for item in result["documents"]
    ]
    application = Application(
        id=str(uuid.uuid4()), applicant_name=name, email=email.strip(), status="in_review",
        risk_score=result["risk"]["score"], result_json=json.dumps(result), documents_json=json.dumps(doc_summaries),
    )
    db.add(application)
    _record_audit(
        db,
        application.id,
        reviewer,
        "application_created",
        {"document_count": len(doc_summaries), "documents": [item["filename"] for item in doc_summaries]},
    )
    db.commit()
    db.refresh(application)
    return _application_record(application)


@app.get("/api/applications/{application_id}")
def get_application(application_id: str, _: str = Depends(require_reviewer), db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return _application_record(application)


@app.get("/api/applications/{application_id}/audit")
def get_application_audit(
    application_id: str,
    _: str = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    if db.get(Application, application_id) is None:
        raise HTTPException(status_code=404, detail="Application not found")
    events = db.scalars(
        select(ReviewerAuditEvent)
        .where(ReviewerAuditEvent.application_id == application_id)
        .order_by(ReviewerAuditEvent.created_at.asc(), ReviewerAuditEvent.id.asc())
    ).all()
    return [_audit_record(event) for event in events]


@app.put("/api/applications/{application_id}/corrections")
def correct_application_fields(
    application_id: str,
    payload: CorrectionRequest,
    reviewer: str = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")

    result = _json(application.result_json, {})
    overrides = result.setdefault("reviewer_corrections", {})
    extracted = result.get("extracted", {})
    changes = []
    for field, proposed_value in payload.corrections.items():
        original_value = (extracted.get(field) or {}).get("value")
        previous_value = overrides.get(field, original_value)
        corrected_value = proposed_value.strip() if proposed_value and proposed_value.strip() else None
        if corrected_value == previous_value:
            continue
        changes.append({
            "field": field,
            "original_value": original_value,
            "previous_value": previous_value,
            "corrected_value": corrected_value,
        })
        if corrected_value is None:
            overrides.pop(field, None)
        else:
            overrides[field] = corrected_value

    if changes:
        application.result_json = json.dumps(result)
        full_name_change = next((item for item in changes if item["field"] == "full_name"), None)
        if full_name_change:
            application.applicant_name = (
                full_name_change["corrected_value"]
                or full_name_change["original_value"]
                or application.applicant_name
            )
        application.updated_at = utc_now()
        _record_audit(
            db,
            application.id,
            reviewer,
            "fields_corrected",
            {"reason": payload.note.strip(), "changes": changes},
        )
        db.commit()
        db.refresh(application)
    return _application_record(application)


@app.post("/api/applications/{application_id}/review")
def review_application(
    application_id: str,
    payload: ReviewRequest,
    reviewer: str = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    previous_status = application.status
    application.status = payload.decision
    application.reviewer_note = f"{payload.note.strip()}\nReviewed by {reviewer}" if payload.note.strip() else f"Reviewed by {reviewer}"
    application.updated_at = utc_now()
    _record_audit(
        db,
        application.id,
        reviewer,
        "decision_recorded",
        {"previous_status": previous_status, "decision": payload.decision, "note": payload.note.strip()},
    )
    db.commit()
    db.refresh(application)
    return _application_record(application)


@app.get("/api/regulations")
def regulations(_: str = Depends(require_reviewer)):
    return {"sources": source_catalog(), "references": CHUNKS, "retrieval_mode": retrieval_mode()}


@app.get("/api/regulations/search")
def search_regulations(q: str, _: str = Depends(require_reviewer)):
    return {"query": q, "results": retrieve(q), "retrieval_mode": retrieval_mode(), "source": {"title": SOURCE_TITLE, "url": SOURCE_URL}}


@app.get("/api/applications/{application_id}/report")
def download_report(application_id: str, _: str = Depends(require_reviewer), db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        output = BytesIO()
        document = SimpleDocTemplate(output, pagesize=A4, title=f"Verity review - {application.applicant_name}")
        styles = getSampleStyleSheet()
        story = [
            Paragraph("Verity · KYC application review", styles["Title"]),
            Spacer(1, 10),
            Paragraph(f"<b>Applicant:</b> {escape(application.applicant_name)}", styles["BodyText"]),
            Paragraph(f"<b>Application ID:</b> {application.id}", styles["BodyText"]),
            Paragraph(f"<b>Review status:</b> {application.status.replace('_', ' ').title()}", styles["BodyText"]),
            Paragraph(f"<b>Indicative risk score:</b> {application.risk_score}/100", styles["BodyText"]),
            Spacer(1, 16),
        ]
        result = _json(application.result_json, {})
        for section_name, key in (("Validation", "validation"), ("Document indicators", "authenticity"), ("Regulatory references", "compliance"), ("Risk assessment", "risk")):
            section = result.get(key, {})
            story.append(Paragraph(section_name, styles["Heading2"]))
            if key == "validation":
                items = [item["message"] for item in section.get("errors", [])] or ["No validation items flagged by automated checks."]
            elif key == "authenticity":
                items = [item["detail"] for item in section.get("indicators", [])] or ["No image indicators were reported."]
            elif key == "compliance":
                items = [section.get("summary", "No summary available.")]
            else:
                items = section.get("factors", [])
            story.extend(Paragraph(f"• {escape(str(item))}", styles["BodyText"]) for item in items)
            story.append(Spacer(1, 8))
        story.append(Paragraph("Reviewer checklist", styles["Heading2"]))
        checklist = (
            "Compare each original document with its extracted fields.",
            "Confirm the same person's identity details across the submitted documents.",
            "Resolve mismatches, missing values, and duplicate-document warnings.",
            "Check document-specific requirements and expiry dates.",
            "Review authenticity indicators using approved manual procedures.",
            "Confirm applicable current regulatory requirements from official sources.",
            "Record the human decision and rationale.",
        )
        checklist_table = Table(
            [[Paragraph(f"[ ] {escape(item)}", styles["BodyText"])] for item in checklist],
            colWidths=[450],
        )
        checklist_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.append(checklist_table)
        story.append(Spacer(1, 8))
        corrections = result.get("reviewer_corrections", {})
        if corrections:
            story.append(Paragraph("Reviewer-corrected fields", styles["Heading2"]))
            for field, corrected_value in corrections.items():
                original_value = (result.get("extracted", {}).get(field) or {}).get("value") or "Not extracted"
                story.append(Paragraph(
                    f"• {escape(field.replace('_', ' ').title())}: {escape(str(original_value))} → {escape(str(corrected_value))}",
                    styles["BodyText"],
                ))
            story.append(Spacer(1, 8))
        audit_events = db.scalars(
            select(ReviewerAuditEvent)
            .where(ReviewerAuditEvent.application_id == application_id)
            .order_by(ReviewerAuditEvent.created_at.asc(), ReviewerAuditEvent.id.asc())
        ).all()
        if audit_events:
            story.append(Paragraph("Reviewer audit trail", styles["Heading2"]))
            for event in audit_events:
                details = _json(event.details_json, {})
                summary = f"{event.action.replace('_', ' ').title()} · {event.reviewer} · {event.created_at.isoformat()}"
                story.append(Paragraph(escape(summary), styles["BodyText"]))
                if event.action == "fields_corrected":
                    story.append(Paragraph(f"Reason: {escape(str(details.get('reason', '')))}", styles["BodyText"]))
                    for change in details.get("changes", []):
                        story.append(Paragraph(
                            f"• {escape(str(change.get('field', '')).replace('_', ' ').title())}: "
                            f"{escape(str(change.get('previous_value') or 'Not provided'))} → "
                            f"{escape(str(change.get('corrected_value') or 'Not provided'))}",
                            styles["BodyText"],
                        ))
                elif event.action == "decision_recorded" and details.get("note"):
                    story.append(Paragraph(f"Note: {escape(str(details['note']))}", styles["BodyText"]))
                story.append(Spacer(1, 5))
        story.append(Paragraph("Limitations and human review", styles["Heading2"]))
        for note in result.get("limitations", []):
            story.append(Paragraph(f"• {escape(note)}", styles["BodyText"]))
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"Reviewer note: {escape(application.reviewer_note or 'No reviewer note recorded.')}", styles["BodyText"]))
        story.append(Spacer(1, 12))
        story.append(Paragraph("This prototype report is not proof of authenticity, a legal compliance determination, or a substitute for human review.", styles["Italic"]))
        document.build(story)
        output.seek(0)
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="PDF report dependencies are unavailable") from exc
    filename = f"verity-review-{application.id[:8]}.pdf"
    return StreamingResponse(output, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
