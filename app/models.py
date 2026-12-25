from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Ticket(db.Model):
    __tablename__ = "tickets"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    priority = db.Column(db.String(20), nullable=False)
    route = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="open")
    recommendation = db.Column(db.Text, nullable=True)
    evidence_json = db.Column(db.Text, nullable=True)
    needs_clarification = db.Column(db.Boolean, nullable=False, default=False)
    reviewer_note = db.Column(db.Text, nullable=True)
    ai_draft = db.Column(db.Text, nullable=True)
    reviewer_draft = db.Column(db.Text, nullable=True)
    approval_status = db.Column(db.String(30), nullable=True)
    symptoms_json = db.Column(db.Text, nullable=True)
    platform = db.Column(db.String(100), nullable=True)
    error_details = db.Column(db.Text, nullable=True)
    business_impact = db.Column(db.Text, nullable=True)
    missing_information_json = db.Column(db.Text, nullable=True)
    reviewer_decision_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    audit_entries = db.relationship("AuditEntry", back_populates="ticket", cascade="all, delete-orphan")


class AuditEntry(db.Model):
    __tablename__ = "audit_entries"
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("tickets.id"), nullable=False)
    action = db.Column(db.String(50), nullable=False)
    details = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(100), nullable=False, default="system")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    ticket = db.relationship("Ticket", back_populates="audit_entries")
