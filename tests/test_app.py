import pytest

from app import create_app
from app.llm import LLMUnavailableError, OpenAIProvider, create_provider
from app.extensions import db
from app.routing import classify_category, determine_priority, decide_route
from app.rag import search_runbooks
from app.schemas import AgentResponse
from app.models import AuditEntry, Ticket
from app.tools import get_service_status
from app.agent import DeskPilotAgent
from app.routing import extract_ticket_fields


@pytest.fixture
def app(monkeypatch):
    def fake_generate_structured(self, system_prompt, user_prompt):
        return {
            "summary": "Mock triage summary",
            "recommendation": "Review the retrieved runbook guidance.",
            "needs_clarification": False,
            "clarifying_question": None,
            "citations": [],
        }

    monkeypatch.setattr(OpenAIProvider, "generate_structured", fake_generate_structured)
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "OPENAI_API_KEY": "test-key",
        "REVIEWER_API_KEY": "",
    })
    yield app
    with app.app_context():
        db.session.remove()


def test_openai_is_the_only_default_provider(app):
    assert isinstance(create_provider(app), OpenAIProvider)


def test_openai_provider_requires_api_key():
    provider = OpenAIProvider("", "https://api.openai.com/v1", "gpt-4o-mini")
    with pytest.raises(LLMUnavailableError, match="OPENAI_API_KEY"):
        provider.generate_structured("system", "user")


def test_openai_provider_sends_configured_model_and_key(monkeypatch):
    request = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    def fake_post(url, **kwargs):
        request["url"] = url
        request.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("app.llm.httpx.post", fake_post)
    provider = OpenAIProvider("test-key", "https://api.openai.com/v1/", "gpt-4o-mini")

    assert provider.generate_structured("system", "user") == {"ok": True}
    assert request["url"] == "https://api.openai.com/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["model"] == "gpt-4o-mini"
    assert request["json"]["response_format"] == {"type": "json_object"}
    assert "temperature" not in request["json"]


def test_openai_provider_reports_api_error_without_exposing_key(monkeypatch):
    import httpx

    api_key = "private-test-token"

    class FakeResponse:
        status_code = 404

        def raise_for_status(self):
            request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
            response = httpx.Response(
                404,
                request=request,
                json={"error": {"message": "The model `gpt-invalid` does not exist."}},
            )
            raise httpx.HTTPStatusError("request failed", request=request, response=response)

    monkeypatch.setattr("app.llm.httpx.post", lambda *args, **kwargs: FakeResponse())
    provider = OpenAIProvider(api_key, "https://api.openai.com/v1", "gpt-invalid")
    with pytest.raises(LLMUnavailableError, match="HTTP 404.*does not exist") as error:
        provider.generate_structured("system", "user")
    assert api_key not in str(error.value)


def test_openai_provider_rejects_non_official_base_url():
    provider = OpenAIProvider("test-key", "https://example.invalid/v1", "gpt-4o-mini")
    with pytest.raises(LLMUnavailableError, match="OPENAI_BASE_URL must be"):
        provider.generate_structured("system", "user")


@pytest.fixture
def client(app):
    return app.test_client()


def test_vpn_outage_category_priority_and_route():
    text = "Five remote users receive certificate expired; the VPN issue may be company-wide."
    category = classify_category(text)
    priority = determine_priority(text, category)
    route = decide_route(category, priority, text)
    assert category == "VPN"
    assert priority == "P1"
    assert route == "escalate_noc"


def test_office_wifi_scenario_is_service_desk():
    text = "GlobalProtect succeeds over hotspot but times out on office Wi-Fi."
    category = classify_category(text)
    priority = determine_priority(text, category)
    route = decide_route(category, priority, text)
    assert category == "VPN"
    assert priority == "P3"
    assert route == "service_desk"


def test_runbook_search_returns_office_wifi_guidance():
    matches = search_runbooks("office Wi-Fi hotspot VPN timeout", category="VPN")
    assert matches
    assert matches[0]["id"] == "RB-VPN-002"


def test_pydantic_rejects_missing_clarification_question():
    with pytest.raises(Exception):
        AgentResponse(
            category="VPN",
            priority="P3",
            route="request_details",
            summary="VPN issue",
            recommendation="Collect details",
            needs_clarification=True,
            clarifying_question=None,
        )


