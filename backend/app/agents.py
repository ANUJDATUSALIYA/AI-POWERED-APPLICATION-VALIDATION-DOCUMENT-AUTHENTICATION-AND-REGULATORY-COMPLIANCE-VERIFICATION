import io
import hashlib
import re
from datetime import date
from typing import Any, TypedDict

from PIL import Image
from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from app.config import settings
from app.regulations import SOURCE_TITLE, SOURCE_URL, retrieve
from app.schemas import Evidence, ExtractedField, ExtractedIdentity

MAX_FILE_BYTES = 12 * 1024 * 1024
ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png"}
DATE_PATTERN = re.compile(r"\b(?:\d{2}[/-]\d{2}[/-]\d{4}|\d{4}[/-]\d{2}[/-]\d{2})\b")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
ID_PATTERN = re.compile(r"\b(?:\d{4}\s?\d{4}\s?\d{4}|[A-Z]{5}\d{4}[A-Z])\b", re.I)
DOC_TYPES = (
    ("passport", re.compile(r"\bpassport\b", re.I)),
    ("pan_card", re.compile(r"\b(?:pan card|permanent account number|income tax department)\b", re.I)),
    ("aadhaar", re.compile(r"\b(?:aadhaar|aadhar|unique identification authority)\b", re.I)),
    ("driving_licence", re.compile(r"\b(?:driving licence|driving license|transport department)\b", re.I)),
    ("voter_id", re.compile(r"\b(?:voter.?s? identity|election commission|epic no)\b", re.I)),
    ("utility_bill", re.compile(r"\b(?:electricity bill|water bill|utility bill|gas bill)\b", re.I)),
    ("bank_statement", re.compile(r"\b(?:bank statement|account statement|statement of account)\b", re.I)),
    ("address_proof", re.compile(r"\b(?:proof of address|residential address|address proof)\b", re.I)),
)
SUPPORTED_DOCUMENT_TYPES = {kind for kind, _ in DOC_TYPES} | {"identity_document"}
DATE_VALUE = r"(\d{2}[/-]\d{2}[/-]\d{4}|\d{4}[/-]\d{2}[/-]\d{2})"
FIELD_PATTERNS = {
    "full_name": re.compile(r"(?im)^\s*(?:applicant\s+name|full\s+name|name\s+of\s+(?:the\s+)?(?:holder|applicant)|name)\s*[:\-]\s*([A-Za-z][A-Za-z .'-]{1,79})\s*$"),
    "date_of_birth": re.compile(rf"(?im)^\s*(?:date\s+of\s+birth|birth\s+date|dob)\s*[:\-]\s*{DATE_VALUE}"),
    "address": re.compile(r"(?im)^\s*(?:residential\s+)?address\s*[:\-]\s*(.{5,180})"),
    "issue_date": re.compile(rf"(?im)^\s*(?:date\s+of\s+issue|issue\s+date|issued\s+on)\s*[:\-]\s*{DATE_VALUE}"),
    "expiry_date": re.compile(rf"(?im)^\s*(?:date\s+of\s+expiry|expiry\s+date|valid\s+until|validity\s*[:\-]?\s*up\s+to)\s*[:\-]?\s*{DATE_VALUE}"),
}
LABELLED_ID = re.compile(r"(?im)^\s*(?:id\s*(?:number|no\.?)|document\s*(?:number|no\.?)|passport\s*(?:number|no\.?)|pan\s*(?:number|no\.?)|aadhaar\s*(?:number|no\.?)|aadhar\s*(?:number|no\.?)|voter\s*(?:id|number|no\.?)|licence\s*(?:number|no\.?)|license\s*(?:number|no\.?))\s*[:\-]\s*([A-Z0-9 -]{6,24})")


def _document_type(filename: str, text: str) -> str:
    searchable = re.sub(r"[_-]+", " ", f"{filename} {text}")
    for kind, pattern in DOC_TYPES:
        if pattern.search(searchable):
            return kind
    if re.search(r"\b(?:identity|id proof|photo id|government id)\b", searchable, re.I):
        return "identity_document"
    return "unknown"


def _parse_date(value: str) -> date | None:
    value = value.strip()
    try:
        if re.match(r"^\d{4}[-/]", value):
            year, month, day = map(int, re.split(r"[-/]", value))
        else:
            day, month, year = map(int, re.split(r"[-/]", value))
        return date(year, month, day)
    except (ValueError, TypeError):
        return None


class DocumentInput(TypedDict):
    filename: str
    content_type: str
    content: bytes


