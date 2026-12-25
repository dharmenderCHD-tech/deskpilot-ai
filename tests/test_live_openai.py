import os

import pytest

from app import create_app
from app.agent import DeskPilotAgent


@pytest.mark.skipif(
    os.getenv("LIVE_OPENAI_TEST") != "1",
    reason="Set LIVE_OPENAI_TEST=1 to run the optional live OpenAI integration test",
)
def test_live_openai_deskpilot_ticket_workflow():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    response = DeskPilotAgent(app).handle(
        "VPN connection failure",
        "Windows VPN connection times out with error code 809; remote access to business applications is blocked.",
    )
    assert response.summary
    assert response.recommendation
    assert response.category.value == "VPN"
    assert response.route.value in {"service_desk", "request_details", "escalate_noc"}
    assert all(citation in {"RB-VPN-001", "RB-VPN-002"} for citation in response.citations)
