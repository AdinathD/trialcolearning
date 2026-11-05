import datetime
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database.session import get_db
from app.models.models import Classroom, Exam, Question, ExamAttempt, AnswerSubmission, User
from app.schemas.schemas import ExamCreate, ExamOut, ExamGenerateRequest, ExamSubmitRequest, ExamAttemptOut
from app.ai.llm import (
    analyze_submission_mastery_ai,
    evaluate_subjective_answer_ai,
    generate_exam_ai,
    normalize_topic_mastery_payload,
)
from app.utils.code_evaluator import execute_code_safely, get_mock_test_cases
from app.api import deps
from app.api.ws import manager
import os
import uuid
from fastapi import UploadFile, File, Form
from app.core.config import settings

router = APIRouter(prefix="/exams", tags=["exams"])

def _validate_classroom_access(classroom_id: Optional[int], db: Session, current_user: User) -> None:
    if classroom_id is None:
        return
    classroom = db.query(Classroom).filter(Classroom.id == classroom_id).first()
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found")
    if current_user.role != "Admin" and classroom.teacher_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only use your own classrooms")

async def broadcast_score_update(exam_id: int, user_name: str, score: float, max_marks: float):
    await manager.broadcast_to_exam(exam_id, {
        "type": "score_update",
        "user_name": user_name,
        "score": score,
        "max_marks": max_marks
    })

@router.post("/generate", response_model=ExamOut)
def generate_exam(
    req: ExamGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher)
):
    try:
        _validate_classroom_access(req.classroom_id, db, current_user)
        # Call LLM logic
        ai_data = generate_exam_ai(req)
        
        # Create exam in DB
        db_exam = Exam(
            title=ai_data.get("title", f"AI Generated: {req.topic}"),
            description=ai_data.get("description", "No description provided."),
            subject=req.subject,
            topic=req.topic,
            difficulty=req.difficulty,
            duration=req.duration,
            max_marks=0.0,  # calculated later
            created_by_id=current_user.id,
            classroom_id=req.classroom_id,
            status="Active",
            due_date=req.due_date
        )
        db.add(db_exam)
        db.commit()
        db.refresh(db_exam)
        
        total_marks = 0.0
        # Add generated questions
        for q in ai_data.get("questions", []):
            marks_val = float(q.get("marks", 5.0))
            total_marks += marks_val
            
            db_question = Question(
                exam_id=db_exam.id,
                text=q.get("text", ""),
                type=q.get("type", "MCQ"),
                options=q.get("options"),
                correct_answer=str(q.get("correct_answer", "")),
                explanation=q.get("explanation", ""),
                difficulty=q.get("difficulty", req.difficulty),
                topic=q.get("topic", req.topic),
                tags=q.get("tags", []),
                marks=marks_val,
                bloom_level=q.get("bloom_level", "Understand"),
                is_ai_generated=True
            )
            db.add(db_question)
            
        db_exam.max_marks = total_marks
        db.commit()
        db.refresh(db_exam)
        
        return db_exam
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate exam: {str(e)}"
        )

@router.post("/create", response_model=ExamOut)
def create_exam(
    exam_in: ExamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher)
):
    _validate_classroom_access(exam_in.classroom_id, db, current_user)
    db_exam = Exam(
        title=exam_in.title,
        description=exam_in.description,
        subject=exam_in.subject,
        topic=exam_in.topic,
        difficulty=exam_in.difficulty,
        duration=exam_in.duration,
        max_marks=exam_in.max_marks,
        negative_marking=exam_in.negative_marking,
        shuffle_questions=exam_in.shuffle_questions,
        shuffle_options=exam_in.shuffle_options,
        status=exam_in.status,
        scheduled_at=exam_in.scheduled_at,
        due_date=exam_in.due_date,
        classroom_id=exam_in.classroom_id,
        created_by_id=current_user.id
    )
    db.add(db_exam)
    db.commit()
    db.refresh(db_exam)
    
    if exam_in.questions:
        total_marks = 0.0
        for q in exam_in.questions:
            total_marks += q.marks
            db_q = Question(
                exam_id=db_exam.id,
                text=q.text,
                type=q.type,
                options=q.options,
                correct_answer=q.correct_answer,
                explanation=q.explanation,
                difficulty=q.difficulty,
                topic=q.topic,
                tags=q.tags,
                marks=q.marks,
                bloom_level=q.bloom_level,
                is_ai_generated=q.is_ai_generated
            )
            db.add(db_q)
        db_exam.max_marks = total_marks
        db.commit()
        db.refresh(db_exam)
        
    return db_exam

