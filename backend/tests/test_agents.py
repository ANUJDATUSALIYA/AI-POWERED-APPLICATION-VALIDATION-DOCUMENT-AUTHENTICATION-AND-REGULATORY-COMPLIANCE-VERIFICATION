import pymupdf
import pytest

from app.agents import run_pipeline
from app.regulations import retrieve


def test_regulation_search_returns_source_relevant_to_kyc():
    results = retrieve("customer identity verification KYC")
    assert results
    assert results[0]["id"] == "rbi-kyc-cdd"
    assert "text" in results[0]


def test_unrelated_query_does_not_make_up_a_regulatory_match():
    assert retrieve("volcanic soil orbital mechanics") == []


def test_pipeline_extracts_synthetic_pdf_and_returns_source_citations():
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text(
        (72, 72),
        "Name: Taylor Morgan\nDate of Birth: 15/04/1998\nAadhaar Number: 1234 5678 9012",
    )
    result = run_pipeline(
        [
            {
                "filename": "synthetic-identity.pdf",
                "content_type": "application/pdf",
                "content": pdf.tobytes(),
            }
        ]
    )

    assert result["extracted"]["full_name"]["value"] == "Taylor Morgan"
    assert result["extracted"]["date_of_birth"]["value"] == "15/04/1998"
    assert result["compliance"]["citations"][0]["url"].startswith("https://www.rbi.org.in/")
    assert len(result["agents"]) == 7
    assert "not proof" in result["authenticity"]["disclaimer"].lower()


def test_pipeline_rejects_unsupported_document_types():
    with pytest.raises(ValueError, match="not a supported"):
        run_pipeline(
            [{"filename": "notes.txt", "content_type": "text/plain", "content": b"not a KYC document"}]
        )


def test_pipeline_classifies_documents_and_flags_expiry_and_form_mismatch():
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text(
        (72, 72),
        "PAN Card\nName: Taylor Morgan\nDate of Birth: 15/04/1998\nPAN: ABCDE1234F\nExpiry Date: 01/01/2020",
    )
    result = run_pipeline(
        [
            {
                "filename": "pan_card.pdf",
                "content_type": "application/pdf",
                "content": pdf.tobytes(),
            }
        ],
        applicant_name="Different Applicant",
    )

    assert result["documents"][0]["document_type"] == "pan_card"
    assert result["documents"][0]["extracted"]["id_number"]["value"] == "ABCDE1234F"
    assert any("expiry date" in item["message"].lower() for item in result["validation"]["document_checks"][0]["findings"])
    assert any("applicant name" in item["message"].lower() for item in result["validation"]["errors"])


def test_pipeline_flags_cross_document_name_mismatch():
    documents = []
    for filename, name in (("passport-a.pdf", "Taylor Morgan"), ("passport-b.pdf", "Tayler Morgan")):
        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text((72, 72), f"Passport\nName: {name}\nPassport Number: AB1234567\nDate of Birth: 15/04/1998")
        documents.append({"filename": filename, "content_type": "application/pdf", "content": pdf.tobytes()})
    result = run_pipeline(
        documents
    )

    assert any("differs across submitted documents" in item["message"] for item in result["validation"]["errors"])
    name_check = next(item for item in result["validation"]["cross_document_checks"] if item["field"] == "full_name")
    assert name_check["status"] == "mismatch"


def test_pipeline_matches_identity_fields_across_different_document_types():
    documents = []
    for filename, text in (
        ("aadhaar.pdf", "Aadhaar Card\nName: Taylor Morgan\nDate of Birth: 15/04/1998\nAadhaar Number: 1234 5678 9012"),
        ("pan.pdf", "PAN Card\nName: Taylor Morgan\nDate of Birth: 1998-04-15\nPAN Number: ABCDE1234F"),
        ("voter-id.pdf", "Voter Identity Card\nName: Taylor Morgan\nDate of Birth: 15/04/1998\nVoter ID: XYZ1234567"),
    ):
        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text((72, 72), text)
        documents.append({"filename": filename, "content_type": "application/pdf", "content": pdf.tobytes()})

    result = run_pipeline(documents)

    assert [item["document_type"] for item in result["documents"]] == ["aadhaar", "pan_card", "voter_id"]
    checks = {item["field"]: item for item in result["validation"]["cross_document_checks"]}
    assert checks["full_name"]["status"] == "match"
    assert checks["date_of_birth"]["status"] == "match"
    assert result["validation"]["passed"]


def test_pipeline_flags_byte_identical_documents_as_duplicates():
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Passport\nName: Taylor Morgan\nPassport Number: AB1234567")
    content = pdf.tobytes()
    result = run_pipeline([
        {"filename": "passport.pdf", "content_type": "application/pdf", "content": content},
        {"filename": "copy.pdf", "content_type": "application/pdf", "content": content},
    ])

    assert result["duplicate_documents"] == [{"filename": "copy.pdf", "duplicate_of": "passport.pdf"}]
    assert any(item["field"] == "duplicate_document" for item in result["validation"]["errors"])
    assert not result["validation"]["passed"]
