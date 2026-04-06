from datetime import datetime
from sqlalchemy import String, DateTime, Integer, Text, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class SubmissionCheck(Base):
    __tablename__ = "submission_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(Integer, ForeignKey("submissions.id"))
    check_type: Mapped[str] = mapped_column(String(30))  # tests, quality, report_structure, report_semantic
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, running, completed, failed
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    submission = relationship("Submission", back_populates="checks")
