import os
from pathlib import Path

import click
from flask import Flask, render_template
from sqlalchemy import text

from config import (
    CONFIG_MAP,
    BaseConfig,
    normalize_app_base_url,
    validate_production_config,
)
from app.extensions import csrf, db, login_manager, mail, migrate


def create_app(config_name: str | None = None) -> Flask:
    """Application factory creating a configured Flask instance."""
    resolved_env = config_name or os.environ.get("FLASK_ENV", "development")
    config_cls = CONFIG_MAP.get(resolved_env, CONFIG_MAP["development"])

    app = Flask(__name__)
    app.config.from_object(config_cls)
    app.config["ENV_NAME"] = resolved_env

    if resolved_env == "production":
        app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
        app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "")
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = BaseConfig.build_engine_options(
            app.config["SQLALCHEMY_DATABASE_URI"]
        )
        app.config["APP_BASE_URL"] = os.environ.get("APP_BASE_URL", "")
        validate_production_config(app.config)
    else:
        if os.environ.get("APP_BASE_URL"):
            app.config["APP_BASE_URL"] = os.environ.get("APP_BASE_URL")
        app.config["APP_BASE_URL"] = normalize_app_base_url(
            app.config.get("APP_BASE_URL", "http://localhost:5000"),
            require_https=False,
        )

    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:///"):
        db_path = app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    # Initialize Flask extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    mail.init_app(app)

    # Ensure SQLAlchemy models are imported for Alembic migration discovery
    from app import models  # noqa: F401

    # Register blueprints
    from app.analytics import analytics_bp
    from app.auth import auth_bp
    from app.auth.routes import settings as settings_view
    from app.automations import automations_bp
    from app.campaigns import campaigns_bp
    from app.dashboard import dashboard_bp
    from app.email_templates import email_templates_bp
    from app.segments import segments_bp
    from app.subscribers import subscribers_bp
    from app.subscribers.routes import public_unsubscribe

    app.register_blueprint(auth_bp, url_prefix="/auth")
    # Also expose /settings directly under root path per IA specification
    app.add_url_rule(
        "/settings",
        endpoint="auth.settings",
        view_func=settings_view,
        methods=["GET", "POST"],
    )
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(campaigns_bp, url_prefix="/campaigns")
    app.register_blueprint(subscribers_bp, url_prefix="/subscribers")
    app.register_blueprint(segments_bp, url_prefix="/segments")
    app.register_blueprint(email_templates_bp, url_prefix="/templates")
    app.register_blueprint(automations_bp, url_prefix="/automations")
    app.register_blueprint(analytics_bp)
    app.add_url_rule(
        "/unsubscribe/<token>",
        endpoint="public_unsubscribe",
        view_func=public_unsubscribe,
        methods=["GET", "POST"],
    )

    _register_error_handlers(app)
    _register_cli_commands(app)

    return app


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/error.html", code=403, title="Access denied", message="You do not have permission to access this resource."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/error.html", code=404, title="Page not found", message="The requested resource could not be found."), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="Server error", message="An unexpected error occurred. No partial changes were committed."), 500


def _register_cli_commands(app: Flask) -> None:
    @app.cli.command("db-status")
    def db_status():
        """Verify database connection and print active dialect."""
        dialect = db.engine.dialect.name
        db.session.execute(text("SELECT 1"))
        click.echo(f"Database connection healthy ({dialect}).")

    @app.cli.command("run-scheduler")
    def run_scheduler_cmd():
        """Run due scheduled campaigns and sequence steps."""
        from app.services.scheduler import run_due_jobs

        run = run_due_jobs(trigger_source="cli_worker")
        click.echo(
            f"Scheduler run #{run.id}: campaigns={run.campaigns_processed}, "
            f"sequences={run.sequence_steps_processed}, errors={run.errors_count}"
        )

    @app.cli.command("seed-demo")
    def seed_demo_cmd():
        """Populate synthetic @example.com demo records when absent."""
        from scripts.seed_demo import seed_demo_data

        created = seed_demo_data()
        click.echo("Demo workspace seeded (demo_user)." if created else "Demo workspace already present.")
