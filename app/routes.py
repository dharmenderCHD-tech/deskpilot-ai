import json
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import func, or_

from app.agent import DeskPilotAgent
from app.extensions import db
from app.llm import LLMResponseError, LLMUnavailableError
from app.models import AuditEntry, Ticket
from app.redaction import redact_pii
from app.runbooks import RUNBOOKS
from evaluate import evaluate_cases

bp = Blueprint("main", __name__)


@bp.app_errorhandler(LLMUnavailableError)
def handle_llm_unavailable(error):
    return jsonify({"error": str(error)}), 503


@bp.app_errorhandler(LLMResponseError)
def handle_llm_response_error(error):
    return jsonify({"error": str(error)}), 502


@bp.get("/")
def index():
    return render_template("index.html")


@bp.post("/api/triage")
def triage():
    payload = request.get_json(silent=True) or {}
    title = redact_pii(str(payload.get("title", "")).strip())[:200]
    description = redact_pii(str(payload.get("description", "")).strip())[:5000]
    if len(title) < 3 or len(description) < 3:
        return jsonify({"error": "A title and description of at least 3 characters are required."}), 400

    from flask import current_app
    agent = DeskPilotAgent(current_app)
    response = agent.handle(title, description)

    ticket = Ticket(
        title=title,
        description=description,
        category=response.category.value,
        priority=response.priority,
        route=response.route.value,
        status="open",
        recommendation=response.recommendation,
        evidence_json=json.dumps(response.citations),
        needs_clarification=response.needs_clarification,
        ai_draft=response.recommendation,
        symptoms_json=json.dumps(response.symptoms),
        platform=response.platform,
        error_details=response.error_details,
        business_impact=response.business_impact,
        missing_information_json=json.dumps(response.missing_information),
    )
    db.session.add(ticket)
    db.session.flush()
    db.session.add(AuditEntry(
        ticket_id=ticket.id,
        action="triaged",
        details=f"category={ticket.category}; priority={ticket.priority}; route={ticket.route}",
        actor="system",
    ))
    for agent_entry in agent.audit_entries:
        db.session.add(AuditEntry(
            ticket_id=ticket.id,
            action=agent_entry["action"],
            details=agent_entry["details"],
            actor="system",
        ))
    db.session.commit()

    return jsonify({
        "ticket_id": ticket.id,
        "category": ticket.category,
        "priority": ticket.priority,
        "route": ticket.route,
        "summary": response.summary,
        "recommendation": response.recommendation,
        "needs_clarification": response.needs_clarification,
        "clarifying_question": response.clarifying_question,
        "citations": response.citations,
    })


@bp.post("/api/scenarios/analyze")
def analyze_scenarios():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("scenarios"), list):
        return jsonify({"error": "Provide exactly two scenarios."}), 400

    scenarios = payload["scenarios"]
    if len(scenarios) != 2:
        return jsonify({"error": "Provide exactly two scenarios."}), 400

    prepared = []
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            return jsonify({"error": "Each scenario must include a title and description."}), 400
        title = redact_pii(str(scenario.get("title", "")).strip())[:200]
        description = redact_pii(str(scenario.get("description", "")).strip())[:5000]
        if len(title) < 3 or len(description) < 3:
            return jsonify({"error": "Each scenario needs a title and description of at least 3 characters."}), 400
        prepared.append((title, description))

    from flask import current_app
    agent = DeskPilotAgent(current_app)
    results = [agent.handle(title, description).model_dump(mode="json") for title, description in prepared]
    return jsonify({"scenarios": results, "persisted": False})


@bp.get("/api/evaluation")
def evaluation_data():
    result = evaluate_cases()
    return jsonify({
        **result,
        "sample_size": len(result["cases"]),
        "all_passed": all(case["passed"] for case in result["cases"]),
    })


@bp.get("/api/tickets")
def list_tickets():
    query = Ticket.query
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    if status:
        query = query.filter(Ticket.status == status)
    if category:
        query = query.filter(Ticket.category == category)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Ticket.title.ilike(pattern), Ticket.description.ilike(pattern)))
    tickets = query.order_by(Ticket.created_at.desc()).limit(500).all()
    return jsonify([{
        "id": ticket.id,
        "title": ticket.title,
        "category": ticket.category,
        "priority": ticket.priority,
        "route": ticket.route,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat(),
    } for ticket in tickets])


@bp.get("/api/dashboard")
def dashboard_data():
    period = request.args.get("period", "7d")
    if period not in {"7d", "30d"}:
        return jsonify({"error": "Period must be 7d or 30d."}), 400

    now = datetime.now(timezone.utc)
    day_count = 7 if period == "7d" else 30
    first_day = now.date() - timedelta(days=day_count - 1)
    start = datetime.combine(first_day, datetime.min.time(), tzinfo=timezone.utc)

    status_counts = dict(
        db.session.query(Ticket.status, func.count(Ticket.id))
        .group_by(Ticket.status)
        .all()
    )
    total = sum(status_counts.values())
    reviewed_count = AuditEntry.query.filter_by(action="reviewed").count()
    triaged = Ticket.query.filter(Ticket.created_at >= start).all()
    daily = {}
    for offset in range(day_count):
        day = first_day + timedelta(days=offset)
        daily[day.isoformat()] = {"date": day.isoformat(), "open": 0, "completed": 0}
    for ticket in triaged:
        created_at = ticket.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        bucket = daily.get(created_at.date().isoformat())
        if bucket is not None:
            bucket["completed" if ticket.status in {"resolved", "closed"} else "open"] += 1

    return jsonify({
        "period": period,
        "metrics": {
            "open": status_counts.get("open", 0),
            "resolved": status_counts.get("resolved", 0),
            "closed": status_counts.get("closed", 0),
            "total": total,
            "reviewer_changes": reviewed_count,
        },
        "daily": list(daily.values()),
        "status_counts": status_counts,
        "range_start": first_day.isoformat(),
        "range_end": now.date().isoformat(),
    })


