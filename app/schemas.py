from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class Category(str, Enum):
    VPN = "VPN"
    EMAIL = "Email"
    SOFTWARE = "Software"
    UNKNOWN = "Unknown"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class Route(str, Enum):
    SELF_SERVICE = "self_service"
    SERVICE_DESK = "service_desk"
    SECURITY = "security"
    ESCALATE_NOC = "escalate_noc"
    REQUEST_DETAILS = "request_details"
    HUMAN_APPROVAL = "human_approval"
    OUT_OF_SCOPE = "out_of_scope"


class AgentResponse(BaseModel):
    category: Category
    priority: str = Field(pattern=r"^(P1|P2|P3|P4)$")
    route: Route
    summary: str = Field(min_length=1, max_length=500)
    recommendation: str = Field(min_length=1, max_length=2000)
    needs_clarification: bool = False
    clarifying_question: Optional[str] = None
    citations: list[str] = Field(default_factory=list, max_length=5)
    symptoms: list[str] = Field(default_factory=list, max_length=20)
    platform: Optional[str] = None
    error_details: Optional[str] = None
    business_impact: Optional[str] = None
    missing_information: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("clarifying_question")
    @classmethod
    def clarify_when_requested(cls, value, info):
        if info.data.get("needs_clarification") and not value:
            if not value:
                raise ValueError("clarifying_question is required when clarification is needed")
        return value
