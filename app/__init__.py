import os
from flask import Flask
from dotenv import load_dotenv

from app.extensions import db
from app.routes import bp


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///deskpilot.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        LLM_MODEL=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        OPENAI_API_KEY=os.getenv("OPENAI_API_KEY", ""),
        OPENAI_BASE_URL=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        REVIEWER_API_KEY=os.getenv("REVIEWER_API_KEY", ""),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        _migrate_ticket_columns()
        from app.seed import seed_database
        seed_database()

    return app


def _migrate_ticket_columns():
    engine = db.engine
    migrations = {
        "reviewer_note": "TEXT",
        "ai_draft": "TEXT",
        "reviewer_draft": "TEXT",
        "approval_status": "VARCHAR(30)",
        "symptoms_json": "TEXT",
        "platform": "VARCHAR(100)",
        "error_details": "TEXT",
        "business_impact": "TEXT",
        "missing_information_json": "TEXT",
        "reviewer_decision_at": "DATETIME",
    }
    with engine.connect() as connection:
        existing = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(tickets)").all()
        }
        for name, sql_type in migrations.items():
            if name not in existing:
                connection.exec_driver_sql(
                    f"ALTER TABLE tickets ADD COLUMN {name} {sql_type}"
                )
        connection.commit()
