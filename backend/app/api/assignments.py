import datetime
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.llm import (
    analyze_submission_mastery_ai,
    evaluate_subjective_answer_ai,
    normalize_topic_mastery_payload,
)
from app.api import deps
from app.database.session import get_db
from app.models.models import Assignment, AssignmentSubmission, Classroom, User
from app.schemas.schemas import (
    AssignmentCreate,
    AssignmentOut,
    AssignmentSubmissionCreate,
    AssignmentSubmissionOut,
)

router = APIRouter(prefix="/assignments", tags=["assignments"])


def _evaluate_assignment_without_ai(
    reference_answer: str,
    student_answer: str,
) -> Dict[str, Any]:
    """Score an assignment answer against the teacher's reference answer."""
    reference_tokens = {
        token
        for token in re.findall(r"[a-zA-Z0-9]+", reference_answer.lower())
        if len(token) > 2
    }
    answer_tokens = {
        token
        for token in re.findall(r"[a-zA-Z0-9]+", student_answer.lower())
        if len(token) > 2
    }
    keyword_coverage = (
        len(reference_tokens & answer_tokens) / len(reference_tokens)
        if reference_tokens
        else 0.0
    )
    text_similarity = SequenceMatcher(
        None,
        reference_answer.lower().strip(),
        student_answer.lower().strip(),
    ).ratio()
    score = round((keyword_coverage * 0.6) + (text_similarity * 0.4), 2)
    score = min(1.0, max(0.0, score))
    missing_terms = sorted(reference_tokens - answer_tokens)[:8]

    return {
        "score": score,
        "is_correct": score >= 0.6,
        "feedback": (
            "AI evaluation was unavailable. This provisional assignment score uses "
            "60% reference-answer keyword coverage and 40% text similarity. "
            "Faculty review is required."
        ),
        "key_missing_terms": missing_terms,
        "evaluation_metadata": {
            "source": "assignment_deterministic_fallback",
            "provisional": True,
            "review_required": True,
            "method": "reference_keyword_coverage_and_text_similarity",
            "keyword_coverage": round(keyword_coverage, 4),
            "text_similarity": round(text_similarity, 4),
        },
    }


def _evaluate_assignment_submission(
    assignment: Assignment,
    submission: AssignmentSubmission,
) -> None:
    reference_answer = assignment.reference_answer or (
        "Use the assignment instructions and subject fundamentals as the evaluation rubric."
    )
    evaluation = evaluate_subjective_answer_ai(
        assignment.instructions,
        reference_answer,
        submission.answer_text,
    )
    evaluation_metadata = evaluation.get("evaluation_metadata") or {}
    if evaluation_metadata.get("source") == "deterministic_fallback":
        evaluation = _evaluate_assignment_without_ai(
            reference_answer,
            submission.answer_text,
        )

    score_ratio = max(0.0, min(1.0, float(evaluation.get("score", 0.0))))
    score = round(assignment.max_marks * score_ratio, 2)
    analysis = analyze_submission_mastery_ai(
        subject=assignment.subject,
        exam_title=assignment.title,
        submission_data=[{
            "question_id": assignment.id,
            "topic": assignment.topic,
            "marks": assignment.max_marks,
            "score_earned": score,
            "is_correct": bool(evaluation.get("is_correct", False)),
            "key_missing_terms": evaluation.get("key_missing_terms", []),
            "submitted_answer": submission.answer_text,
            "bloom_level": "Apply",
            "feedback": evaluation.get("feedback", ""),
        }],
        overall_score=score,
        max_marks=assignment.max_marks,
    )
    missing_terms = list(dict.fromkeys(
        str(term).strip()
        for term in evaluation.get("key_missing_terms", [])
        if str(term).strip()
    ))
    learning_gaps = analysis.get("learning_gaps", [])
    if score_ratio >= 1.0:
        learning_gaps = []
    elif missing_terms:
        gap_topic = ", ".join(missing_terms)
        learning_gaps = [
            {
                **gap,
                "topic": gap_topic,
                "gap_summary": f"Important concepts missing from the response: {gap_topic}.",
                "remediation_action": f"Review and practice these concepts: {gap_topic}.",
            }
            for gap in learning_gaps[:1]
        ]
        if not learning_gaps:
            learning_gaps = [{
                "topic": gap_topic,
                "severity": "High" if score_ratio < 0.5 else "Medium",
                "gap_summary": f"Important concepts missing from the response: {gap_topic}.",
                "remediation_action": f"Review and practice these concepts: {gap_topic}.",
            }]

    submission.status = "Evaluated"
    submission.score = score
    submission.concept_understanding_pct = analysis.get(
        "concept_understanding_pct",
        score_ratio * 100,
    )
    submission.feedback = evaluation.get(
        "feedback",
        analysis.get("targeted_feedback", ""),
    )
    submission.topic_mastery = normalize_topic_mastery_payload(
        analysis.get("topic_mastery", {})
    )
    submission.diagnostic_feedback = {
        "summary_verdict": analysis.get("summary_verdict", ""),
        "learning_gaps": learning_gaps,
        "targeted_feedback": analysis.get("targeted_feedback", ""),
        "key_missing_terms": evaluation.get("key_missing_terms", []),
        "evaluation_status": analysis.get("evaluation_metadata"),
    }
    submission.evaluation_metadata = {
        "answer_evaluation": evaluation.get("evaluation_metadata"),
        "mastery_analysis": analysis.get("evaluation_metadata"),
    }


