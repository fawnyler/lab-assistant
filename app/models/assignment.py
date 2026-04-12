from datetime import datetime
from sqlalchemy import String, DateTime, Integer, Float, Text, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.id"))
    external_resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    assignment_type: Mapped[str] = mapped_column(String(20))  # code, report, code_and_report
    max_score: Mapped[float] = mapped_column(Float, default=100.0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    time_limit_sec: Mapped[int] = mapped_column(Integer, default=30)
    memory_limit_mb: Mapped[int] = mapped_column(Integer, default=256)
    test_cases: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # [{input, expected_output, is_hidden}]
    required_sections: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{"name": ..., "criteria": ...}]
    target_groups: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [group_id, ...]
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    course = relationship("Course", back_populates="assignments")
    author = relationship("User", foreign_keys=[created_by])
    criteria = relationship("Criterion", back_populates="assignment", cascade="all, delete-orphan")
    submissions = relationship("Submission", back_populates="assignment")


class Criterion(Base):
    __tablename__ = "criteria"

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, ForeignKey("assignments.id"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    max_points: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(30))  # code_correctness, code_quality, code_semantic, report_structure, report_content
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    assignment = relationship("Assignment", back_populates="criteria")
    feedback_items = relationship("FeedbackItem", back_populates="criterion")
