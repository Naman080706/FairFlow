"""Database tables from the PRD data model. JSON columns become JSONB on Postgres.

shortcut: no site or report tables yet; they come with multi-site compare and PDF reports (M3).
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Float, ForeignKey, String, Text, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from app.config import settings

J = JSON().with_variant(JSONB(), "postgresql")


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(2000))
    flows: Mapped[list] = mapped_column(J)
    goal: Mapped[str] = mapped_column(Text, default="")
    step_limit: Mapped[int] = mapped_column(default=40)
    time_limit_s: Mapped[int] = mapped_column(default=600)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued, running, done, failed
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    # NFR-7: what produced the findings
    llm_model: Mapped[str] = mapped_column(String(100), default="")
    prompt_version: Mapped[str] = mapped_column(String(50), default="")
    temperature: Mapped[float] = mapped_column(Float, default=0.0)
    app_version: Mapped[str] = mapped_column(String(20), default="")
    flow_runs: Mapped[list["FlowRun"]] = relationship(back_populates="audit", cascade="all, delete-orphan")
    findings: Mapped[list["Finding"]] = relationship(back_populates="audit", cascade="all, delete-orphan")


class FlowRun(Base):
    __tablename__ = "flow_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audit.id"))
    run_key: Mapped[str] = mapped_column(String(32))  # folder under data/runs
    flow_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    step_count: Mapped[int]
    stop_reason: Mapped[str] = mapped_column(Text)
    video_path: Mapped[str | None] = mapped_column(String(500))
    trace_path: Mapped[str | None] = mapped_column(String(500))
    audit: Mapped[Audit] = relationship(back_populates="flow_runs")
    steps: Mapped[list["Step"]] = relationship(back_populates="flow_run", cascade="all, delete-orphan",
                                               order_by="Step.index")


class Step(Base):
    __tablename__ = "step"
    id: Mapped[int] = mapped_column(primary_key=True)
    flow_run_id: Mapped[int] = mapped_column(ForeignKey("flow_run.id"))
    index: Mapped[int]
    url: Mapped[str] = mapped_column(String(2000))
    action: Mapped[dict | None] = mapped_column(J)
    screenshot_path: Mapped[str] = mapped_column(String(500))
    dom_snapshot: Mapped[dict] = mapped_column(J)
    cart_state: Mapped[dict] = mapped_column(J)
    prices: Mapped[list] = mapped_column(J)
    flow_run: Mapped[FlowRun] = relationship(back_populates="steps")
    probes: Mapped[list["Probe"]] = relationship(cascade="all, delete-orphan")


class Probe(Base):
    __tablename__ = "probe"
    id: Mapped[int] = mapped_column(primary_key=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("step.id"))
    probe_type: Mapped[str] = mapped_column(String(30))  # reload_and_fresh_context
    result: Mapped[dict] = mapped_column(J)
    screenshot_path: Mapped[str | None] = mapped_column(String(500))


class Finding(Base):
    __tablename__ = "finding"
    id: Mapped[int] = mapped_column(primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audit.id"))
    step_id: Mapped[int | None] = mapped_column(ForeignKey("step.id"))
    ccpa_category: Mapped[str] = mapped_column(String(40))
    detector: Mapped[str] = mapped_column(String(60))
    confidence: Mapped[str] = mapped_column(String(10))
    bbox: Mapped[list | None] = mapped_column(J)
    explanation: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(300), default="")  # what was flagged; matches findings across audits
    evidence_paths: Mapped[list] = mapped_column(J)
    review_status: Mapped[str] = mapped_column(String(20), default="needs_review")  # UX rule: start unreviewed
    review_note: Mapped[str] = mapped_column(Text, default="")
    audit: Mapped[Audit] = relationship(back_populates="findings")
    step: Mapped[Step | None] = relationship()


engine = create_engine(settings.database_url,
                       connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def migrate() -> None:
    """Bring the schema to the latest Alembic revision (run at API and worker start)."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")
