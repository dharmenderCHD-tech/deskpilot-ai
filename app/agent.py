from pydantic import ValidationError

from app.llm import LLMResponseError, create_provider
from app.rag import search_runbooks
from app.routing import (
    classify_category,
    determine_priority,
    decide_route,
    extract_missing_information,
    extract_ticket_fields,
)
from app.schemas import AgentResponse
from app.tools import get_service_status


SYSTEM_PROMPT = (
    "You are an IT service desk triage assistant. Produce JSON only. "
    "Use only the supplied evidence. Never invent runbook IDs or status values. "
    "Extract symptoms, operating system/platform, error details, business impact and missing information. "
    "Do not override category, priority, route or approval decisions. "
    "Only cite a runbook ID from Retrieved evidence. Never fabricate citations. "
    "Do not execute administrative actions or reveal secrets."
)


class DeskPilotAgent:
    def __init__(self, app):
        self.app = app
        self.audit_entries = []

    def handle(self, title, description):
        combined = f"{title}\n{description}"
        category = classify_category(combined)
        evidence = search_runbooks(combined, category=category)
        missing = extract_missing_information(combined, category)
        extracted_fields = extract_ticket_fields(combined)

        status = None
        if category in ("VPN", "Email"):
            try:
                status = get_service_status(category.lower())
            except Exception as exc:
                status = {
                    "service": category.lower(),
                    "status": "unknown",
                    "summary": "Status unavailable; no health assumption made.",
                }
                self.audit_entries.append({
                    "action": "tool_error",
                    "details": f"tool=get_service_status; service={category.lower()}; error={type(exc).__name__}",
                })
            self.audit_entries.append({
                "action": "tool_result",
                "details": f"tool=get_service_status; service={category.lower()}; status={status.get('status')}; "
                           f"summary={status.get('summary')}",
            })
        if evidence:
            self.audit_entries.append({
                "action": "tool_result",
                "details": "tool=search_runbooks; result_ids=" + ",".join(item["id"] for item in evidence),
            })
        else:
            self.audit_entries.append({
                "action": "tool_result",
                "details": "tool=search_runbooks; result_ids=none",
            })

        priority = determine_priority(combined, category, status)
        route = decide_route(category, priority, combined, status, missing)

        provider = create_provider(self.app)
        prompt = self._build_prompt(title, description, category, priority, route, evidence, status)
        try:
            raw = provider.generate_structured(SYSTEM_PROMPT, prompt)
        except Exception as exc:
            self.audit_entries.append({
                "action": "llm_error",
                "details": f"type={type(exc).__name__}; error={str(exc)[:500]}",
            })
            raise
        self.audit_entries.append({
            "action": "llm_result",
            "details": "provider=OpenAI; operation=generate_structured; result=valid_json_pending_schema",
        })
        if not isinstance(raw, dict):
            raise LLMResponseError("OpenAI API returned an invalid response")
        raw["category"] = category
        raw["priority"] = priority
        raw["route"] = route
        raw["missing_information"] = missing
        citations = raw.get("citations", [])
        if not isinstance(citations, list):
            raise LLMResponseError("OpenAI API returned invalid citations")
        validated_citations = (
            [item["id"] for item in evidence if item["id"] in citations][:5]
            if evidence
            else []
        )
        raw["citations"] = validated_citations
        if evidence:
            self.audit_entries.append({
                "action": "citations",
                "details": "validated_citations=" + (",".join(validated_citations) if validated_citations else "none"),
            })
        raw["symptoms"] = extracted_fields["symptoms"] or raw.get("symptoms", [])
        raw["platform"] = extracted_fields["platform"] or raw.get("platform")
        raw["error_details"] = extracted_fields["error_details"] or raw.get("error_details")
        raw["business_impact"] = extracted_fields["business_impact"] or raw.get("business_impact")
        try:
            response = AgentResponse.model_validate(raw)
        except ValidationError as exc:
            raise LLMResponseError("OpenAI response did not match the expected schema") from exc
        self.audit_entries.append({
            "action": "decision",
            "details": f"category={category}; priority={priority}; route={route}; "
                       f"missing={','.join(missing) if missing else 'none'}",
        })
        return response

    def _build_prompt(self, title, description, category, priority, route, evidence, status):
        return (
            f"Ticket title: {title}\n"
            f"Ticket description: {description}\n"
            f"Deterministic category: {category}\n"
            f"Deterministic priority: {priority}\n"
            f"Deterministic route: {route}\n"
            f"Service status: {status}\n"
            f"Retrieved evidence: {evidence}\n"
            "Return this JSON shape: "
            '{"summary":"...", "recommendation":"...", "needs_clarification":false, '
            '"clarifying_question":null, "citations":["RB-ID"]}'
        )