def test_triage_api_persists_ticket_and_audit_entry(client):
    response = client.post("/api/triage", json={
        "title": "VPN fails on office Wi-Fi",
        "description": "VPN times out only on managed office Wi-Fi.",
    })
    assert response.status_code == 200
    body = response.get_json()
    assert body["ticket_id"] > 0
    assert body["category"] == "VPN"
    detail = client.get(f"/api/tickets/{body['ticket_id']}").get_json()
    assert detail["audit"]


def test_triage_api_surfaces_openai_unavailability(client, monkeypatch):
    def unavailable(self, system_prompt, user_prompt):
        raise LLMUnavailableError("OPENAI_API_KEY is not configured")

    monkeypatch.setattr(OpenAIProvider, "generate_structured", unavailable)
    response = client.post("/api/triage", json={
        "title": "VPN issue",
        "description": "VPN times out on the office network.",
    })
    assert response.status_code == 503
    assert response.get_json()["error"] == "OPENAI_API_KEY is not configured"


def test_triage_api_rejects_invalid_openai_response(client, monkeypatch):
    def invalid_response(self, system_prompt, user_prompt):
        return {"summary": "Incomplete response"}

    monkeypatch.setattr(OpenAIProvider, "generate_structured", invalid_response)
    response = client.post("/api/triage", json={
        "title": "VPN issue",
        "description": "VPN times out on the office network.",
    })
    assert response.status_code == 502
    assert response.get_json()["error"] == "OpenAI response did not match the expected schema"


def test_triage_api_redacts_email_and_rejects_short_input(client):
    short = client.post("/api/triage", json={"title": "VPN", "description": "x"})
    assert short.status_code == 400
    response = client.post("/api/triage", json={
        "title": "VPN issue",
        "description": "Employee employee@example.com cannot connect to VPN.",
    })
    assert response.status_code == 200
    ticket = client.get(f"/api/tickets/{response.get_json()['ticket_id']}").get_json()
    assert "[REDACTED_EMAIL]" in ticket["description"]


def test_dashboard_and_ticket_filters_use_persisted_records(client):
    dashboard = client.get("/api/dashboard?period=7d")
    assert dashboard.status_code == 200
    metrics = dashboard.get_json()["metrics"]
    assert metrics["total"] == 2
    assert metrics["open"] == 2

    vpn_tickets = client.get("/api/tickets?category=VPN&status=open").get_json()
    assert len(vpn_tickets) == 2
    office_ticket = client.get("/api/tickets?q=office%20Wi-Fi").get_json()
    assert len(office_ticket) == 1


def test_policy_and_audit_views_return_database_and_runbook_data(client):
    policies = client.get("/api/runbooks").get_json()
    assert any(policy["id"] == "RB-VPN-002" for policy in policies)

    audit = client.get("/api/audit?action=seeded").get_json()
    assert len(audit) == 2
    assert all(entry["ticket_title"] for entry in audit)


def test_evaluation_api_reports_ground_truth_rule_results(client):
    response = client.get("/api/evaluation")
    assert response.status_code == 200
    result = response.get_json()
    assert result["sample_size"] == 5
    assert result["all_passed"] is True
    assert result["metrics"]["category"] == {"correct": 5, "total": 5, "accuracy": 1.0}
    assert result["metrics"]["priority"]["accuracy"] == 1.0
    assert result["metrics"]["route"]["accuracy"] == 1.0


def test_scenario_analysis_does_not_persist_ticket_or_audit(client, app):
    payload = {"scenarios": [
        {"title": "VPN outage", "description": "Five users cannot connect to VPN."},
        {"title": "VPN fails on office Wi-Fi", "description": "VPN works with hotspot but times out on office Wi-Fi."},
    ]}
    with app.app_context():
        ticket_count = Ticket.query.count()
        audit_count = AuditEntry.query.count()

    response = client.post("/api/scenarios/analyze", json=payload)
    assert response.status_code == 200
    result = response.get_json()
    assert result["persisted"] is False
    assert len(result["scenarios"]) == 2
    assert result["scenarios"][0]["category"] == "VPN"
    assert result["scenarios"][0]["route"] == "escalate_noc"
    assert result["scenarios"][1]["category"] == "VPN"
    assert result["scenarios"][1]["priority"] == "P3"
    assert result["scenarios"][1]["route"] == "request_details"

    with app.app_context():
        assert Ticket.query.count() == ticket_count
        assert AuditEntry.query.count() == audit_count

def test_scenario_analysis_rejects_invalid_count_or_short_input(client):
    assert client.post("/api/scenarios/analyze", json={"scenarios": []}).status_code == 400
    response = client.post("/api/scenarios/analyze", json={"scenarios": [
        {"title": "VPN", "description": "x"},
        {"title": "Email issue", "description": "Cannot sign in."},
    ]})
    assert response.status_code == 400


