"""ZIYO+ 2.0 ecosystem models: Flashcards, Exam Reminders, Duels, Study Packs, Visual Diagrams."""
from datetime import datetime, UTC
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, JSONB, UUID


class FlashcardDeck(Base):
    """Spaced-repetition deck (manually created, AI-generated, or imported via share link)."""
    __tablename__ = "flashcard_decks"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    subject_id: Mapped[UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("subjects.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    faculty: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    share_code: Mapped[str | None] = mapped_column(String(24), unique=True, index=True, nullable=True)
    imports_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC), nullable=False)

    cards: Mapped[list["Flashcard"]] = relationship(
        "Flashcard", back_populates="deck", cascade="all, delete-orphan", order_by="Flashcard.created_at"
    )


class Flashcard(Base):
    __tablename__ = "flashcards"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    deck_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("flashcard_decks.id"), nullable=False, index=True)
    front: Mapped[str] = mapped_column(Text, nullable=False)
    back: Mapped[str] = mapped_column(Text, nullable=False)
    hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    mnemonic: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mastery: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0..5
    review_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    deck: Mapped[FlashcardDeck] = relationship("FlashcardDeck", back_populates="cards")


class ExamReminder(Base):
    """Student exam countdown + automated Telegram bot reminder schedule."""
    __tablename__ = "exam_reminders"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    faculty: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    exam_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cram_plan: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    remind_24h: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    remind_3h: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    remind_30m: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sent_24h: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sent_3h: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sent_30m: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)


class DuelChallenge(Base):
    """Viral 1v1 / group knowledge duel shareable via Telegram deep-link."""
    __tablename__ = "duel_challenges"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    creator_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    faculty: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    questions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    plays_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    participants: Mapped[list["DuelParticipant"]] = relationship(
        "DuelParticipant", back_populates="duel", cascade="all, delete-orphan", order_by="DuelParticipant.score.desc()"
    )


class DuelParticipant(Base):
    __tablename__ = "duel_participants"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    duel_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("duel_challenges.id"), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    time_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    answers: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    duel: Mapped[DuelChallenge] = relationship("DuelChallenge", back_populates="participants")

    __table_args__ = (
        UniqueConstraint("duel_id", "user_id", name="uq_duel_participant_user"),
        Index("ix_duel_participants_score", "duel_id", "score"),
    )


class StudyPack(Base):
    """Shareable study pack (notes, visual diagram, or cram kit) for organic group virality."""
    __tablename__ = "study_packs"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    creator_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    faculty: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    pack_type: Mapped[str] = mapped_column(String(40), default="diagram", nullable=False)
    content: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    imports_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)


class MistakeEntry(Base):
    """Xatolar daftari: testda noto'g'ri javob berilgan savollar."""
    __tablename__ = "mistake_entries"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    exam_id: Mapped[UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    topic: Mapped[str | None] = mapped_column(String(255), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    given_answer: Mapped[str | None] = mapped_column(String(500), nullable=True)
    correct_answer: Mapped[str | None] = mapped_column(String(500), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    __table_args__ = (
        Index("ix_mistakes_user_resolved", "user_id", "resolved"),
    )


class VisualDiagram(Base):
    """Interactive SVG node-graph (anatomy pathways, legal procedures, concept maps)."""
    __tablename__ = "visual_diagrams"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    faculty: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    graph: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # {nodes: [...], edges: [...], summary: "..."}
    ai_mode: Mapped[str] = mapped_column(String(20), default="real", nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="demo", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)
