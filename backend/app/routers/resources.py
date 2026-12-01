"""
Academic Resources Router
Allows students to browse college-provided academic resources
(syllabi, previous-year question papers, lecture notes) filtered by
Branch -> Year/Semester -> Subject -> Resource Type.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import Document, AcademicResource
from app.models.user import User
from app.services.auth_service import get_current_user
from app.schemas.document import DocumentResponse

router = APIRouter(prefix="/resources", tags=["Academic Resources"])


def _branch_aliases(branch: str) -> List[str]:
    b = branch.strip().upper()
    aliases = {b, "ALL"}
    if b == "M.TECH (IT)":
        aliases.update(["M.TECH", "IT"])
    elif b == "M.TECH (CS)":
        aliases.update(["M.TECH", "CS", "CSE"])
    elif b == "IT":
        aliases.update(["M.TECH (IT)"])
    elif b in ("CS", "CSE"):
        aliases.update(["M.TECH (CS)", "CSE", "CS"])
    return list(aliases)


@router.get("", response_model=List[DocumentResponse])
def get_academic_resources(
    branch: Optional[str] = Query(None, description="e.g. CSE, IT, ECE"),
    year: Optional[int] = Query(None, description="e.g. 1 to 5"),
    semester: Optional[int] = Query(None, description="e.g. 1 to 10"),
    subject_name: Optional[str] = Query(None, description="Filter by subject name"),
    resource_type: Optional[str] = Query(None, description="syllabus, question_paper, notes"),
    exam_year: Optional[int] = Query(None, description="e.g. 2023, 2024"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Search and filter academic resources hierarchically:
    Branch -> Year -> Semester -> Subject -> Type.
    Students can browse all resources for their branch (defaults to their semester
    but the app can pass specific semester filters).
    """
    query = (
        db.query(Document)
        .join(AcademicResource, Document.id == AcademicResource.document_id)
    )

    if current_user.role == "student":
        profile = current_user.student_profile
        if profile is None:
            raise HTTPException(status_code=403, detail="Student academic profile is required")
        query = query.filter(AcademicResource.branch.in_(_branch_aliases(profile.branch)))
        if semester and semester > 0:
            query = query.filter(AcademicResource.semester == semester)
        if year and year > 0:
            query = query.filter(AcademicResource.year == year)
    else:
        if branch and branch.upper() != "ALL":
            query = query.filter(AcademicResource.branch.in_(_branch_aliases(branch)))
        if year and year > 0:
            query = query.filter(AcademicResource.year == year)
        if semester and semester > 0:
            query = query.filter(AcademicResource.semester == semester)

    if resource_type and resource_type.upper() != "ALL":
        query = query.filter(AcademicResource.resource_type == resource_type.lower())

    if exam_year:
        query = query.filter(AcademicResource.exam_year == exam_year)

    if subject_name and subject_name.strip() and subject_name.strip().upper() != "ALL":
        query = query.filter(
            func.lower(func.trim(AcademicResource.subject_name)) == subject_name.strip().lower()
        )

    return query.order_by(Document.created_at.desc()).all()


@router.get("/subjects")
def get_unique_subjects(
    branch: Optional[str] = None,
    semester: Optional[int] = None,
    resource_type: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns sorted unique subjects visible to the authenticated user (case-insensitive dedup)."""
    query = db.query(AcademicResource.subject_name)
    if current_user.role == "student":
        profile = current_user.student_profile
        if profile is None:
            raise HTTPException(status_code=403, detail="Student academic profile is required")
        query = query.filter(AcademicResource.branch.in_(_branch_aliases(profile.branch)))
        if semester and semester > 0:
            query = query.filter(AcademicResource.semester == semester)
    else:
        if branch and branch.upper() != "ALL":
            query = query.filter(AcademicResource.branch.in_(_branch_aliases(branch)))
        if semester and semester > 0:
            query = query.filter(AcademicResource.semester == semester)

    if resource_type and resource_type.upper() != "ALL":
        query = query.filter(AcademicResource.resource_type == resource_type.lower())

    results = query.all()
    seen = {}
    for (raw_subj,) in results:
        if not raw_subj:
            continue
        cleaned = raw_subj.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        # Prefer uppercase/Title-cased version if multiple casings exist (e.g. "DBMS" over "dbms")
        if key not in seen or (cleaned.isupper() and not seen[key].isupper()):
            seen[key] = cleaned
    return sorted(seen.values(), key=lambda s: s.lower())