def _find_exact_duplicates(documents: list[DocumentInput]) -> list[dict[str, str]]:
    first_by_digest: dict[str, str] = {}
    duplicates = []
    for document in documents:
        digest = hashlib.sha256(document["content"]).hexdigest()
        first_filename = first_by_digest.get(digest)
        if first_filename is None:
            first_by_digest[digest] = document["filename"]
        else:
            duplicates.append({"filename": document["filename"], "duplicate_of": first_filename})
    return duplicates


class PipelineState(TypedDict, total=False):
    documents: list[DocumentInput]
    document_types: list[str]
    applicant_name: str
    applicant_email: str
    parsed: list[dict[str, Any]]
    extracted: dict[str, Any]
    validation: dict[str, Any]
    authenticity: dict[str, Any]
    compliance: dict[str, Any]
    risk: dict[str, Any]
    agents: list[dict[str, str]]


def _read_document(document: DocumentInput, declared_type: str | None = None) -> dict[str, Any]:
    name = document["filename"].replace("\\", "/").rsplit("/", 1)[-1] or "document"
    content = document["content"]
    if len(content) > MAX_FILE_BYTES:
        raise ValueError(f"{name} exceeds the 12 MB per-file limit")
    if document["content_type"] not in ALLOWED_TYPES:
        raise ValueError(f"{name} is not a supported PDF, JPEG, or PNG")
    if not content:
        raise ValueError(f"{name} is empty")

    text = ""
    pages = 1
    warnings: list[str] = []
    page_texts: list[dict[str, Any]] = []
    if document["content_type"] == "application/pdf":
        if not content.startswith(b"%PDF"):
            raise ValueError(f"{name} does not have a valid PDF signature")
        import pymupdf as fitz

        with fitz.open(stream=content, filetype="pdf") as pdf:
            pages = len(pdf)
            if not pages:
                raise ValueError(f"{name} contains no pages")
            if pages > 20:
                raise ValueError(f"{name} has {pages} pages; the limit is 20 pages per document")
            for page_number, page in enumerate(pdf, start=1):
                page_text = page.get_text()
                if not page_text.strip():
                    try:
                        import pytesseract

                        if settings.tesseract_cmd:
                            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
                        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                        image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
                        page_text = pytesseract.image_to_string(image)
                    except (ImportError, OSError, RuntimeError) as exc:
                        warnings.append(
                            f"Scanned-page OCR unavailable: {exc.__class__.__name__}. Install and configure Tesseract for scanned PDFs."
                        )
                page_texts.append({"page": page_number, "text": page_text})
            text = "\n".join(item["text"] for item in page_texts)
            if not text.strip():
                warnings.append("No readable text was extracted from this PDF.")
    else:
        image = Image.open(io.BytesIO(content))
        if image.format not in {"JPEG", "PNG"}:
            raise ValueError(f"{name} content does not match the supported JPEG/PNG image formats")
        if image.width * image.height > 25_000_000:
            raise ValueError(f"{name} exceeds the 25-megapixel image limit")
        image.verify()
        image = Image.open(io.BytesIO(content))
        try:
            import pytesseract

            if settings.tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
            text = pytesseract.image_to_string(image)
            if not text.strip():
                warnings.append("OCR returned no readable text.")
        except (ImportError, OSError, RuntimeError) as exc:
            warnings.append(f"OCR unavailable: {exc.__class__.__name__}. Install and configure Tesseract for image text extraction.")
        pages = 1
        page_texts = [{"page": 1, "text": text}]

    try:
        from PIL.ExifTags import TAGS

        image_for_metadata = Image.open(io.BytesIO(content)) if document["content_type"] != "application/pdf" else None
        exif = image_for_metadata.getexif() if image_for_metadata else {}
        metadata = {TAGS.get(key, str(key)): str(value)[:100] for key, value in exif.items()}
    except (OSError, ValueError):
        metadata = {}

    if declared_type is not None and declared_type not in SUPPORTED_DOCUMENT_TYPES:
        raise ValueError(f"{declared_type} is not a supported document section")
    detected_type = _document_type(name, text)
    document_type = detected_type
    if detected_type == "unknown" and declared_type:
        document_type = declared_type
        warnings.append("Document type was not detected; the selected upload section was used. Verify the original.")
    elif detected_type != "unknown" and declared_type and declared_type != detected_type:
        warnings.append("The selected upload section differs from the detected document type; verify the original.")
    if document_type == "unknown":
        warnings.append("Document type could not be identified from its filename or readable text.")
    if not text.strip():
        warnings.append("No readable text is available; manual document review is required.")

    return {
        "filename": name,
        "content_type": document["content_type"],
        "document_type": document_type,
        "size_bytes": len(content),
        "page_count": pages,
        "text": text[:100_000],
        "page_texts": page_texts,
        "metadata": metadata,
        "warnings": warnings,
        "content": content,
    }