@bp.get("/api/runbooks")
def list_runbooks():
    return jsonify([{
        "id": runbook["id"],
        "title": runbook["title"],
        "category": runbook["category"],
        "keywords": runbook["keywords"],
        "body": runbook["body"],
    } for runbook in RUNBOOKS])


@bp.get("/api/audit")
def list_audit_entries():
    query = AuditEntry.query.join(Ticket)
    action = request.args.get("action", "").strip()
    search = request.args.get("q", "").strip()
    if action:
        query = query.filter(AuditEntry.action == action)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(
            Ticket.title.ilike(pattern),
            AuditEntry.details.ilike(pattern),
            AuditEntry.actor.ilike(pattern),
        ))
    entries = query.order_by(AuditEntry.created_at.desc()).limit(500).all()
    return jsonify([{
        "id": entry.id,
        "ticket_id": entry.ticket_id,
        "ticket_title": entry.ticket.title,
        "action": entry.action,
        "details": entry.details,
        "actor": entry.actor,
        "created_at": entry.created_at.isoformat(),
    } for entry in entries])


@bp.get("/api/tickets/<int:ticket_id>")
def get_ticket(ticket_id):
    ticket = db.session.get(Ticket, ticket_id)
    if ticket is None:
        from flask import abort
        abort(404)
    return jsonify({
        "id": ticket.id,
        "title": ticket.title,
        "description": ticket.description,
        "category": ticket.category,
        "priority": ticket.priority,
        "route": ticket.route,
        "status": ticket.status,
        "recommendation": ticket.recommendation,
        "evidence": json.loads(ticket.evidence_json or "[]"),
        "needs_clarification": ticket.needs_clarification,
        "reviewer_note": ticket.reviewer_note,
        "ai_draft": ticket.ai_draft,
        "reviewer_draft": ticket.reviewer_draft,
        "approval_status": ticket.approval_status,
        "symptoms": json.loads(ticket.symptoms_json or "[]"),
        "platform": ticket.platform,
        "error_details": ticket.error_details,
        "business_impact": ticket.business_impact,
        "missing_information": json.loads(ticket.missing_information_json or "[]"),
        "reviewer_decision_at": ticket.reviewer_decision_at.isoformat() if ticket.reviewer_decision_at else None,
        "audit": [{
            "action": entry.action,
            "details": entry.details,
            "actor": entry.actor,
            "created_at": entry.created_at.isoformat(),
        } for entry in sorted(ticket.audit_entries, key=lambda item: item.created_at)],
    })


@bp.post("/api/tickets/<int:ticket_id>/review")
def review_ticket(ticket_id):
    ticket = db.session.get(Ticket, ticket_id)
    if ticket is None:
        from flask import abort
        abort(404)
    payload = request.get_json(silent=True) or {}
    from flask import current_app
    reviewer_key = current_app.config.get("REVIEWER_API_KEY")
    if reviewer_key and request.headers.get("X-Reviewer-Key") != reviewer_key:
        return jsonify({"error": "Reviewer authorization required."}), 401

    allowed_routes = {
        "self_service", "service_desk", "security", "escalate_noc",
        "request_details", "human_approval", "out_of_scope",
    }
    route = payload.get("route")
    status = payload.get("status")
    approval_status = payload.get("approval_status")
    reviewer_draft = payload.get("reviewer_draft")
    note = redact_pii(str(payload.get("note", "")).strip())[:2000]
    if route not in allowed_routes:
        return jsonify({"error": "Invalid route."}), 400
    if status not in {"open", "resolved", "closed"}:
        return jsonify({"error": "Invalid status."}), 400
    if approval_status not in {None, "pending", "approved", "rejected"}:
        return jsonify({"error": "Invalid approval status."}), 400
    if reviewer_draft is not None:
        reviewer_draft = str(reviewer_draft).strip()[:2000]
        if not reviewer_draft:
            return jsonify({"error": "Reviewer draft cannot be empty."}), 400

    old_route, old_status = ticket.route, ticket.status
    ticket.route = route
    ticket.status = status
    ticket.reviewer_note = note
    if reviewer_draft is not None:
        ticket.reviewer_draft = reviewer_draft
        ticket.recommendation = reviewer_draft
    if approval_status is not None:
        ticket.approval_status = approval_status
    ticket.reviewer_decision_at = datetime.now(timezone.utc)
    db.session.add(AuditEntry(
        ticket_id=ticket.id,
        action="reviewed",
        details=(
            f"route={old_route}->{route}; status={old_status}->{status}; "
            f"approval={approval_status or 'unchanged'}; response_edited="
            f"{'true' if reviewer_draft is not None else 'false'}; note={note}"
        ),
        actor="reviewer",
    ))
    db.session.commit()
    return jsonify({"id": ticket.id, "route": ticket.route, "status": ticket.status})
