from datetime import datetime
from sqlalchemy import String, DateTime, Integer, Float, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class PlagiarismReport(Base):
    __tablename__ = "plagiarism_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(Integer, ForeignKey("submissions.id"))
    compared_submission_id: Mapped[int] = mapped_column(Integer, ForeignKey("submissions.id"))
    similarity_score: Mapped[float] = mapped_column(Float)
    matched_fragments: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    method: Mapped[str] = mapped_column(String(50))  # ast_hash, token_sequence
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission = relationship("Submission", back_populates="plagiarism_reports", foreign_keys=[submission_id])
    compared_submission = relationship("Submission", foreign_keys=[compared_submission_id])
