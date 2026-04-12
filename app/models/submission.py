from datetime import datetime
from sqlalchemy import String, DateTime, Integer, Float, ForeignKey, UniqueConstraint, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", "attempt_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, ForeignKey("assignments.id"))
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    attempt_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="created")
    # created, checking, needs_fix, awaiting_moderation, approved, sent_to_lms
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    lti_lineitem_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    late_penalty: Mapped[float] = mapped_column(Float, default=0.0)

    assignment = relationship("Assignment", back_populates="submissions")
    student = relationship("User", back_populates="submissions")
    files = relationship("SubmissionFile", back_populates="submission", cascade="all, delete-orphan")
    checks = relationship("SubmissionCheck", back_populates="submission", cascade="all, delete-orphan")
    feedback_items = relationship("FeedbackItem", back_populates="submission", cascade="all, delete-orphan")
    grade = relationship("Grade", back_populates="submission", uselist=False, cascade="all, delete-orphan")
    plagiarism_reports = relationship(
        "PlagiarismReport",
        back_populates="submission",
        foreign_keys="PlagiarismReport.submission_id",
        cascade="all, delete-orphan",
    )


class SubmissionFile(Base):
    __tablename__ = "submission_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(Integer, ForeignKey("submissions.id"))
    file_type: Mapped[str] = mapped_column(String(20))  # code, report, other
    original_name: Mapped[str] = mapped_column(String(500))
    stored_path: Mapped[str] = mapped_column(String(1000))
    file_size: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission = relationship("Submission", back_populates="files")
