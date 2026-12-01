"""
Admin Router
Manages academic lifecycle operations restricted to Admins:
- Viewing enrolled students (with roll numbers, semester, year, graduation buffer status)
- Batch semester increment with exclusion list for year-back/detained students
- Final-semester transition into 6-month post-graduation access buffer & auto-purge
"""
from datetime import datetime, timedelta
from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User, StudentProfile
from app.models.notification import Notification
from app.schemas.user import (
    AdminStudentItem,
    IncrementSemesterRequest,
    IncrementSemesterResponse,
)
from app.services.auth_service import require_role, purge_expired_graduated_users

router = APIRouter(prefix="/admin", tags=["Admin Management"])

GRADUATION_BUFFER_DAYS = 180  # 6 months buffer for viva & final formalities


def get_max_semester_for_branch(branch: str, current_semester: int) -> int:
    """
    Returns the final semester number for a given IIPS programme.
    3-year UG programmes (BCA, B.Com Hons) have 6 semesters; 5-year integrated
    programmes (M.Tech IT/CS, MCA, MBA MS/TA) have 10 semesters.
    """
    b = (branch or "").strip().upper()
    if b in ("B.COM (HONS)", "B.COM", "BCA") and current_semester <= 6:
        return 6
    return 10


@router.get("/students", response_model=List[AdminStudentItem])
def list_students(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin"])),
):
    """
    Lists all active and buffered students for Admin semester increment management.
    Automatically purges any graduated students whose 6-month buffer has expired.
    """
    purge_expired_graduated_users(db)

    rows = (
        db.query(User, StudentProfile)
        .join(StudentProfile, User.id == StudentProfile.user_id)
        .filter(User.role == "student", User.is_active == True)
        .order_by(StudentProfile.semester.desc(), StudentProfile.branch, StudentProfile.roll_number, User.full_name)
        .all()
    )

    items: List[AdminStudentItem] = []
    for user, prof in rows:
        max_sem = get_max_semester_for_branch(prof.branch, prof.semester)
        items.append(
            AdminStudentItem(
                user_id=user.id,
                full_name=user.full_name,
                email=user.email,
                roll_number=prof.roll_number,
                branch=prof.branch,
                year=prof.year,
                semester=prof.semester,
                section=prof.section,
                cgpa=prof.cgpa,
                is_graduated=bool(prof.is_graduated),
                graduated_at=user.graduated_at,
                access_expires_at=user.access_expires_at,
                max_semester=max_sem,
                is_final_semester=(prof.semester >= max_sem) and not bool(prof.is_graduated),
            )
        )
    return items


@router.post("/increment-semester", response_model=IncrementSemesterResponse)
def increment_student_semesters(
    payload: IncrementSemesterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin"])),
):
    """
    Promotes all active students to their next semester, EXCEPT students listed
    in `excluded_user_ids` (e.g. year-back / detained students).
    Students currently in their final semester enter a 6-month (180-day) buffer
    before automatic account removal for data security and database cleanup.
    """
    purged_count = purge_expired_graduated_users(db)
    excluded_set = set(payload.excluded_user_ids or [])
    now = datetime.utcnow()
    expiry_date = now + timedelta(days=GRADUATION_BUFFER_DAYS)

    rows = (
        db.query(User, StudentProfile)
        .join(StudentProfile, User.id == StudentProfile.user_id)
        .filter(User.role == "student", User.is_active == True)
        .all()
    )

    incremented_count = 0
    graduated_buffer_count = 0
    excluded_count = 0

    for user, prof in rows:
        if user.id in excluded_set:
            excluded_count += 1
            continue

        # Already in 6-month post-graduation buffer — do not re-extend or increment
        if prof.is_graduated or user.access_expires_at is not None:
            continue

        max_sem = get_max_semester_for_branch(prof.branch, prof.semester)

        if prof.semester >= max_sem:
            # Final semester completed -> start 6-month buffer before auto-destruction
            prof.is_graduated = True
            user.graduated_at = now
            user.access_expires_at = expiry_date
            graduated_buffer_count += 1

            db.add(
                Notification(
                    student_id=user.id,
                    document_id=None,
                    title="Final Semester Completed — 6-Month Access Buffer",
                    message=(
                        f"Congratulations on completing Semester {prof.semester}! "
                        f"Your account remains active for viva and final formalities until "
                        f"{expiry_date.strftime('%d %b %Y')}, after which it will be automatically removed for data security."
                    ),
                )
            )
        else:
            prof.semester += 1
            prof.year = min(5, max(1, (prof.semester + 1) // 2))
            incremented_count += 1

            db.add(
                Notification(
                    student_id=user.id,
                    document_id=None,
                    title=f"Promoted to Semester {prof.semester}",
                    message=(
                        f"Your academic profile has been updated to Year {prof.year}, "
                        f"Semester {prof.semester}."
                    ),
                )
            )

    db.commit()

    return IncrementSemesterResponse(
        message=(
            f"Promoted {incremented_count} student(s), moved {graduated_buffer_count} final-semester "
            f"student(s) to 6-month buffer, held back {excluded_count} student(s)."
        ),
        incremented_count=incremented_count,
        graduated_buffer_count=graduated_buffer_count,
        excluded_count=excluded_count,
        purged_expired_count=purged_count,
    )