def test_reviewer_override_updates_ticket_and_appends_audit(client, app):
    note = "Analyst confirmed VPN gateway is healthy."
    response = client.post("/api/tickets/1/review", json={
        "route": "service_desk",
        "status": "resolved",
        "note": note,
    })
    assert response.status_code == 200
    assert response.get_json()["route"] == "service_desk"
    assert response.get_json()["status"] == "resolved"

    with app.app_context():
        ticket = db.session.get(Ticket, 1)
        assert ticket.reviewer_note == note

    ticket = client.get("/api/tickets/1").get_json()
    assert ticket["status"] == "resolved"
    assert ticket["reviewer_note"] == note
    assert any(entry["action"] == "reviewed" for entry in ticket["audit"])


def test_reviewer_key_is_required_when_configured(client, app):
    app.config["REVIEWER_API_KEY"] = "test-reviewer-key"
    payload = {
        "route": "service_desk",
        "status": "resolved",
        "note": "Reviewer authorization confirmed.",
    }

    unauthorized = client.post("/api/tickets/1/review", json=payload)
    assert unauthorized.status_code == 401
    assert unauthorized.get_json()["error"] == "Reviewer authorization required."

    with app.app_context():
        ticket = db.session.get(Ticket, 1)
        assert ticket.reviewer_note is None
        assert not any(entry.action == "reviewed" for entry in ticket.audit_entries)

    authorized = client.post(
        "/api/tickets/1/review",
        json=payload,
        headers={"X-Reviewer-Key": "test-reviewer-key"},
    )
    assert authorized.status_code == 200
    assert client.get("/api/tickets/1").get_json()["reviewer_note"] == payload["note"]


def test_same_vpn_complaint_routes_from_status(app, monkeypatch):
    from app.agent import DeskPilotAgent

    def fake_generate_structured(self, system_prompt, user_prompt):
        return {
            "summary": "VPN diagnosis",
            "recommendation": "Follow the approved VPN runbook.",
            "needs_clarification": False,
            "clarifying_question": None,
            "citations": ["RB-VPN-001"],
            "symptoms": ["cannot connect"],
            "platform": "Windows",
            "error_details": "certificate expired",
            "business_impact": "internal access unavailable",
        }

    monkeypatch.setattr(OpenAIProvider, "generate_structured", fake_generate_structured)
    agent = DeskPilotAgent(app)
    text = "Cannot connect to VPN; Windows shows certificate expired and internal access is unavailable."

    monkeypatch.setattr("app.agent.get_service_status", lambda service: {
        "service": "vpn", "status": "operational", "summary": "VPN gateways are healthy."
    })
    healthy = agent.handle("VPN issue", text)

    monkeypatch.setattr("app.agent.get_service_status", lambda service: {
        "service": "vpn", "status": "outage", "summary": "VPN gateways are unavailable."
    })
    outage = agent.handle("VPN issue", text)

    assert healthy.route.value == "service_desk"
    assert outage.route.value == "escalate_noc"


def test_unknown_status_is_never_healthy(app, monkeypatch):
    from app.agent import DeskPilotAgent

    monkeypatch.setattr("app.agent.get_service_status", lambda service: {
        "service": "vpn", "status": "unknown", "summary": "Status unavailable."
    })
    monkeypatch.setattr(OpenAIProvider, "generate_structured", lambda self, system, user: {
        "summary": "VPN diagnosis",
        "recommendation": "Collect details before troubleshooting.",
        "needs_clarification": True,
        "clarifying_question": "Which operating system and exact error are you seeing?",
        "citations": [],
    })

    response = DeskPilotAgent(app).handle(
        "VPN issue",
        "Cannot connect to VPN and access internal applications.",
    )
    assert response.route.value == "request_details"
    assert response.citations == []


def test_out_of_scope_and_software_approval(app):
    assert classify_category("Printer in finance is offline.") == "OUT_OF_SCOPE"
    assert decide_route("OUT_OF_SCOPE", "P4", "Printer in finance is offline.") == "out_of_scope"
    assert classify_category("I need Jira software access for reporting.") == "Software"
    assert decide_route("Software", "P4", "I need Jira software access for reporting.") == "human_approval"


def test_service_status_failures_do_not_assume_health(monkeypatch):
    monkeypatch.setitem(get_service_status.__globals__["SERVICE_STATUS"], "vpn", None)
    result = get_service_status("vpn")
    assert result["status"] == "unknown"