@router.get("", response_model=List[ExamOut])
def list_exams(
    subject: Optional[str] = None,
    topic: Optional[str] = None,
    difficulty: Optional[str] = None,
    classroom_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    query = db.query(Exam)
    if subject:
        query = query.filter(Exam.subject == subject)
    if topic:
        query = query.filter(Exam.topic == topic)
    if difficulty:
        query = query.filter(Exam.difficulty == difficulty)

    if classroom_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == classroom_id).first()
        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found")
        if current_user.role == "Student" and current_user not in classroom.students:
            raise HTTPException(status_code=403, detail="You are not enrolled in this classroom")
        if current_user.role == "Teacher" and classroom.teacher_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only view your own classrooms")
        query = query.filter(Exam.classroom_id == classroom_id)
    
    # Hide drafts for Students
    if current_user.role == "Student":
        query = query.filter(Exam.status.in_(["Active", "Completed"]))
        
    return query.order_by(Exam.created_at.desc()).all()

@router.get("/{id}", response_model=ExamOut)
def get_exam(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    exam = db.query(Exam).filter(Exam.id == id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")
    return exam

@router.post("/{id}/attempt", response_model=ExamAttemptOut)
def start_exam_attempt(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    exam = db.query(Exam).filter(Exam.id == id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")
        
    # Check if there is already an in-progress attempt for this user
    active_attempt = db.query(ExamAttempt).filter(
        ExamAttempt.exam_id == id,
        ExamAttempt.user_id == current_user.id,
        ExamAttempt.status == "InProgress"
    ).first()
    
    if active_attempt:
        return active_attempt
        
    db_attempt = ExamAttempt(
        exam_id=id,
        user_id=current_user.id,
        started_at=datetime.datetime.utcnow(),
        status="InProgress"
    )
    db.add(db_attempt)
    db.commit()
    db.refresh(db_attempt)
    return db_attempt

@router.get("/attempts/{attempt_id}", response_model=ExamAttemptOut)
def get_exam_attempt(
    attempt_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    attempt = db.query(ExamAttempt).filter(ExamAttempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    # Students can only view their own attempts; Teachers/Admins can view all
    if current_user.role == "Student" and attempt.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to view this attempt")
    attempt.topic_mastery = normalize_topic_mastery_payload(attempt.topic_mastery)
    return attempt

@router.post("/attempts/{attempt_id}/upload-submission", response_model=ExamAttemptOut)
async def upload_submission_file(
    attempt_id: int,
    file: UploadFile = File(...),
    notes: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    Student Phase: Upload submission document (PDF/DOCX/TXT) for an assessment attempt.
    """
    attempt = db.query(ExamAttempt).filter(
        ExamAttempt.id == attempt_id,
        ExamAttempt.user_id == current_user.id
    ).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
        
    original_filename = file.filename or "submission"
    file_ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else ""
    if file_ext not in ["pdf", "docx", "txt"]:
        raise HTTPException(status_code=400, detail="Invalid format. Supported: PDF, DOCX, TXT")
        
    safe_name = f"sub_{attempt_id}_{uuid.uuid4().hex}.{file_ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, safe_name)
    with open(file_path, "wb") as buffer:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="The submission file is empty")
        buffer.write(content)
        
    attempt.attachment_filename = original_filename
    attempt.attachment_path = file_path
    if notes:
        attempt.submission_notes = notes
    attempt.submitted_at = datetime.datetime.utcnow()
    attempt.status = "Submitted"
    db.commit()
    db.refresh(attempt)
    return attempt

@router.post("/attempts/{attempt_id}/evaluate", response_model=ExamAttemptOut)
def evaluate_submission_faculty(
    attempt_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher)
):
    """
    Faculty Phase & AI Evaluation Engine: Trigger automated evaluation agent
    to quantify topic mastery, compute concept understanding %, and produce diagnostic feedback.
    """
    attempt = db.query(ExamAttempt).filter(ExamAttempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    exam = db.query(Exam).filter(Exam.id == attempt.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Associated exam not found")
    if current_user.role != "Admin" and exam.created_by_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only evaluate submissions for your own exams")
        
    questions = {q.id: q for q in exam.questions}
    answers = db.query(AnswerSubmission).filter(AnswerSubmission.attempt_id == attempt.id).all()
    ans_map = {a.question_id: a for a in answers}
    
    submission_items = []
    total_score = 0.0
    for q_id, q in questions.items():
        user_ans = ans_map.get(q_id)
        score_earned = user_ans.score if (user_ans and user_ans.score is not None) else 0.0
        is_corr = user_ans.is_correct if (user_ans and user_ans.is_correct is not None) else False
        submitted_txt = user_ans.submitted_answer if user_ans else ""
        
        # If not yet scored and subjective/theory, evaluate now
        if user_ans and user_ans.score is None and q.type == "Theory":
            eval_res = evaluate_subjective_answer_ai(q.text, q.correct_answer, submitted_txt)
            is_corr = eval_res.get("is_correct", False)
            score_earned = q.marks * eval_res.get("score", 0.0)
            user_ans.score = score_earned
            user_ans.is_correct = is_corr
            user_ans.ai_feedback = eval_res.get("feedback", "")
            db.commit()

        total_score += score_earned
        submission_items.append({
            "question_id": q_id,
            "topic": q.topic,
            "marks": q.marks,
            "score_earned": score_earned,
            "is_correct": is_corr,
            "key_missing_terms": eval_res.get("key_missing_terms", []) if q.type == "Theory" else [],
            "submitted_answer": submitted_txt,
            "bloom_level": q.bloom_level,
            "feedback": user_ans.ai_feedback if user_ans else None
        })
        
    # Run evaluation agent
    ai_analysis = analyze_submission_mastery_ai(
        subject=exam.subject,
        exam_title=exam.title,
        submission_data=submission_items,
        overall_score=total_score,
        max_marks=exam.max_marks
    )
    
    attempt.score = total_score
    attempt.concept_understanding_pct = ai_analysis.get("concept_understanding_pct", 0.0)
    attempt.topic_mastery = normalize_topic_mastery_payload(ai_analysis.get("topic_mastery", {}))
    attempt.diagnostic_feedback = {
        "summary_verdict": ai_analysis.get("summary_verdict", ""),
        "learning_gaps": ai_analysis.get("learning_gaps", []),
        "targeted_feedback": ai_analysis.get("targeted_feedback", ""),
        "evaluation_status": ai_analysis.get("evaluation_metadata"),
    }
    attempt.evaluation_metadata = {
        "answer_evaluations": [
            {"question_id": q_id, "source": "ai_or_fallback"}
            for q_id, question in questions.items()
            if question.type == "Theory" and ans_map.get(q_id)
        ],
        "mastery_analysis": ai_analysis.get("evaluation_metadata"),
    }
    attempt.feedback = ai_analysis.get("targeted_feedback", "Automated evaluation completed by faculty agent.")
    attempt.status = "Evaluated"
    
    db.commit()
    db.refresh(attempt)
    return attempt

@router.post("/attempts/{attempt_id}/submit", response_model=ExamAttemptOut)
def submit_exam_attempt(
    attempt_id: int,
    submission: ExamSubmitRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    attempt = db.query(ExamAttempt).filter(
        ExamAttempt.id == attempt_id,
        ExamAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    if attempt.status == "Completed":
        raise HTTPException(status_code=400, detail="Attempt has already been submitted")
        
    exam = db.query(Exam).filter(Exam.id == attempt.exam_id).first()
    questions = {q.id: q for q in exam.questions}
    
    total_score = 0.0
    evaluation_breakdown = {}
    
    # Process each answer submission
    answers_map = {ans.question_id: ans.submitted_answer for ans in submission.answers}
    
    for q_id, q in questions.items():
        sub_ans = answers_map.get(q_id, "")
        is_correct = False
        score_earned = 0.0
        ai_feedback = None
        
        # MCQs and True/False grading (case-insensitive exact match)
        if q.type in ["MCQ", "TrueFalse"]:
            is_correct = (sub_ans.strip().upper() == q.correct_answer.strip().upper())
            if is_correct:
                score_earned = q.marks
            else:
                score_earned = -exam.negative_marking
                
        # Fill in the Blanks grading (case-insensitive strip match)
        elif q.type == "FillInBlank":
            is_correct = (sub_ans.strip().lower() == q.correct_answer.strip().lower())
            score_earned = q.marks if is_correct else 0.0
            
        # Coding question auto grading
        elif q.type == "Coding":
            test_cases = get_mock_test_cases(q.topic)
            eval_res = execute_code_safely(sub_ans, "find_sum_pairs", test_cases)
            is_correct = eval_res["success"] and eval_res["score"] >= 0.7
            score_earned = q.marks * eval_res["score"]
            ai_feedback = (
                f"Execution status: {'Success' if eval_res['success'] else 'Failed'}. "
                f"Test cases passed: {int(eval_res['score'] * len(test_cases))}/{len(test_cases)}. "
                f"Compiler Output: {eval_res['output']}"
            )
            
        # Theory/Subjective evaluation (requires AI assessment)
        elif q.type == "Theory":
            eval_res = evaluate_subjective_answer_ai(q.text, q.correct_answer, sub_ans)
            is_correct = eval_res.get("is_correct", False)
            score_earned = q.marks * eval_res.get("score", 0.0)
            missing = ", ".join(eval_res.get("key_missing_terms", []))
            missing_str = f" Key terms missed: {missing}." if missing else ""
            ai_feedback = f"{eval_res.get('feedback', '')}{missing_str}"
            
        total_score += score_earned
        
        # Record response
        db_sub = AnswerSubmission(
            attempt_id=attempt.id,
            question_id=q_id,
            submitted_answer=sub_ans,
            is_correct=is_correct,
            score=score_earned,
            ai_feedback=ai_feedback,
            evaluated_at=datetime.datetime.utcnow()
        )
        db.add(db_sub)
        
        evaluation_breakdown[str(q_id)] = {
            "type": q.type,
            "max_marks": q.marks,
            "score": score_earned,
            "is_correct": is_correct,
            "key_missing_terms": eval_res.get("key_missing_terms", []) if q.type == "Theory" else [],
            "feedback": ai_feedback
        }

    # Finalize attempt score & submission notes
    attempt.submitted_at = datetime.datetime.utcnow()
    attempt.status = "Completed"
    attempt.score = max(0.0, total_score)  # avoid negative overall exam score
    if submission.submission_notes:
        attempt.submission_notes = submission.submission_notes
    attempt.evaluation_report = {
        "total_marks": exam.max_marks,
        "score_obtained": attempt.score,
        "breakdown": evaluation_breakdown,
    }
    
    # Run Automated AI Evaluation Engine: topic mastery & concept understanding analysis
    submission_items = []
    for q_id, q in questions.items():
        ev = evaluation_breakdown.get(str(q_id), {})
        submission_items.append({
            "question_id": q_id,
            "topic": q.topic,
            "marks": q.marks,
            "score_earned": ev.get("score", 0.0),
            "is_correct": ev.get("is_correct", False),
            "key_missing_terms": ev.get("key_missing_terms", []),
            "submitted_answer": answers_map.get(q_id, ""),
            "bloom_level": q.bloom_level,
            "feedback": ev.get("feedback")
        })

    ai_analysis = analyze_submission_mastery_ai(
        subject=exam.subject,
        exam_title=exam.title,
        submission_data=submission_items,
        overall_score=attempt.score,
        max_marks=exam.max_marks
    )

    attempt.concept_understanding_pct = ai_analysis.get("concept_understanding_pct", 0.0)
    attempt.topic_mastery = normalize_topic_mastery_payload(ai_analysis.get("topic_mastery", {}))
    attempt.diagnostic_feedback = {
        "summary_verdict": ai_analysis.get("summary_verdict", ""),
        "learning_gaps": ai_analysis.get("learning_gaps", []),
        "targeted_feedback": ai_analysis.get("targeted_feedback", ""),
        "evaluation_status": ai_analysis.get("evaluation_metadata"),
    }
    attempt.evaluation_metadata = {
        "answer_evaluations": [
            {
                "question_id": question_id,
                "source": "deterministic_grading" if details["type"] != "Theory" else "ai_or_fallback",
            }
            for question_id, details in evaluation_breakdown.items()
        ],
        "mastery_analysis": ai_analysis.get("evaluation_metadata"),
    }
    attempt.evaluation_report["evaluation_metadata"] = attempt.evaluation_metadata
    attempt.feedback = ai_analysis.get("targeted_feedback", "Evaluation complete.")
        
    db.commit()
    db.refresh(attempt)
    
    # Trigger Live WebSocket Broadcast
    background_tasks.add_task(broadcast_score_update, exam.id, current_user.full_name, attempt.score, exam.max_marks)
    
    return attempt
