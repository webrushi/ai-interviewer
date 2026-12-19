from pydantic import BaseModel, Field, field_validator
from typing import Optional


class CreateInterviewRequest(BaseModel):
    candidate_name: str = Field(min_length=1, max_length=120)
    target_role: str = Field(min_length=1, max_length=160)

    @field_validator("candidate_name", "target_role")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field is required")
        return value


class CandidateProfileResponse(BaseModel):
    skills: list[str] = []
    projects: list[str] = []
    education: list[str] = []
    experience: list[str] = []
    certifications: list[str] = []
    tools: list[str] = []
    discussion_topics: list[str] = []
    uncertainties: list[str] = []
    confirmed_by_candidate: bool = False


class CandidateProfileUpdate(BaseModel):
    skills: Optional[list[str]] = None
    projects: Optional[list[str]] = None
    education: Optional[list[str]] = None
    experience: Optional[list[str]] = None
    certifications: Optional[list[str]] = None
    tools: Optional[list[str]] = None
    discussion_topics: Optional[list[str]] = None
    uncertainties: Optional[list[str]] = None
    confirmed_by_candidate: bool = True


class ModeRequest(BaseModel):
    mode: str

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"text", "video"}:
            raise ValueError("Mode must be text or video")
        return value


class AnswerRequest(BaseModel):
    question_id: str
    answer_text: str = Field(min_length=1, max_length=10000)

    @field_validator("answer_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Answer is required")
        return value