def test_citations_must_match_retrieved_runbooks(app, monkeypatch):
    monkeypatch.setattr(OpenAIProvider, "generate_structured", lambda self, system, user: {
        "summary": "VPN diagnosis",
        "recommendation": "Check the VPN gateway.",
        "needs_clarification": False,
        "clarifying_question": None,
        "citations": ["RB-FABRICATED"],
    })
    agent = DeskPilotAgent(app)
    response = agent.handle(
        "VPN issue",
        "Windows VPN certificate expired and office Wi-Fi times out.",
    )
    assert response.citations == []


def test_reviewer_edit_and_approval_are_traceable(client):
    original = client.post("/api/triage", json={
        "title": "Email issue",
        "description": "Thunderbird cannot send email and reports SMTP timeout.",
    })
    ticket_id = original.get_json()["ticket_id"]
    reviewed = client.post(f"/api/tickets/{ticket_id}/review", json={
        "route": "service_desk",
        "status": "resolved",
        "approval_status": "approved",
        "reviewer_draft": "Verified with the messaging team; restart Thunderbird.",
        "note": "Approved after checking SMTP settings.",
    })
    assert reviewed.status_code == 200

    ticket = client.get(f"/api/tickets/{ticket_id}").get_json()
    assert ticket["ai_draft"]
    assert ticket["reviewer_draft"] == "Verified with the messaging team; restart Thunderbird."
    assert ticket["approval_status"] == "approved"
    assert ticket["reviewer_decision_at"]
    assert any(entry["action"] == "reviewed" for entry in ticket["audit"])


def test_vague_ticket_requests_missing_information(app, monkeypatch):
    monkeypatch.setattr(OpenAIProvider, "generate_structured", lambda self, system, user: {
        "summary": "More details are needed.",
        "recommendation": "Please provide the operating system and exact error.",
        "needs_clarification": True,
        "clarifying_question": "What operating system are you using and what exact error appears?",
        "citations": [],
        "symptoms": [],
        "platform": None,
        "error_details": None,
        "business_impact": None,
    })
    response = DeskPilotAgent(app).handle("It's not working", "It is not working.")
    assert response.category.value == "Unknown"
    assert response.route.value == "request_details"
    assert response.needs_clarification is True
    assert "operating" in response.clarifying_question.lower()


def test_ubuntu_thunderbird_and_software_runbooks_are_retrievable():
    ubuntu = search_runbooks("Ubuntu VPN certificate error", category="VPN")
    thunderbird = search_runbooks("Thunderbird SMTP email setup", category="Email")
    software = search_runbooks("Jira software access approval", category="Software")
    assert any(match["id"] == "RB-UBUNTU-001" for match in ubuntu)
    assert any(match["id"] == "RB-THUNDERBIRD-001" for match in thunderbird)
    assert any(match["id"] == "RB-SOFTWARE-001" for match in software)


def test_ticket_fields_are_extracted_deterministically():
    fields = extract_ticket_fields(
        "Windows VPN certificate expired; internal access unavailable and five users are affected."
    )
    assert "certificate expired" in fields["symptoms"]
    assert fields["platform"] == "windows"
    assert "certificate" in (fields["error_details"] or "").lower()
    assert "unavailable" in (fields["business_impact"] or "").lower()


def test_reopen_preserves_draft_edit_approval_and_audit(client):
    create = client.post("/api/triage", json={
        "title": "VPN issue",
        "description": "VPN certificate expired on Windows and internal access is unavailable.",
    })
    ticket_id = create.get_json()["ticket_id"]
    client.post(f"/api/tickets/{ticket_id}/review", json={
        "route": "service_desk",
        "status": "resolved",
        "approval_status": "approved",
        "reviewer_draft": "Verified instructions; retry after certificate renewal.",
        "note": "Approved.",
    })
    reopen = client.post(f"/api/tickets/{ticket_id}/review", json={
        "route": "service_desk",
        "status": "open",
        "approval_status": "pending",
        "reviewer_draft": "Verified instructions; retry after certificate renewal.",
        "note": "Reopened for follow-up.",
    })
    assert reopen.status_code == 200
    ticket = client.get(f"/api/tickets/{ticket_id}").get_json()
    assert ticket["ai_draft"]
    assert ticket["reviewer_draft"] == "Verified instructions; retry after certificate renewal."
    assert ticket["approval_status"] == "pending"
    assert [entry["action"] for entry in ticket["audit"]].count("reviewed") == 2
