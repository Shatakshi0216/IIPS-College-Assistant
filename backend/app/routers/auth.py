"""
==============================================================================
FILE: backend/app/routers/auth.py
PURPOSE: Authentication Endpoints (Router).
         Exposes REST API routes for User Registration, Login, and Profile Retrieval.
==============================================================================
ENDPOINTS IN THIS ROUTER:
1. POST /api/v1/auth/register    ➔ Create new Student or Faculty account.
2. POST /api/v1/auth/login       ➔ Login for Swagger UI (OAuth2 form-data).
3. POST /api/v1/auth/login-json  ➔ Login for Flutter Mobile App (JSON body).
4. GET  /api/v1/auth/me          ➔ Get current logged-in user profile (Protected).
==============================================================================
"""

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User, StudentProfile, FacultyProfile
from app.schemas.user import UserRegister, UserLogin, UserResponse, Token
from app.services.auth_service import (
    verify_password,
    get_password_hash,
    create_access_token,
    get_current_user,
    delete_user_account,
)

# Prefix all routes with /auth
router = APIRouter(prefix="/auth", tags=["Authentication"])


# ==============================================================================
# 1. USER REGISTRATION
# ==============================================================================

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new Student user"
)
def register(user_in: UserRegister, db: Session = Depends(get_db)):
    # Public registration is restricted to students.
    # Faculty and admin accounts must be provisioned separately.

    if not user_in.student_profile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student profile information is required."
        )

    normalized_email = user_in.email.strip().lower()
    existing_user = db.query(User).filter(
        func.lower(User.email) == normalized_email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists."
        )

    profile_data = user_in.student_profile
    roll_num = (profile_data.roll_number or "").strip().upper()
    if not roll_num:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Roll number is mandatory."
        )

    existing_roll = db.query(StudentProfile).filter(
        func.upper(StudentProfile.roll_number) == roll_num
    ).first()
    if existing_roll:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A student account with this roll number already exists."
        )

    new_user = User(
        email=normalized_email,
        hashed_password=get_password_hash(user_in.password),
        full_name=user_in.full_name.strip(),
        role="student",
    )

    db.add(new_user)
    db.flush()

    student_profile = StudentProfile(
        user_id=new_user.id,
        roll_number=roll_num,
        branch=profile_data.branch.strip().upper(),
        year=profile_data.year,
        semester=profile_data.semester,
        section=profile_data.section,
        cgpa=profile_data.cgpa,
    )

    db.add(student_profile)
    db.commit()
    db.refresh(new_user)

    return new_user


def _authenticate_user(email: str, password: str, db: Session) -> dict:
    """Shared authentication helper enforcing 6-month graduation buffer destruction."""
    normalized_email = email.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == normalized_email).first()

    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    if user.access_expires_at is not None and user.access_expires_at <= datetime.utcnow():
        delete_user_account(db, user)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your 6-month post-graduation access buffer has expired. Your account has been automatically removed for data security.",
        )

    access_token = create_access_token(data={"sub": str(user.id), "role": user.role})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": user.role,
        "full_name": user.full_name,
        "user_id": user.id,
    }


# ==============================================================================
# 2. LOGIN (FOR SWAGGER UI - Form Data)
# ==============================================================================

@router.post(
    "/login",
    response_model=Token,
    summary="Login for Swagger UI (Form Data)"
)
def login_for_swagger(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """
    Standard OAuth2 password flow login endpoint.
    Used by Swagger UI's green 'Authorize' button.
    Expects form fields: username (email) and password.
    """
    return _authenticate_user(form_data.username, form_data.password, db)


# ==============================================================================
# 3. LOGIN (FOR FLUTTER MOBILE APP - JSON Body)
# ==============================================================================

@router.post(
    "/login-json",
    response_model=Token,
    summary="Login for Mobile App (JSON Body)"
)
def login_with_json(
    credentials: UserLogin,
    db: Session = Depends(get_db)
):
    """
    Standard JSON login endpoint for the Flutter mobile application.
    Expects JSON: { "email": "student@college.edu", "password": "..." }
    """
    return _authenticate_user(credentials.email, credentials.password, db)


# ==============================================================================
# 4. CURRENT LOGGED-IN USER PROFILE (PROTECTED ROUTE)
# ==============================================================================

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get profile of currently logged-in user"
)
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    """
    Protected route: requires 'Authorization: Bearer <token>' header.
    Returns the user's account details and full academic/faculty profile.
    """
    return current_user
