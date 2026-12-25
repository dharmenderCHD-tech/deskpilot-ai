from app.extensions import db
from app.models import Ticket, AuditEntry


SAMPLES = [
    {
        "title": "VPN fails for several remote users",
        "description": "Five remote users receive certificate expired while connecting to VPN. The outage may be widespread.",
        "category": "VPN",
        "priority": "P1",
        "route": "escalate_noc",
        "status": "open",
        "recommendation": "Check VPN gateway status and escalate to the NOC; do not disable certificate validation.",
        "evidence_json": '["RB-VPN-001"]',
        "needs_clarification": False,
    },
    {
        "title": "VPN works at home, fails in office",
        "description": "GlobalProtect connects successfully over a hotspot but fails on office Wi-Fi with a timeout.",
        "category": "VPN",
        "priority": "P3",
        "route": "service_desk",
        "status": "open",
        "recommendation": "Compare network behavior, collect DNS results, and route to networking if the issue is office-specific.",
        "evidence_json": '["RB-VPN-002"]',
        "needs_clarification": False,
    },
]


def seed_database():
    if Ticket.query.count() == 0:
        for item in SAMPLES:
            ticket = Ticket(**item)
            db.session.add(ticket)
            db.session.flush()
            db.session.add(AuditEntry(
                ticket_id=ticket.id,
                action="seeded",
                details="Sample ticket created for demonstration.",
                actor="system",
            ))
        db.session.commit()
