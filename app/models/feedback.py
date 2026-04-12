from datetime import datetime
from sqlalchemy import DateTime, Integer, Float, Text, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class FeedbackItem(Base):
    __tablename__ = "feedback_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(Integer, ForeignKey("submissions.id"))
    criterion_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("criteria.id"), nullable=True)
    auto_comment: Mapped[str] = mapped_column(Text, default="")
    auto_score: Mapped[float] = mapped_column(Float, default=0.0)
    teacher_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    teacher_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_modified: Mapped[bool] = mapped_column(Boolean, default=False)

    submission = relationship("Submission", back_populates="feedback_items")
    criterion = relationship("Criterion", back_populates="feedback_items")
    history = relationship("FeedbackHistory", back_populates="feedback_item", cascade="all, delete-orphan")


class FeedbackHistory(Base):
    __tablename__ = "feedback_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_item_id: Mapped[int] = mapped_column(Integer, ForeignKey("feedback_items.id"))
    changed_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    old_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_comment: Mapped[str] = mapped_column(Text)
    old_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_score: Mapped[float] = mapped_column(Float)
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    feedback_item = relationship("FeedbackItem", back_populates="history")
    changed_by_user = relationship("User", foreign_keys=[changed_by])
