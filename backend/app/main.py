"""
FastAPI Application Entry Point
Initializes FastAPI, mounts routers, configures CORS, and provisions database tables.
"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.config import settings
from app.database import engine, Base
import app.models  # Ensures all models are registered with Base.metadata
from app.routers import (
    auth_router,
    documents_router,
    notices_router,
    resources_router,
    chat_router,
    admin_router,
)

# 1. Create database tables on application startup
Base.metadata.create_all(bind=engine)

def _run_migrations():
    """Idempotently add missing columns for existing deployments."""
    from sqlalchemy import text
    dialect = engine.dialect.name
    byte_type = "BYTEA" if dialect == "postgresql" else "BLOB"
    migrations = [
        ("documents", "raw_text", "TEXT"),
        ("documents", "file_data", byte_type),
        ("users", "graduated_at", "TIMESTAMP"),
        ("users", "access_expires_at", "TIMESTAMP"),
        ("student_profiles", "is_graduated", "BOOLEAN DEFAULT FALSE"),
    ]
    for table, col, col_type in migrations:
        stmt = f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {col_type}"
        try:
            with engine.begin() as conn:
                conn.execute(text(stmt))
        except Exception:
            if dialect == "sqlite":
                try:
                    with engine.begin() as conn:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                except Exception as exc:
                    print(f"[INFO] Migration {table}.{col} skipped (likely exists): {exc}")
            else:
                raise
    print("[OK] Migrations ensured for documents, users, and student_profiles.")

try:
    _run_migrations()
except Exception as e:
    print(f"[WARNING] Migration error: {e}")

def init_production_db():
    """
    Cleans up initial mock data and provisions the official IIPS DAVV Master Admin.
    """
    from app.database import SessionLocal
    from app.models.user import User, StudentProfile, FacultyProfile
    from app.models.document import Document, NoticeMetadata, AcademicResource
    from app.models.notification import Notification
    from app.services.auth_service import get_password_hash

    db = SessionLocal()
    try:
        # 1. Clean up mock/test documents and notices
        mock_keywords = ["Sports", "Operating Systems", "TCS", "Attendance"]
        for kw in mock_keywords:
            mock_docs = db.query(Document).filter(Document.title.ilike(f"%{kw}%")).all()
            for doc in mock_docs:
                db.query(Notification).filter(Notification.document_id == doc.id).delete(synchronize_session=False)
                db.query(NoticeMetadata).filter(NoticeMetadata.document_id == doc.id).delete(synchronize_session=False)
                db.query(AcademicResource).filter(AcademicResource.document_id == doc.id).delete(synchronize_session=False)
                if doc.file_path and os.path.exists(doc.file_path):
                    try:
                        os.remove(doc.file_path)
                    except Exception:
                        pass
                db.delete(doc)

        # 2. Clean up sample dummy users
        mock_emails = ["faculty@college.edu", "student@college.edu", "me_student@college.edu"]
        mock_users = db.query(User).filter(User.email.in_(mock_emails)).all()
        for u in mock_users:
            db.query(StudentProfile).filter(StudentProfile.user_id == u.id).delete(synchronize_session=False)
            db.query(FacultyProfile).filter(FacultyProfile.user_id == u.id).delete(synchronize_session=False)
            db.delete(u)

        # 3. Create or upgrade demo admin & faculty accounts
        demo_accounts = [
            ("admin@iips.ac.in", "admin123", "IIPS Administrator", "admin", "IIPS-ADM-02", "Director"),
            ("faculty@iips.ac.in", "faculty123", "Prof. Sharma", "faculty", "FAC-01", "Professor"),
            ("admin@iips.davv.ac.in", "Admin@IIPS2026", "IIPS DAVV Administrator", "admin", "IIPS-ADM-01", "Director / Chief Coordinator"),
        ]
        for email, pwd, name, role, emp_id, desig in demo_accounts:
            existing = db.query(User).filter(User.email == email).first()
            if not existing:
                u = User(
                    email=email,
                    hashed_password=get_password_hash(pwd),
                    full_name=name,
                    role=role,
                    is_active=True
                )
                db.add(u)
                db.flush()
                prof = FacultyProfile(
                    user_id=u.id,
                    employee_id=emp_id,
                    department="Academic & Examination Affairs",
                    designation=desig
                )
                db.add(prof)
                print(f"[OK] Account created: {email}")
            elif existing.role != role:
                existing.role = role
                print(f"[OK] Upgraded role for {email} -> {role}")

        # 3b. Purge graduated student accounts whose 6-month buffer has expired
        from app.services.auth_service import purge_expired_graduated_users
        purged = purge_expired_graduated_users(db)
        if purged > 0:
            print(f"[OK] Purged {purged} expired graduated student account(s).")

        # 4. Fix any notice_metadata in DB that was incorrectly locked to IT or single year
        all_metadata = db.query(NoticeMetadata).all()
        for meta in all_metadata:
            doc = db.query(Document).filter(Document.id == meta.document_id).first()
            if doc:
                # Rules and circulars MUST be open to all
                if doc.category in ["rule", "circular"]:
                    meta.eligible_branches = ["ALL"]
                    meta.eligible_years = [1, 2, 3, 4, 5]
                # Fix accidental IT substring false-positives
                elif meta.eligible_branches == ["IT"]:
                    meta.eligible_branches = ["ALL"]
                    meta.eligible_years = [1, 2, 3, 4, 5]
                # If years was accidentally single year [1]
                elif meta.eligible_years == [1] and doc.category != "academic_resource":
                    meta.eligible_years = [1, 2, 3, 4, 5]
        db.flush()

        # 5. Ensure any uploaded notice/rule document has NoticeMetadata and is visible to students
        pending_docs = db.query(Document).filter(
            Document.category.in_(["notice", "rule", "circular"]),
            Document.notice_metadata == None
        ).all()
        for p_doc in pending_docs:
            summary_text = f"Official Notification: {p_doc.title}. Please review the official PDF for complete details and guidelines."
            meta = NoticeMetadata(
                document_id=p_doc.id,
                title=p_doc.title,
                summary=summary_text,
                action_required="Check dates, timings, and instructions in the attached document.",
                deadline=None,
                eligible_branches=["ALL"],
                eligible_years=[1, 2, 3, 4, 5],
                min_cgpa=0.0,
                contact_info="examination@iips.davv.ac.in",
                is_urgent=True
            )
            db.add(meta)
            db.flush()

            # Create notification for all students
            all_students = db.query(StudentProfile).all()
            for st in all_students:
                existing_notif = db.query(Notification).filter(
                    Notification.document_id == p_doc.id,
                    Notification.student_id == st.user_id
                ).first()
                if not existing_notif:
                    db.add(Notification(
                        student_id=st.user_id,
                        document_id=p_doc.id,
                        title=f"Official Notice: {p_doc.title}",
                        message=summary_text
                    ))

        # 5. Migrate any still-available legacy local PDFs into persistent DB storage.
        # This preserves old uploads during the first deployment of the storage fix.
        for d in db.query(Document).all():
            if not d.file_data and d.file_path and os.path.isfile(d.file_path):
                try:
                    with open(d.file_path, "rb") as pdf_file:
                        d.file_data = pdf_file.read()
                    print(f"[OK] Migrated PDF bytes into database: {d.title}")
                except Exception as ex:
                    print(f"[WARNING] Could not migrate PDF bytes for {d.title}: {ex}")

            if not d.raw_text:
                try:
                    from app.services.pdf_processor import extract_text_from_pdf_bytes, extract_text_from_pdf
                    extracted = ""
                    if d.file_data:
                        extracted = extract_text_from_pdf_bytes(bytes(d.file_data))
                    elif d.file_path and os.path.isfile(d.file_path):
                        extracted = extract_text_from_pdf(d.file_path)
                    if extracted:
                        d.raw_text = extracted
                        print(f"[OK] Backfilled raw_text for: {d.title}")
                except Exception as ex:
                    print(f"[WARNING] Could not backfill text for {d.title}: {ex}")

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[WARNING] Database initialization note: {e}")
    finally:
        db.close()

# Run initialization
try:
    init_production_db()
except Exception as e:
    print(f"[WARNING] Startup init deferred: {e}")

# Ensure upload and vector directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(os.path.join(settings.UPLOAD_DIR, "notices"), exist_ok=True)
os.makedirs(os.path.join(settings.UPLOAD_DIR, "resources"), exist_ok=True)
os.makedirs(settings.VECTOR_STORE_DIR, exist_ok=True)

# 2. Initialize FastAPI
app = FastAPI(
    title=settings.PROJECT_NAME,
    description="""
    ## AI-Powered College Information & Notice Assistant API
    
    A comprehensive backend platform featuring:
    * **Role-Based Authentication** for Students and Faculty.
    * **PDF Document Processing** with automated metadata extraction powered by Google Gemini.
    * **Personalized Notice Feeds** matching student branches, years, and CGPA.
    * **Academic Resources Catalog** for syllabi and previous-year question papers.
    * **RAG-Powered AI Chatbot** answering questions grounded strictly in official college documents.
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# 3. Configure CORS (Cross-Origin Resource Sharing)
# Allows the Flutter mobile app, web browsers, and local emulators to communicate freely
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 4. Mount Uploads and Static files
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# 5. Register API Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(documents_router, prefix=settings.API_V1_STR)
app.include_router(notices_router, prefix=settings.API_V1_STR)
app.include_router(resources_router, prefix=settings.API_V1_STR)
app.include_router(chat_router, prefix=settings.API_V1_STR)
app.include_router(admin_router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
@app.get("/app", include_in_schema=False)
def serve_mobile_app():
    """Serves the responsive mobile app interface for testing with no-cache headers."""
    index_file = os.path.join(static_dir, "index.html")
    if os.path.exists(index_file):
        response = FileResponse(index_file)
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response
    return {
        "status": "online",
        "project": settings.PROJECT_NAME,
        "docs_url": "/docs",
        "api_v1": settings.API_V1_STR,
    }


@app.get("/health", tags=["Health Check"])
def health_check():
    """Root health check endpoint."""
    return {
        "status": "online",
        "project": settings.PROJECT_NAME,
        "docs_url": "/docs",
        "api_v1": settings.API_V1_STR,
    }
