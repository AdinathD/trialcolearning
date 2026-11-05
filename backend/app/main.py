import uvicorn
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import traceback

from app.core.config import settings
from app.database.session import engine, Base, get_db
from app.models.models import User
from app.core import security
from app.api import auth, exams, analytics, assignments, rag, subscriptions, study_plans, classrooms, ws

# Initialize database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Full-stack AI platform to generate exams, manage attempts, score code, and evaluate subjective answers.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

@app.exception_handler(Exception)
async def debug_exception_handler(request: Request, exc: Exception):
    print("=" * 80)
    print(f"Exception during request: {request.method} {request.url}")
    traceback.print_exc()
    print("=" * 80)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal Server Error: {str(exc)}", "traceback": traceback.format_exc()}
    )

# CORS configuration
# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://exam-forge-u2we.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup Seeding and Schema Self-Healing
@app.on_event("startup")
def seed_database():
    db = next(get_db())
    try:
        # Check and apply missing columns automatically (handles MySQL / Postgres / SQLite)
        from sqlalchemy import text, inspect
        inspector = inspect(engine)

        # Add subject support to classrooms created by older versions.
        classroom_cols = [c["name"] for c in inspector.get_columns("classrooms")]
        if "subject" not in classroom_cols:
            db.execute(text(
                "ALTER TABLE classrooms ADD COLUMN subject VARCHAR(255) "
                "NOT NULL DEFAULT 'General'"
            ))
            db.commit()
        
        # 1. Check exams table columns
        exam_cols = [c["name"] for c in inspector.get_columns("exams")]
        if "due_date" not in exam_cols:
            db.execute(text("ALTER TABLE exams ADD COLUMN due_date DATETIME NULL"))
            db.commit()

        # 2. Check exam_attempts table columns
        attempt_cols = [c["name"] for c in inspector.get_columns("exam_attempts")]
        col_definitions = {
            "submission_notes": "TEXT NULL",
            "attachment_filename": "VARCHAR(255) NULL",
            "attachment_path": "VARCHAR(255) NULL",
            "topic_mastery": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
            "concept_understanding_pct": "FLOAT NULL",
            "diagnostic_feedback": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
            "evaluation_metadata": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
        }
        for col, col_type in col_definitions.items():
            if col not in attempt_cols:
                db.execute(text(f"ALTER TABLE exam_attempts ADD COLUMN {col} {col_type}"))
                db.commit()

        # Check assignment_submissions table columns
        assignment_submission_cols = [
            c["name"] for c in inspector.get_columns("assignment_submissions")
        ]
        assignment_submission_definitions = {
            "status": "VARCHAR(50) NOT NULL DEFAULT 'Evaluated'",
            "score": "FLOAT NULL",
            "concept_understanding_pct": "FLOAT NULL",
            "feedback": "TEXT NULL",
            "topic_mastery": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
            "diagnostic_feedback": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
            "evaluation_metadata": "JSON NULL" if not engine.url.drivername.startswith("sqlite") else "TEXT NULL",
        }
        for col, col_type in assignment_submission_definitions.items():
            if col not in assignment_submission_cols:
                db.execute(text(f"ALTER TABLE assignment_submissions ADD COLUMN {col} {col_type}"))
                db.commit()

        # Check if database is empty
        user_count = db.query(User).count()
        if user_count == 0:
            print("Database empty. Seeding default demo accounts...")
            
            # Create student
            student = User(
                email="student@example.com",
                hashed_password=security.get_password_hash("password123"),
                full_name="Demo Student",
                role="Student"
            )
            # Create teacher
            teacher = User(
                email="teacher@example.com",
                hashed_password=security.get_password_hash("password123"),
                full_name="Dr.A.n Teacher",
                role="Teacher"
            )
            # Create admin
            admin = User(
                email="admin@example.com",
                hashed_password=security.get_password_hash("password123"),
                full_name="Platform Administrator",
                role="Admin"
            )
            
            db.add_all([student, teacher, admin])
            db.commit()
            print("Seeding completed successfully! Accounts created:")
            print("- Student: student@example.com / password123")
            print("- Teacher: teacher@example.com / password123")
            print("- Admin: admin@example.com / password123")
    except Exception as e:
        print(f"Error seeding database: {e}")
        db.rollback()
    finally:
        db.close()

# Root endpoint
@app.get("/")
def read_root():
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "swagger_docs": "/docs",
        "redoc_url": "/redoc"
    }

# Include API Routers
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(exams.router, prefix=settings.API_V1_STR)
app.include_router(assignments.router, prefix=settings.API_V1_STR)
app.include_router(analytics.router, prefix=settings.API_V1_STR)
app.include_router(rag.router, prefix=settings.API_V1_STR)
app.include_router(subscriptions.router, prefix=settings.API_V1_STR)
app.include_router(study_plans.router, prefix=settings.API_V1_STR)
app.include_router(classrooms.router, prefix=settings.API_V1_STR)
app.include_router(ws.router)

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