def intake_agent(state: PipelineState) -> PipelineState:
    document_types = state.get("document_types", [])
    parsed = [
        _read_document(document, document_types[index] if index < len(document_types) else None)
        for index, document in enumerate(state["documents"])
    ]
    return {"parsed": parsed, "agents": [{"name": "Intake", "status": "complete", "detail": f"Read {len(parsed)} document(s); originals were not persisted."}]}


def _extract_document_fields(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    extracted: dict[str, dict[str, Any]] = {}
    pages = doc.get("page_texts") or [{"page": 1, "text": doc["text"]}]
    for field_name, pattern in FIELD_PATTERNS.items():
        for page in pages:
            match = pattern.search(page["text"])
            if match:
                extracted[field_name] = {
                    "value": match.group(1).strip(),
                    "confidence": 0.86,
                    "evidence": [
                        {
                            "document": doc["filename"],
                            "page": page["page"],
                            "excerpt": match.group(0).strip()[:240],
                        }
                    ],
                }
                break

    id_match = LABELLED_ID.search(doc["text"])
    if not id_match:
        id_match = ID_PATTERN.search(doc["text"])
    if id_match:
        id_value = id_match.group(1).strip() if id_match.re.groups else id_match.group(0).strip()
        line = next(
            (line.strip() for line in doc["text"].splitlines() if id_value.lower() in line.lower()),
            id_value,
        )
        extracted["id_number"] = {
            "value": id_value,
            "confidence": 0.9 if LABELLED_ID.search(doc["text"]) else 0.78,
            "evidence": [
                {
                    "document": doc["filename"],
                    "page": next(
                        (page["page"] for page in pages if id_value.lower() in page["text"].lower()),
                        1,
                    ),
                    "excerpt": line[:240],
                }
            ],
        }

    email_match = EMAIL_PATTERN.search(doc["text"])
    if email_match:
        extracted["email"] = {
            "value": email_match.group(0),
            "confidence": 0.9,
            "evidence": [{"document": doc["filename"], "page": 1, "excerpt": email_match.group(0)}],
        }
    return extracted


def extraction_agent(state: PipelineState) -> PipelineState:
    parsed_documents = state.get("parsed", [])
    per_document = []
    field_observations: dict[str, list[dict[str, Any]]] = {}
    for doc in parsed_documents:
        extracted_fields = _extract_document_fields(doc)
        for field_name, field in extracted_fields.items():
            field_observations.setdefault(field_name, []).append(field)
        per_document.append({
            "filename": doc["filename"],
            "document_type": doc["document_type"],
            "content_type": doc["content_type"],
            "page_count": doc["page_count"],
            "size_bytes": doc["size_bytes"],
            "warnings": doc["warnings"],
            "extracted": extracted_fields,
        })

    fields: dict[str, ExtractedField] = {}
    for field_name in ("full_name", "date_of_birth", "address", "id_number", "email", "issue_date", "expiry_date"):
        observations = field_observations.get(field_name, [])
        fields[field_name] = ExtractedField(
            value=observations[0]["value"] if observations else None,
            confidence=observations[0]["confidence"] if observations else 0,
            evidence=[evidence for item in observations for evidence in item["evidence"]],
        )
    try:
        validated = ExtractedIdentity(**fields)
    except ValidationError as exc:
        raise ValueError(f"Extracted fields failed schema validation: {exc}") from exc
    return {
        "extracted": validated.model_dump(),
        "documents": per_document,
        "agents": state.get("agents", []) + [{"name": "Extraction", "status": "complete", "detail": "Structured fields validated against the Pydantic identity schema."}],
    }


def validation_agent(state: PipelineState) -> PipelineState:
    extracted = state["extracted"]
    errors: list[dict[str, str]] = []
    for key, label in (("full_name", "Full name"), ("date_of_birth", "Date of birth"), ("id_number", "Government ID")):
        value = extracted[key]["value"]
        if not value:
            errors.append({"field": key, "severity": "medium", "message": f"{label} was not extracted; check document readability."})
    birth_date = extracted["date_of_birth"]["value"]
    if birth_date:
        parsed_birth_date = _parse_date(birth_date)
        if parsed_birth_date is None:
            errors.append({"field": "date_of_birth", "severity": "medium", "message": "Date of birth format could not be validated."})
        elif parsed_birth_date > date.today():
            errors.append({"field": "date_of_birth", "severity": "high", "message": "Date of birth appears to be in the future."})
    declared_name = state.get("applicant_name", "").strip()
    extracted_name = extracted["full_name"]["value"]
    if declared_name and extracted_name:
        normalize_name = lambda value: re.sub(r"[^a-z0-9]", "", value.casefold())
        if normalize_name(declared_name) != normalize_name(extracted_name):
            errors.append({
                "field": "full_name",
                "severity": "high",
                "message": "Applicant name entered on the application differs from the name extracted from the documents.",
            })
    declared_email = state.get("applicant_email", "").strip().casefold()
    extracted_email = extracted["email"]["value"]
    if declared_email and extracted_email and declared_email != extracted_email.casefold():
        errors.append({
            "field": "email",
            "severity": "high",
            "message": "Email entered on the application differs from the email extracted from the documents.",
        })

    documents = state.get("documents", [])
    document_checks = []
    for doc in documents:
        doc_findings: list[dict[str, str]] = []
        fields = doc.get("extracted", {})
        required_fields = {
            "passport": ("full_name", "id_number"),
            "pan_card": ("full_name", "id_number"),
            "aadhaar": ("full_name", "id_number"),
            "driving_licence": ("full_name", "id_number"),
            "voter_id": ("full_name", "id_number"),
            "identity_document": ("full_name", "id_number"),
            "utility_bill": ("address",),
            "bank_statement": ("full_name",),
            "address_proof": ("address",),
        }.get(doc["document_type"], ())
        for field_name in required_fields:
            if field_name not in fields:
                doc_findings.append({
                    "field": field_name,
                    "severity": "medium",
                    "message": f"{field_name.replace('_', ' ').title()} was not found in this document.",
                })
        if doc["document_type"] == "unknown":
            doc_findings.append({"field": "document_type", "severity": "medium", "message": "Document type could not be classified; verify the original manually."})
        for warning in doc["warnings"]:
            doc_findings.append({"field": "readability", "severity": "medium", "message": warning})

        doc_id = fields.get("id_number", {}).get("value", "")
        if doc_id and doc["document_type"] == "pan_card":
            if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", re.sub(r"\s+", "", doc_id), re.I):
                doc_findings.append({"field": "id_number", "severity": "high", "message": "PAN number does not match the expected 10-character format."})
        if doc_id and doc["document_type"] == "aadhaar":
            if not re.fullmatch(r"\d{4}\s?\d{4}\s?\d{4}", doc_id):
                doc_findings.append({"field": "id_number", "severity": "high", "message": "Aadhaar number does not match the expected 12-digit display format."})

        expiry_value = fields.get("expiry_date", {}).get("value")
        if expiry_value:
            expiry = _parse_date(expiry_value)
            if expiry is None:
                doc_findings.append({"field": "expiry_date", "severity": "medium", "message": "Expiry date could not be parsed."})
            elif expiry < date.today():
                doc_findings.append({"field": "expiry_date", "severity": "high", "message": f"Document expiry date {expiry_value} has passed."})
        doc["status"] = "attention" if doc_findings else "checked"
        doc["findings"] = doc_findings
        document_checks.append({
            "filename": doc["filename"],
            "document_type": doc["document_type"],
            "status": doc["status"],
            "fields_detected": sorted(fields.keys()),
            "findings": doc_findings,
        })

    cross_document_checks = []
    for field_key in ("full_name", "date_of_birth"):
        observations = [
            {
                "document": item["filename"],
                "value": item.get("extracted", {}).get(field_key, {}).get("value"),
            }
            for item in documents
        ]
        observed_values = [item["value"] for item in observations if item["value"]]
        if field_key == "date_of_birth":
            normalized_values = {
                (_parse_date(value).isoformat() if _parse_date(value) else re.sub(r"\W", "", value).casefold())
                for value in observed_values
            }
        else:
            normalized_values = {
                "".join(character for character in value.casefold() if character.isalnum())
                for value in observed_values
            }
        status = (
            "insufficient_data" if len(observed_values) < 2 else
            "mismatch" if len(normalized_values) > 1 else
            "partial" if len(observed_values) < len(documents) else
            "match"
        )
        cross_document_checks.append({
            "field": field_key,
            "status": status,
            "observations": observations,
        })
        if status == "mismatch":
            errors.append({
                "field": field_key,
                "severity": "high",
                "message": f"{field_key.replace('_', ' ').title()} differs across submitted documents; compare the source evidence.",
            })
    return {
        "validation": {
            "passed": not errors and all(check["status"] == "checked" for check in document_checks),
            "errors": errors,
            "checked_fields": len(extracted),
            "document_checks": document_checks,
            "cross_document_checks": cross_document_checks,
        },
        "documents": documents,
        "agents": state.get("agents", []) + [{"name": "Validation", "status": "complete", "detail": f"Checked {len(document_checks)} document(s); {len(errors) + sum(len(check['findings']) for check in document_checks)} item(s) require attention."}],
    }


def authentication_agent(state: PipelineState) -> PipelineState:
    findings = []
    for doc in state.get("parsed", []):
        metadata = doc.get("metadata", {})
        if metadata:
            findings.append({"document": doc["filename"], "indicator": "Image metadata present", "detail": "Image metadata is recorded as context only; it does not establish authenticity.", "severity": "info"})
        if doc["content_type"].startswith("image/"):
            try:
                import cv2
                import numpy as np

                image = cv2.imdecode(np.frombuffer(doc["content"], dtype=np.uint8), cv2.IMREAD_COLOR)
                if image is not None and doc["content_type"] == "image/jpeg":
                    encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1]
                    original = cv2.imdecode(np.frombuffer(doc["content"], dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
                    recompressed = cv2.imdecode(encoded, cv2.IMREAD_GRAYSCALE)
                    difference = cv2.absdiff(original, recompressed)
                    mean_difference = float(np.mean(difference))
                    if mean_difference > 18:
                        findings.append({"document": doc["filename"], "indicator": "Elevated recompression difference", "detail": f"ELA-style mean difference {mean_difference:.1f}; compression, format, and image content affect this measure.", "severity": "review"})
            except ImportError:
                findings.append({"document": doc["filename"], "indicator": "ELA unavailable", "detail": "OpenCV is not installed; no image recompression analysis was run.", "severity": "info"})
    suspicious = sum(item["severity"] == "review" for item in findings)
    return {
        "authenticity": {
            "tamper_risk_score": min(70, suspicious * 25),
            "indicators": findings,
            "disclaimer": "Metadata and ELA-style results are limited indicators, not proof of alteration or forgery. Human verification is required.",
        },
        "agents": state.get("agents", []) + [{"name": "Authentication", "status": "complete", "detail": f"Reviewed metadata and available image indicators; {suspicious} elevated indicator(s)."}],
    }


def compliance_agent(state: PipelineState) -> PipelineState:
    errors = state.get("validation", {}).get("errors", [])
    findings = retrieve("KYC customer identity document verification and ongoing due diligence")
    commentary = {
        "status": "disabled",
        "text": "Optional source-grounded LLM commentary is disabled. Configure OPENAI_API_KEY to enable it; no applicant data is sent.",
    }
    if settings.openai_api_key or settings.openai_base_url:
        context = "\n\n".join(f"{item['reference']}: {item['text']}" for item in findings)
        try:
            client = OpenAI(
                api_key=settings.openai_api_key or "local-ollama",
                base_url=settings.openai_base_url or None,
            )
            response = client.chat.completions.create(
                model=settings.openai_model,
                temperature=0,
                max_tokens=120,
                messages=[
                    {
                        "role": "system",
                        "content": "Summarize only the supplied regulatory excerpts in two short sentences. Do not infer legal compliance, invent requirements, or discuss any applicant. State that the source must be checked for current amendments.",
                    },
                    {
                        "role": "user",
                        "content": f"Reference source: {SOURCE_TITLE}\n\nExcerpts:\n{context}",
                    },
                ],
            )
            text = response.choices[0].message.content
            commentary = {
                "status": "available",
                "text": text.strip() if text else "The language model returned no commentary.",
            }
        except OpenAIError as exc:
            commentary = {
                "status": "unavailable",
                "text": f"Optional LLM commentary unavailable ({exc.__class__.__name__}); deterministic checks and citations are still available.",
            }
    return {
        "compliance": {
            "status": "review_required" if errors else "reference_match",
            "summary": "Retrieved RBI KYC reference material relevant to identity checks. This demo does not determine legal compliance.",
            "commentary": commentary,
            "citations": [
                {
                    "title": item["title"],
                    "reference": item["reference"],
                    "excerpt": item["text"],
                    "score": item["score"],
                    "source": SOURCE_TITLE,
                    "url": SOURCE_URL,
                }
                for item in findings
            ],
        },
        "agents": state.get("agents", []) + [{"name": "Compliance", "status": "complete", "detail": f"Retrieved {len(findings)} source-linked RBI reference(s); no legal determination made."}],
    }


def risk_agent(state: PipelineState) -> PipelineState:
    validation_errors = state.get("validation", {}).get("errors", [])
    document_findings = [
        finding
        for document in state.get("documents", [])
        for finding in document.get("findings", [])
    ]
    auth_score = int(state.get("authenticity", {}).get("tamper_risk_score", 0))
    missing = sum(error["severity"] == "medium" for error in validation_errors)
    mismatches = sum(error["severity"] == "high" for error in validation_errors)
    document_high = sum(item["severity"] == "high" for item in document_findings)
    document_medium = sum(item["severity"] == "medium" for item in document_findings)
    score = min(100, 12 + missing * 12 + mismatches * 20 + document_high * 12 + document_medium * 4 + auth_score)
    tier = "low" if score < 30 else "moderate" if score < 60 else "high"
    factors = [error["message"] for error in validation_errors]
    factors.extend(
        f"{document['filename']}: {finding['message']}"
        for document in state.get("documents", [])
        for finding in document.get("findings", [])
        if finding["severity"] in {"high", "medium"}
    )
    if auth_score:
        factors.append("An image indicator warrants manual inspection; it is not proof of tampering.")
    if not factors:
        factors.append("No high-severity validation indicators were detected by this prototype.")
    return {
        "risk": {"score": score, "tier": tier, "factors": factors},
        "agents": state.get("agents", []) + [{"name": "Risk scoring", "status": "complete", "detail": f"Calculated an indicative {tier} risk score from deterministic checks."}],
    }


def run_pipeline(
    documents: list[DocumentInput],
    applicant_name: str = "",
    applicant_email: str = "",
    document_types: list[str] | None = None,
) -> dict[str, Any]:
    state: PipelineState = {
        "documents": documents,
        "document_types": document_types or [],
        "applicant_name": applicant_name,
        "applicant_email": applicant_email,
        "agents": [],
    }
    try:
        from langgraph.graph import END, START, StateGraph

        graph = StateGraph(PipelineState)
        graph.add_node("intake", intake_agent)
        graph.add_node("extraction", extraction_agent)
        graph.add_node("validation", validation_agent)
        graph.add_node("authentication", authentication_agent)
        graph.add_node("compliance", compliance_agent)
        graph.add_node("risk", risk_agent)
        graph.add_edge(START, "intake")
        graph.add_edge("intake", "extraction")
        graph.add_edge("extraction", "validation")
        graph.add_edge("validation", "authentication")
        graph.add_edge("authentication", "compliance")
        graph.add_edge("compliance", "risk")
        graph.add_edge("risk", END)
        result = graph.compile().invoke(state)
    except ImportError:
        result = state
        for agent in (intake_agent, extraction_agent, validation_agent, authentication_agent, compliance_agent, risk_agent):
            result.update(agent(result))

    limitations = [
        "Automated extraction can be incomplete or incorrect; compare values with the original documents.",
        "Metadata and ELA-style image checks are indicative only and cannot prove authenticity or forgery.",
        "Regulatory references are a limited retrieval demo; verify current RBI requirements from the cited official source.",
        "Risk scores support triage only and must not be used as the sole basis for an adverse decision.",
    ]
    output = {
        "extracted": result["extracted"],
        "validation": result["validation"],
        "authenticity": result["authenticity"],
        "compliance": result["compliance"],
        "risk": result["risk"],
        "documents": result.get("documents", []),
        "agents": result["agents"] + [{"name": "Review & reporting", "status": "ready", "detail": "Findings are available for a human reviewer; no automated decision was made."}],
        "limitations": limitations,
    }
    duplicates = _find_exact_duplicates(documents)
    output["duplicate_documents"] = duplicates
    for duplicate in duplicates:
        output["validation"]["errors"].append({
            "field": "duplicate_document",
            "severity": "medium",
            "message": f"{duplicate['filename']} is an exact copy of {duplicate['duplicate_of']}. Review the submitted set.",
        })
    if duplicates:
        output["validation"]["passed"] = False
    return output
