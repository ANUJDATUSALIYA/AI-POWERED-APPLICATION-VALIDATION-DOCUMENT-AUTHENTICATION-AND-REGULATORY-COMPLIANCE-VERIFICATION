from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    reviewer_name: str


class Evidence(BaseModel):
    document: str
    page: int | None = None
    excerpt: str = ""


class ExtractedField(BaseModel):
    value: str | None = None
    confidence: float = Field(ge=0, le=1, default=0)
    evidence: list[Evidence] = Field(default_factory=list)


class ExtractedIdentity(BaseModel):
    full_name: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth: ExtractedField = Field(default_factory=ExtractedField)
    address: ExtractedField = Field(default_factory=ExtractedField)
    id_number: ExtractedField = Field(default_factory=ExtractedField)
    email: ExtractedField = Field(default_factory=ExtractedField)
    issue_date: ExtractedField = Field(default_factory=ExtractedField)
    expiry_date: ExtractedField = Field(default_factory=ExtractedField)


class ReviewRequest(BaseModel):
    decision: Literal["approved", "needs_information", "rejected"]
    note: str = Field(default="", max_length=2000)


class CorrectionRequest(BaseModel):
    corrections: dict[str, str | None]
    note: str = Field(min_length=3, max_length=500)

    @field_validator("note")
    @classmethod
    def validate_note(cls, note: str) -> str:
        if len(note.strip()) < 3:
            raise ValueError("Provide a correction reason")
        return note.strip()

    @field_validator("corrections")
    @classmethod
    def validate_corrections(cls, corrections: dict[str, str | None]) -> dict[str, str | None]:
        allowed_fields = {
            "full_name", "date_of_birth", "address", "id_number",
            "email", "issue_date", "expiry_date",
        }
        if not corrections:
            raise ValueError("Provide at least one field to review")
        if set(corrections) - allowed_fields:
            raise ValueError("One or more fields cannot be corrected")
        if any(value is not None and len(value) > 500 for value in corrections.values()):
            raise ValueError("Corrected field values must be 500 characters or fewer")
        return corrections


class ApplicationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    applicant_name: str
    email: str
    status: str
    risk_score: int
    created_at: datetime


class AnalysisResult(BaseModel):
    extracted: ExtractedIdentity
    validation: dict[str, Any]
    authenticity: dict[str, Any]
    compliance: dict[str, Any]
    risk: dict[str, Any]
    agents: list[dict[str, str]]
    limitations: list[str]
