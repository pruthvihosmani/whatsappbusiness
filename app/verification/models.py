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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.archive.models import utcnow
from app.events import DEFAULT_TENANT_ID
from core.db import Base


class VerificationState(StrEnum):
    COLLECTING_DETAILS = "collecting_details"
    AWAITING_DEGREE_CERTIFICATE = "awaiting_degree_certificate"
    AWAITING_IDENTITY_VERIFICATION = "awaiting_identity_verification"
    AWAITING_EMAIL_VERIFICATION = "awaiting_email_verification"
    AWAITING_PAYMENT_PROOF = "awaiting_payment_proof"
    AWAITING_REVIEW_CONFIRMATION = "awaiting_review_confirmation"
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    CLARIFICATION_REQUIRED = "clarification_required"
    VERIFIED_SUCCESSFULLY = "verified_successfully"


class VerificationRequest(Base):
    """Server-owned workflow state for one applicant request."""

    __tablename__ = "verification_requests"
    __table_args__ = (
        CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate', "
            "'awaiting_identity_verification', 'awaiting_email_verification', "
            "'awaiting_payment_proof', 'awaiting_review_confirmation', "
            "'submitted', 'under_review', 'clarification_required', "
            "'verified_successfully')",
            name="ck_verification_requests_state",
        ),
        CheckConstraint(
            "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
            "(state IN ('awaiting_degree_certificate', "
            "'awaiting_identity_verification', 'awaiting_email_verification', "
            "'awaiting_payment_proof', 'awaiting_review_confirmation', "
            "'submitted', 'under_review', 'clarification_required', "
            "'verified_successfully') "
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
        CheckConstraint(
            "state NOT IN ('awaiting_email_verification', "
            "'awaiting_payment_proof', 'awaiting_review_confirmation', "
            "'submitted', 'under_review', 'clarification_required', "
            "'verified_successfully') OR "
            "(identity_provider = 'digilocker' "
            "AND identity_subject_hash IS NOT NULL "
            "AND length(identity_subject_hash) = 64 "
            "AND identity_verified_at IS NOT NULL)",
            name="ck_verification_requests_identity_progress",
        ),
        CheckConstraint(
            "state NOT IN ('awaiting_payment_proof', "
            "'awaiting_review_confirmation', 'submitted', 'under_review', "
            "'clarification_required', 'verified_successfully') OR "
            "(verified_email IS NOT NULL AND btrim(verified_email) <> '' "
            "AND email_verified_at IS NOT NULL)",
            name="ck_verification_requests_email_progress",
        ),
        CheckConstraint(
            "state NOT IN ('submitted', 'under_review', "
            "'clarification_required', 'verified_successfully') OR "
            "(reference_number IS NOT NULL AND btrim(reference_number) <> '' "
            "AND submitted_at IS NOT NULL)",
            name="ck_verification_requests_submission_progress",
        ),
        CheckConstraint(
            "state <> 'clarification_required' OR "
            "clarification_reason IN ('document_unreadable', "
            "'document_mismatch', 'additional_document_required', "
            "'payment_unverified')",
            name="ck_verification_requests_clarification_reason",
        ),
        UniqueConstraint("request_id", name="uq_verification_requests_request_id"),
        UniqueConstraint(
            "reference_number", name="uq_verification_requests_reference_number"
        ),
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
    identity_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    identity_subject_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    identity_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reference_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    clarification_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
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
            "'verification_details_updated', 'verification_details_confirmed', "
            "'verification_document_attached', 'verification_identity_started', "
            "'verification_identity_verified', 'verification_email_challenge_sent', "
            "'verification_email_verified', 'verification_payment_proof_attached', "
            "'verification_submitted', 'verification_status_changed', "
            "'verification_clarification_document_attached')",
            name="ck_verification_audit_events_type",
        ),
        CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate', "
            "'awaiting_identity_verification', 'awaiting_email_verification', "
            "'awaiting_payment_proof', 'awaiting_review_confirmation', "
            "'submitted', 'under_review', 'clarification_required', "
            "'verified_successfully')",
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