def _public_assignment(assignment: Assignment) -> Dict[str, Any]:
    return {
        "id": assignment.id,
        "title": assignment.title,
        "instructions": assignment.instructions,
        "subject": assignment.subject,
        "topic": assignment.topic,
        "max_marks": assignment.max_marks,
        "status": assignment.status,
        "created_by_id": assignment.created_by_id,
        "classroom_id": assignment.classroom_id,
        "due_date": assignment.due_date,
        "created_at": assignment.created_at,
    }


@router.post("", response_model=AssignmentOut)
def create_assignment(
    assignment_in: AssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher),
):
    if assignment_in.status not in ["Draft", "Published"]:
        raise HTTPException(status_code=400, detail="Assignment status must be Draft or Published")
    if assignment_in.classroom_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == assignment_in.classroom_id).first()
        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found")
        if current_user.role != "Admin" and classroom.teacher_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only assign work to your own classrooms")
    assignment = Assignment(
        **assignment_in.model_dump(),
        created_by_id=current_user.id,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.get("", response_model=List[AssignmentOut])
def list_assignments(
    classroom_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    query = db.query(Assignment)
    if classroom_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == classroom_id).first()
        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found")
        if current_user.role == "Student" and current_user not in classroom.students:
            raise HTTPException(status_code=403, detail="You are not enrolled in this classroom")
        if current_user.role == "Teacher" and classroom.teacher_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only view your own classrooms")
        query = query.filter(Assignment.classroom_id == classroom_id)
    if current_user.role == "Student":
        query = query.filter(Assignment.status == "Published")
        if current_user.classrooms_enrolled:
            classroom_ids = [classroom.id for classroom in current_user.classrooms_enrolled]
            query = query.filter(
                (Assignment.classroom_id.is_(None))
                | Assignment.classroom_id.in_(classroom_ids)
            )
    elif current_user.role != "Admin":
        query = query.filter(Assignment.created_by_id == current_user.id)
    return query.order_by(Assignment.created_at.desc()).all()


@router.get("/{assignment_id:int}/submissions", response_model=List[AssignmentSubmissionOut])
def list_assignment_submissions(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher),
):
    assignment = db.query(Assignment).filter(Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if current_user.role != "Admin" and assignment.created_by_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only view your own assignment submissions")
    return db.query(AssignmentSubmission).filter(
        AssignmentSubmission.assignment_id == assignment_id
    ).order_by(AssignmentSubmission.submitted_at.desc()).all()


@router.get("/student/submissions", response_model=List[AssignmentSubmissionOut])
def list_my_assignment_submissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if current_user.role != "Student":
        raise HTTPException(status_code=403, detail="Only students have personal assignment submissions")
    return db.query(AssignmentSubmission).filter(
        AssignmentSubmission.student_id == current_user.id
    ).order_by(AssignmentSubmission.submitted_at.desc()).all()


@router.get("/teacher/submissions", response_model=List[AssignmentSubmissionOut])
def list_teacher_assignment_submissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher),
):
    return db.query(AssignmentSubmission).join(Assignment).filter(
        Assignment.created_by_id == current_user.id
    ).order_by(AssignmentSubmission.submitted_at.desc()).all()


@router.post("/{assignment_id:int}/submissions/{submission_id:int}/rerun", response_model=AssignmentSubmissionOut)
def rerun_assignment_evaluation(
    assignment_id: int,
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher),
):
    assignment = db.query(Assignment).filter(Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if current_user.role != "Admin" and assignment.created_by_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only re-evaluate your own assignment submissions")

    submission = db.query(AssignmentSubmission).filter(
        AssignmentSubmission.id == submission_id,
        AssignmentSubmission.assignment_id == assignment_id,
    ).first()
    if not submission:
        raise HTTPException(status_code=404, detail="Assignment submission not found")

    metadata = submission.evaluation_metadata or {}
    answer_metadata = metadata.get("answer_evaluation") or {}
    mastery_metadata = metadata.get("mastery_analysis") or {}
    if (
        answer_metadata.get("provisional") is not True
        and mastery_metadata.get("provisional") is not True
    ):
        raise HTTPException(
            status_code=400,
            detail="This assignment submission does not have an AI-unavailable evaluation",
        )

    _evaluate_assignment_submission(assignment, submission)
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return submission


@router.post("/{assignment_id:int}/submit", response_model=AssignmentSubmissionOut)
def submit_assignment(
    assignment_id: int,
    submission_in: AssignmentSubmissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if current_user.role != "Student":
        raise HTTPException(status_code=403, detail="Only students can submit assignments")
    assignment = db.query(Assignment).filter(
        Assignment.id == assignment_id,
        Assignment.status == "Published",
    ).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Published assignment not found")
    if assignment.classroom_id and not any(
        classroom.id == assignment.classroom_id
        for classroom in current_user.classrooms_enrolled
    ):
        raise HTTPException(status_code=403, detail="This assignment is not assigned to your classroom")
    if assignment.due_date and assignment.due_date < datetime.datetime.utcnow():
        raise HTTPException(status_code=400, detail="The assignment deadline has passed")

    existing = db.query(AssignmentSubmission).filter(
        AssignmentSubmission.assignment_id == assignment_id,
        AssignmentSubmission.student_id == current_user.id,
    ).first()
    submission = existing or AssignmentSubmission(
        assignment_id=assignment.id,
        student_id=current_user.id,
    )
    submission.answer_text = submission_in.answer_text.strip()
    if not submission.answer_text:
        raise HTTPException(status_code=400, detail="Answer cannot be empty")

    submission.submitted_at = datetime.datetime.utcnow()
    _evaluate_assignment_submission(assignment, submission)
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return submission
