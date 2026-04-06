from app.models.user import User
from app.models.course import Course
from app.models.assignment import Assignment, Criterion
from app.models.submission import Submission, SubmissionFile
from app.models.check import SubmissionCheck
from app.models.feedback import FeedbackItem, FeedbackHistory
from app.models.grade import Grade
from app.models.plagiarism import PlagiarismReport
from app.models.audit import AuditLog
from app.models.lti import LtiConfig

__all__ = [
    "User",
    "Course",
    "Assignment",
    "Criterion",
    "Submission",
    "SubmissionFile",
    "SubmissionCheck",
    "FeedbackItem",
    "FeedbackHistory",
    "Grade",
    "PlagiarismReport",
    "AuditLog",
    "LtiConfig",
]