class VerificationDocument(Base):
    """Applicant document metadata; bytes live behind the Storage boundary."""

    __tablename__ = "verification_documents"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('degree_certificate', 'payment_proof')",
            name="ck_verification_documents_type",
        ),
        CheckConstraint(
            "source_provider IN ('aisensy')",
            name="ck_verification_documents_source_provider",
        ),
        CheckConstraint(
            "mime_type IN ('application/pdf', 'image/jpeg', 'image/png')",
            name="ck_verification_documents_mime_type",
        ),
        CheckConstraint("file_size > 0", name="ck_verification_documents_file_size"),
        CheckConstraint("revision >= 1", name="ck_verification_documents_revision"),
        UniqueConstraint("document_id", name="uq_verification_documents_document_id"),
        UniqueConstraint(
            "tenant_id",
            "source_provider",
            "source_media_id",
            name="uq_verification_documents_provider_media",
        ),
        UniqueConstraint(
            "request_id",
            "document_type",
            "revision",
            name="uq_verification_documents_request_type_revision",
        ),
        Index(
            "uq_verification_documents_current_request_type",
            "request_id",
            "document_type",
            unique=True,
            postgresql_where=text("superseded_at IS NULL"),
        ),
        Index(
            "ix_verification_documents_tenant_request",
            "tenant_id",
            "request_id",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "verification_requests.request_id",
            name="fk_verification_documents_request_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_provider: Mapped[str] = mapped_column(String(32), nullable=False)
    source_media_id: Mapped[str] = mapped_column(String(128), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class VerificationIdentitySession(Base):
    """Short-lived OAuth state/PKCE material; provider tokens are never stored."""

    __tablename__ = "verification_identity_sessions"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('digilocker')",
            name="ck_verification_identity_sessions_provider",
        ),
        UniqueConstraint(
            "session_id", name="uq_verification_identity_sessions_session_id"
        ),
        UniqueConstraint(
            "state_hash", name="uq_verification_identity_sessions_state_hash"
        ),
        Index(
            "ix_verification_identity_sessions_tenant_request",
            "tenant_id",
            "request_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "verification_requests.request_id",
            name="fk_verification_identity_sessions_request_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_verifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class VerificationEmailChallenge(Base):
    """Short-lived email challenge; raw codes are never persisted."""

    __tablename__ = "verification_email_challenges"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="ck_verification_email_attempts"),
        CheckConstraint("max_attempts > 0", name="ck_verification_email_max_attempts"),
        UniqueConstraint(
            "challenge_id", name="uq_verification_email_challenges_challenge_id"
        ),
        Index(
            "ix_verification_email_challenges_tenant_request",
            "tenant_id",
            "request_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    challenge_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "verification_requests.request_id",
            name="fk_verification_email_challenges_request_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class VerificationStatusEvent(Base):
    """Append-only history for post-submission workflow statuses."""

    __tablename__ = "verification_status_events"
    __table_args__ = (
        CheckConstraint(
            "previous_state IN ('submitted', 'under_review', "
            "'clarification_required', 'verified_successfully')",
            name="ck_verification_status_events_previous",
        ),
        CheckConstraint(
            "current_state IN ('submitted', 'under_review', "
            "'clarification_required', 'verified_successfully')",
            name="ck_verification_status_events_current",
        ),
        CheckConstraint(
            "reason_code IS NULL OR reason_code IN ('document_unreadable', "
            "'document_mismatch', 'additional_document_required', "
            "'payment_unverified', 'document_reuploaded')",
            name="ck_verification_status_events_reason",
        ),
        UniqueConstraint(
            "status_event_id", name="uq_verification_status_events_event_id"
        ),
        Index(
            "ix_verification_status_events_tenant_request",
            "tenant_id",
            "request_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "verification_requests.request_id",
            name="fk_verification_status_events_request_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    previous_state: Mapped[str] = mapped_column(String(64), nullable=False)
    current_state: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
