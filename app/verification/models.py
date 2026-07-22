"""Persistence model and states for degree-verification requests."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.archive.models import utcnow
from app.events import DEFAULT_TENANT_ID
from core.db import Base


class VerificationState(StrEnum):
    COLLECTING_DETAILS = "collecting_details"
    AWAITING_DEGREE_CERTIFICATE = "awaiting_degree_certificate"


class VerificationRequest(Base):
    """Server-owned workflow state for one applicant request."""

    __tablename__ = "verification_requests"
    __table_args__ = (
        CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate')",
            name="ck_verification_requests_state",
        ),
        CheckConstraint(
            "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
            "(state = 'awaiting_degree_certificate' "
            "AND full_name IS NOT NULL AND btrim(full_name) <> '' "
            "AND registration_number IS NOT NULL AND btrim(registration_number) <> '' "
            "AND course IS NOT NULL AND btrim(course) <> '' "
            "AND passing_year IS NOT NULL "
            "AND college_name IS NOT NULL AND btrim(college_name) <> '' "
            "AND confirmed_at IS NOT NULL)",
            name="ck_verification_requests_state_details",
        ),
        CheckConstraint(
            "contact_wa_id ~ '^[1-9][0-9]{6,14}$'",
            name="ck_verification_requests_contact_wa_id",
        ),
        CheckConstraint(
            "passing_year IS NULL OR passing_year BETWEEN 1950 AND 9999",
            name="ck_verification_requests_passing_year",
        ),
        CheckConstraint("version >= 1", name="ck_verification_requests_version"),
        UniqueConstraint("request_id", name="uq_verification_requests_request_id"),
        UniqueConstraint(
            "tenant_id",
            "idempotency_key_hash",
            name="uq_verification_requests_tenant_idempotency",
        ),
        Index("ix_verification_requests_tenant_state", "tenant_id", "state"),
        Index("ix_verification_requests_tenant_contact", "tenant_id", "contact_wa_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    contact_wa_id: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(
        String(64), nullable=False, default=VerificationState.COLLECTING_DETAILS.value
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    registration_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    course: Mapped[str | None] = mapped_column(String(100), nullable=True)
    passing_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    college_name: Mapped[str | None] = mapped_column(String(256), nullable=True)

    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    @property
    def has_complete_details(self) -> bool:
        text_fields = (
            self.full_name,
            self.registration_number,
            self.course,
            self.college_name,
        )
        return all(value is not None and bool(value.strip()) for value in text_fields) and (
            self.passing_year is not None
        )


class VerificationAuditEvent(Base):
    """Append-only lifecycle history; unlike the outbox, workers never delete it."""

    __tablename__ = "verification_audit_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('verification_request_created', "
            "'verification_details_updated', 'verification_details_confirmed')",
            name="ck_verification_audit_events_type",
        ),
        CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate')",
            name="ck_verification_audit_events_state",
        ),
        CheckConstraint("version >= 1", name="ck_verification_audit_events_version"),
        UniqueConstraint("event_id", name="uq_verification_audit_events_event_id"),
        Index(
            "ix_verification_audit_events_tenant_request",
            "tenant_id",
            "request_id",
            "occurred_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "verification_requests.request_id",
            name="fk_verification_audit_events_request_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
