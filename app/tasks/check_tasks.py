from datetime import datetime

from app.tasks.celery_app import celery_app
from app.database import SyncSessionLocal
from app.services.audit_service import log_action_sync


@celery_app.task(bind=True, max_retries=2)
def process_submission(self, submission_id: int):
    from app.models.submission import Submission
    from app.models.assignment import Assignment
    from app.services.submission_service import (
        run_code_check,
        run_report_check,
        ValidationError,
        ExtractionError,
    )
    from app.services.feedback_generator import generate_feedback_items
    from sqlalchemy import select

    db = SyncSessionLocal()

    try:
        submission = db.execute(
            select(Submission).where(Submission.id == submission_id)
        ).scalar_one()

        assignment = db.execute(
            select(Assignment).where(Assignment.id == submission.assignment_id)
        ).scalar_one()

        submission.status = "checking"
        submission.updated_at = datetime.utcnow()
        db.commit()

        has_critical_error = False

        if assignment.assignment_type in ("code", "code_and_report"):
            try:
                run_code_check(submission_id, db)
            except ValidationError as e:
                submission.status = "needs_fix"
                submission.updated_at = datetime.utcnow()
                log_action_sync(db, None, "check_completed", "submission", submission_id, {
                    "error": str(e),
                })
                db.commit()
                return {"status": "needs_fix", "error": str(e)}
            except Exception as e:
                has_critical_error = True
                log_action_sync(db, None, "check_completed", "submission", submission_id, {
                    "error": f"Code check error: {str(e)}",
                })

        if assignment.assignment_type in ("report", "code_and_report"):
            try:
                run_report_check(submission_id, db)
            except (ValidationError, ExtractionError) as e:
                submission.status = "needs_fix"
                submission.updated_at = datetime.utcnow()
                log_action_sync(db, None, "check_completed", "submission", submission_id, {
                    "error": str(e),
                })
                db.commit()
                return {"status": "needs_fix", "error": str(e)}
            except Exception as e:
                has_critical_error = True
                log_action_sync(db, None, "check_completed", "submission", submission_id, {
                    "error": f"Report check error: {str(e)}",
                })

        if has_critical_error:
            submission.status = "needs_fix"
            submission.updated_at = datetime.utcnow()
            db.commit()
            return {"status": "needs_fix", "error": "Critical error during check"}

        generate_feedback_items(submission_id, db)

        submission.status = "awaiting_moderation"
        submission.updated_at = datetime.utcnow()
        db.commit()

        return {"status": "awaiting_moderation", "submission_id": submission_id}

    except Exception as e:
        db.rollback()
        try:
            submission = db.execute(
                select(Submission).where(Submission.id == submission_id)
            ).scalar_one()
            submission.status = "needs_fix"
            submission.updated_at = datetime.utcnow()
            db.commit()
        except Exception:
            pass
        raise self.retry(exc=e, countdown=30)

    finally:
        db.close()
