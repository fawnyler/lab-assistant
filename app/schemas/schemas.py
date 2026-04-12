from pydantic import BaseModel
from datetime import datetime
from enum import Enum


class UserRole(str, Enum):
    student = "student"
    teacher = "teacher"
    admin = "admin"


class AssignmentType(str, Enum):
    code = "code"
    report = "report"
    code_and_report = "code_and_report"


class SubmissionStatus(str, Enum):
    created = "created"
    checking = "checking"
    needs_fix = "needs_fix"
    awaiting_moderation = "awaiting_moderation"
    approved = "approved"
    sent_to_lms = "sent_to_lms"


class CriterionCategory(str, Enum):
    code_correctness = "code_correctness"
    code_quality = "code_quality"
    code_semantic = "code_semantic"
    report_structure = "report_structure"
    report_content = "report_content"


class UserRead(BaseModel):
    id: int
    display_name: str
    email: str | None = None
    role: str

    model_config = {"from_attributes": True}


class LoginForm(BaseModel):
    username: str
    password: str
    role: UserRole = UserRole.student


class CourseRead(BaseModel):
    id: int
    external_id: str
    title: str
    owner_id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class TestCaseSchema(BaseModel):
    input: str
    expected_output: str
    is_hidden: bool = False


class AssignmentCreate(BaseModel):
    course_id: int
    title: str
    description: str = ""
    assignment_type: AssignmentType
    max_score: float = 100.0
    max_attempts: int = 3
    deadline: datetime | None = None
    time_limit_sec: int = 30
    memory_limit_mb: int = 256
    test_cases: list[TestCaseSchema] | None = None
    required_sections: list | None = None
    target_groups: list[int] | None = None


class AssignmentUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    assignment_type: AssignmentType | None = None
    max_score: float | None = None
    max_attempts: int | None = None
    deadline: datetime | None = None
    time_limit_sec: int | None = None
    memory_limit_mb: int | None = None
    required_sections: list | None = None
    target_groups: list[int] | None = None


class AssignmentRead(BaseModel):
    id: int
    course_id: int
    title: str
    description: str
    assignment_type: str
    max_score: float
    max_attempts: int
    deadline: datetime | None = None
    time_limit_sec: int
    memory_limit_mb: int
    test_cases: list[dict] | None = None
    required_sections: list[str] | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CriterionCreate(BaseModel):
    title: str
    description: str = ""
    max_points: float
    category: CriterionCategory
    sort_order: int = 0


class CriterionUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    max_points: float | None = None
    category: CriterionCategory | None = None
    sort_order: int | None = None


class CriterionRead(BaseModel):
    id: int
    assignment_id: int
    title: str
    description: str
    max_points: float
    category: str
    sort_order: int

    model_config = {"from_attributes": True}


class SubmissionStatusResponse(BaseModel):
    status: str
    updated_at: datetime

    model_config = {"from_attributes": True}


class SubmissionRead(BaseModel):
    id: int
    assignment_id: int
    student_id: int
    attempt_number: int
    status: str
    submitted_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FeedbackModerateItem(BaseModel):
    criterion_id: int
    teacher_comment: str | None = None
    teacher_score: float | None = None


class FeedbackModerateRequest(BaseModel):
    feedback_items: list[FeedbackModerateItem]


class FeedbackItemRead(BaseModel):
    id: int
    criterion_id: int
    auto_comment: str
    auto_score: float
    teacher_comment: str | None = None
    teacher_score: float | None = None
    is_modified: bool

    model_config = {"from_attributes": True}


class GradeRead(BaseModel):
    id: int
    submission_id: int
    draft_score: float
    final_score: float | None = None
    max_score: float
    approved_by: int | None = None
    approved_at: datetime | None = None
    sent_to_lms: bool
    sent_at: datetime | None = None

    model_config = {"from_attributes": True}


class TestCasesUpdate(BaseModel):
    test_cases: list[TestCaseSchema]


class LtiConfigCreate(BaseModel):
    issuer: str
    client_id: str
    auth_login_url: str
    auth_token_url: str
    key_set_url: str
    deployment_id: str
    private_key: str
    public_key: str
