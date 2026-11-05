from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Dict, Any, List
import datetime

from app.database.session import get_db
from app.models.models import (
    Assignment,
    AssignmentSubmission,
    Exam,
    ExamAttempt,
    Question,
    AnswerSubmission,
    Classroom,
    User,
)
from app.api import deps
from app.ai.llm import normalize_topic_mastery_payload

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _topic_mastery_scores(topic_value: Any) -> tuple[float, float]:
    """Return earned and possible scores from current and legacy mastery payloads."""
    if not isinstance(topic_value, dict):
        return 0.0, 0.0

    normalized_value = normalize_topic_mastery_payload({"topic": topic_value}).get("topic", {})
    earned = normalized_value.get("earned_score")
    total = normalized_value.get("total_score")
    if earned is None or total is None:
        earned = normalized_value.get("earned")
        total = normalized_value.get("total")

    try:
        earned_value = float(earned) if earned is not None else None
        total_value = float(total) if total is not None else None
    except (TypeError, ValueError):
        earned_value = total_value = None

    if earned_value is not None and total_value is not None and total_value > 0:
        return earned_value, total_value

    try:
        percentage = float(normalized_value.get("percentage"))
    except (TypeError, ValueError):
        return 0.0, 0.0

    if 0.0 <= percentage <= 100.0:
        return percentage, 100.0
    return 0.0, 0.0


@router.get("/student", response_model=Dict[str, Any])
def get_student_analytics(
    classroom_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    Computes analytics for the student's progress.
    """
    # 1. Basic stats
    classroom = None
    if classroom_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == classroom_id).first()
        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found")
        if current_user not in classroom.students:
            raise HTTPException(status_code=403, detail="You are not enrolled in this classroom")

    attempts_query = db.query(ExamAttempt).join(Exam).filter(
        ExamAttempt.user_id == current_user.id,
        ExamAttempt.status.in_(["Submitted", "Completed", "Evaluated"])
    )
    if classroom_id is not None:
        attempts_query = attempts_query.filter(Exam.classroom_id == classroom_id)
    attempts = attempts_query.all()
    total_attempts = len(attempts)
    assignment_query = db.query(AssignmentSubmission).join(Assignment).filter(
        AssignmentSubmission.student_id == current_user.id
    )
    if classroom_id is not None:
        assignment_query = assignment_query.filter(Assignment.classroom_id == classroom_id)
    assignment_submissions = assignment_query.all()
    
    if total_attempts == 0 and not assignment_submissions:
        return {
            "total_attempts": 0,
            "average_score": 0.0,
            "accuracy": 0.0,
            "topic_performance": [],
            "score_history": [],
            "weak_topics": [],
            "recommendations": ["Take your first generated quiz to see AI recommendations!"]
        }
        
    scored_attempts = [a for a in attempts if a.score is not None]
    avg_score = sum(a.score for a in scored_attempts) / len(scored_attempts) if scored_attempts else 0.0
    
    # 2. Score History (chronological)
    score_history = []
    history_attempts = [a for a in attempts if a.score is not None]
    for idx, att in enumerate(
        sorted(
            history_attempts,
            key=lambda x: x.started_at or x.submitted_at or datetime.datetime.min,
        )
    ):
        exam = db.query(Exam).filter(Exam.id == att.exam_id).first()
        score_history.append({
            "attempt_number": idx + 1,
            "exam_title": exam.title if exam else "Unknown Exam",
            "score": att.score,
            "max_marks": exam.max_marks if exam else 100.0,
            "percentage": (att.score / exam.max_marks * 100) if exam and exam.max_marks > 0 else 0.0,
            "date": (
                (att.submitted_at or att.started_at or datetime.datetime.min)
                .strftime("%Y-%m-%d")
            )
        })

    # 3. Topic-wise Performance
    # We load all submitted answers for this user
    user_submissions = db.query(AnswerSubmission).join(ExamAttempt).filter(
        ExamAttempt.user_id == current_user.id,
        ExamAttempt.status.in_(["Completed", "Evaluated"])
    ).all()
    
    topic_data = {}
    for sub in user_submissions:
        q = db.query(Question).filter(Question.id == sub.question_id).first()
        if not q:
            continue
        if q.topic not in topic_data:
            topic_data[q.topic] = {"total_marks": 0.0, "earned_marks": 0.0, "questions_count": 0, "correct_count": 0}
        
        topic_data[q.topic]["total_marks"] += q.marks
        topic_data[q.topic]["earned_marks"] += sub.score if sub.score else 0.0
        topic_data[q.topic]["questions_count"] += 1
        if sub.is_correct:
            topic_data[q.topic]["correct_count"] += 1

    topic_performance = []
    weak_topics = []
    recommendations = []
    
    for topic, stats in topic_data.items():
        pct = (stats["earned_marks"] / stats["total_marks"] * 100) if stats["total_marks"] > 0 else 0.0
        topic_performance.append({
            "topic": topic,
            "accuracy": round(pct, 2),
            "questions_answered": stats["questions_count"]
        })
        
        if pct < 70.0:
            weak_topics.append(topic)
            recommendations.append(f"Revise the fundamental definitions of '{topic}' and generate an Easy-level practice quiz.")
            
    # Add generic recommendation if student is doing fine
    if not weak_topics:
        recommendations.append("Excellent performance overall! Try raising the difficulty to 'Hard' on your favorite subjects.")

    # Student submission records with feedback, attachments, and concept understanding %
    my_submissions = []
    concept_pcts = []
    latest_diagnostic_feedback = None
    all_learning_gaps = []

    for att in sorted(
        attempts,
        key=lambda x: x.submitted_at or x.started_at or datetime.datetime.min,
        reverse=True,
    ):
        exam = db.query(Exam).filter(Exam.id == att.exam_id).first()
        if att.concept_understanding_pct is not None:
            concept_pcts.append(att.concept_understanding_pct)
        if att.diagnostic_feedback and not latest_diagnostic_feedback:
            latest_diagnostic_feedback = att.diagnostic_feedback
        if att.diagnostic_feedback and "learning_gaps" in att.diagnostic_feedback:
            all_learning_gaps.extend(att.diagnostic_feedback["learning_gaps"])

        my_submissions.append({
            "attempt_id": att.id,
            "exam_id": att.exam_id,
            "exam_title": exam.title if exam else "Unknown Exam",
            "subject": exam.subject if exam else "General",
            "topic": exam.topic if exam else "General",
            "score": att.score,
            "max_marks": exam.max_marks if exam else 100.0,
            "percentage": round((att.score / exam.max_marks * 100) if exam and exam.max_marks > 0 else 0.0, 1),
            "concept_understanding_pct": att.concept_understanding_pct,
            "topic_mastery": normalize_topic_mastery_payload(att.topic_mastery),
            "feedback": att.feedback,
            "diagnostic_feedback": att.diagnostic_feedback,
            "evaluation_metadata": att.evaluation_metadata,
            "attachment_filename": att.attachment_filename,
            "submission_notes": att.submission_notes,
            "status": att.status,
            "submitted_at": att.submitted_at.strftime("%Y-%m-%d %H:%M") if att.submitted_at else "Pending"
        })

    assignment_records = []
    for submission in sorted(
        assignment_submissions,
        key=lambda item: item.submitted_at or datetime.datetime.min,
        reverse=True,
    ):
        assignment = submission.assignment
        if submission.concept_understanding_pct is not None:
            concept_pcts.append(submission.concept_understanding_pct)
        if submission.diagnostic_feedback and not latest_diagnostic_feedback:
            latest_diagnostic_feedback = submission.diagnostic_feedback
        if submission.diagnostic_feedback and "learning_gaps" in submission.diagnostic_feedback:
            all_learning_gaps.extend(submission.diagnostic_feedback["learning_gaps"])
        assignment_records.append({
            "submission_id": submission.id,
            "assignment_id": submission.assignment_id,
            "assignment_title": assignment.title,
            "subject": assignment.subject,
            "topic": assignment.topic,
            "score": submission.score,
            "max_marks": assignment.max_marks,
            "percentage": round((submission.score / assignment.max_marks * 100) if submission.score is not None and assignment.max_marks > 0 else 0.0, 1),
            "concept_understanding_pct": submission.concept_understanding_pct,
            "feedback": submission.feedback,
            "topic_mastery": normalize_topic_mastery_payload(submission.topic_mastery),
            "diagnostic_feedback": submission.diagnostic_feedback,
            "status": submission.status,
            "submitted_at": (
                submission.submitted_at.strftime("%Y-%m-%d %H:%M")
                if submission.submitted_at
                else "Pending"
            ),
            "evaluation_metadata": submission.evaluation_metadata,
        })

    subject_aggregates: Dict[str, Dict[str, float]] = {}
    for record in my_submissions + assignment_records:
        if record["score"] is None:
            continue
        subject = record["subject"]
        aggregate = subject_aggregates.setdefault(subject, {"earned": 0.0, "possible": 0.0, "understanding": 0.0, "samples": 0})
        aggregate["earned"] += record["score"]
        aggregate["possible"] += record["max_marks"]
        aggregate["understanding"] += record["concept_understanding_pct"] if record["concept_understanding_pct"] is not None else record["percentage"]
        aggregate["samples"] += 1
    subject_performance = [
        {
            "subject": subject,
            "average_score_pct": round((value["earned"] / value["possible"] * 100) if value["possible"] else 0.0, 1),
            "concept_understanding_pct": round(value["understanding"] / value["samples"], 1),
            "assessed_submissions": int(value["samples"]),
        }
        for subject, value in subject_aggregates.items()
    ]

    avg_concept_understanding = round(sum(concept_pcts) / len(concept_pcts), 1) if concept_pcts else round(avg_score, 1)

    return {
        "total_attempts": total_attempts,
        "average_score": round(avg_score, 2),
        "concept_understanding_pct": avg_concept_understanding,
        "topic_performance": topic_performance,
        "subject_performance": subject_performance,
        "score_history": score_history,
        "weak_topics": weak_topics,
        "recommendations": recommendations,
        "my_submissions": my_submissions,
        "assignment_submissions": assignment_records,
        "total_assignment_submissions": len(assignment_submissions),
        "diagnostic_feedback": latest_diagnostic_feedback,
        "learning_gaps": all_learning_gaps
    }

@router.get("/teacher", response_model=Dict[str, Any])
def get_teacher_analytics(
    classroom_id: int | None = None,
    student_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_teacher)
):
    """
    Computes analytics for exams created by the teacher:
    - Submission completeness
    - Missed / overdue assessments
    - Aggregated quality metrics
    - Topic mastery and concept understanding breakdown
    """
    import datetime as dt
    now = dt.datetime.utcnow()
    
    if current_user.role == "Admin":
        exams_query = db.query(Exam)
        assignments_query = db.query(Assignment)
    else:
        exams_query = db.query(Exam).filter(Exam.created_by_id == current_user.id)
        assignments_query = db.query(Assignment).filter(Assignment.created_by_id == current_user.id)
    if classroom_id is not None:
        classroom = db.query(Classroom).filter(Classroom.id == classroom_id).first()
        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found")
        if current_user.role != "Admin" and classroom.teacher_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only view your own classrooms")
        exams_query = exams_query.filter(Exam.classroom_id == classroom_id)
        assignments_query = assignments_query.filter(Assignment.classroom_id == classroom_id)

    exams = exams_query.all()
    exam_ids = [e.id for e in exams]
    assignments = assignments_query.all()
    assignment_ids = [assignment.id for assignment in assignments]
    
    total_exams = len(exams)
    total_assignments = len(assignments)
    if total_exams == 0 and total_assignments == 0:
        return {
            "total_exams": 0,
            "total_assignments": 0,
            "total_student_attempts": 0,
            "total_assignment_submissions": 0,
            "average_class_score": 0.0,
            "average_concept_understanding_pct": 0.0,
            "overdue_count": 0,
            "exams_breakdown": [],
            "assignments_breakdown": [],
            "class_topic_mastery": [],
            "submissions_roster": [],
            "overdue_alerts": []
        }
        
    attempts_query = db.query(ExamAttempt).filter(ExamAttempt.exam_id.in_(exam_ids))
    if student_id is not None:
        student = db.query(User).filter(User.id == student_id, User.role == "Student").first()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
        allowed_classroom_ids = [
            classroom.id
            for classroom in db.query(Classroom).filter(
                Classroom.teacher_id == current_user.id
            ).all()
        ]
        if classroom_id is not None:
            allowed_classroom_ids = [classroom_id]
        if not any(student in classroom.students for classroom in db.query(Classroom).filter(
            Classroom.id.in_(allowed_classroom_ids)
        ).all()):
            raise HTTPException(status_code=403, detail="Student is not in the selected classrooms")
        attempts_query = attempts_query.filter(ExamAttempt.user_id == student_id)
    attempts = attempts_query.all()
    assignment_submissions_query = db.query(AssignmentSubmission).filter(
        AssignmentSubmission.assignment_id.in_(assignment_ids)
    ) if assignment_ids else None
    if assignment_submissions_query is not None and student_id is not None:
        assignment_submissions_query = assignment_submissions_query.filter(
            AssignmentSubmission.student_id == student_id
        )
    assignment_submissions = assignment_submissions_query.all() if assignment_submissions_query is not None else []
    submitted_attempts = [a for a in attempts if a.status in ["Submitted", "Completed", "Evaluated"]]
    completed_attempts = [a for a in attempts if a.status in ["Completed", "Evaluated"]]
    total_completed = len(completed_attempts)
    scored_attempts = [a for a in completed_attempts if a.score is not None]
    avg_score = sum(a.score for a in scored_attempts) / len(scored_attempts) if scored_attempts else 0.0

    # Aggregate Concept Understanding %
    concept_pcts = [a.concept_understanding_pct for a in completed_attempts if a.concept_understanding_pct is not None]
    assignment_concept_pcts = [
        submission.concept_understanding_pct
        for submission in assignment_submissions
        if submission.concept_understanding_pct is not None
    ]
    all_concept_pcts = concept_pcts + assignment_concept_pcts
    avg_concept_pct = round(sum(all_concept_pcts) / len(all_concept_pcts), 1) if all_concept_pcts else round(avg_score, 1)

    # Class-wide topic mastery breakdown
    topic_aggregates: Dict[str, Dict[str, float]] = {}
    for a in completed_attempts:
        if a.topic_mastery:
            for top_name, top_val in normalize_topic_mastery_payload(a.topic_mastery).items():
                if top_name not in topic_aggregates:
                    topic_aggregates[top_name] = {"earned": 0.0, "total": 0.0, "student_count": 0}
                earned, total = _topic_mastery_scores(top_val)
                topic_aggregates[top_name]["earned"] += earned
                topic_aggregates[top_name]["total"] += total
                topic_aggregates[top_name]["student_count"] += 1
    for submission in assignment_submissions:
        if submission.topic_mastery:
            for top_name, top_val in normalize_topic_mastery_payload(submission.topic_mastery).items():
                if top_name not in topic_aggregates:
                    topic_aggregates[top_name] = {"earned": 0.0, "total": 0.0, "student_count": 0}
                earned, total = _topic_mastery_scores(top_val)
                topic_aggregates[top_name]["earned"] += earned
                topic_aggregates[top_name]["total"] += total
                topic_aggregates[top_name]["student_count"] += 1

    subject_aggregates: Dict[str, Dict[str, float]] = {}
    for attempt in completed_attempts:
        exam = attempt.exam
        aggregate = subject_aggregates.setdefault(exam.subject, {"understanding": 0.0, "score": 0.0, "samples": 0})
        aggregate["understanding"] += attempt.concept_understanding_pct or 0.0
        aggregate["score"] += (attempt.score / exam.max_marks * 100) if exam.max_marks else 0.0
        aggregate["samples"] += 1
    for submission in assignment_submissions:
        assignment = submission.assignment
        aggregate = subject_aggregates.setdefault(assignment.subject, {"understanding": 0.0, "score": 0.0, "samples": 0})
        aggregate["understanding"] += submission.concept_understanding_pct or 0.0
        aggregate["score"] += (submission.score / assignment.max_marks * 100) if submission.score is not None and assignment.max_marks else 0.0
        aggregate["samples"] += 1
    subject_performance = [
        {
            "subject": subject,
            "average_score_pct": round(value["score"] / value["samples"], 1) if value["samples"] else 0.0,
            "concept_understanding_pct": round(value["understanding"] / value["samples"], 1) if value["samples"] else 0.0,
            "assessed_submissions": int(value["samples"]),
        }
        for subject, value in subject_aggregates.items()
    ]

    class_topic_mastery = []
    for top_name, stat in topic_aggregates.items():
        pct = round((stat["earned"] / stat["total"] * 100.0) if stat["total"] > 0 else 0.0, 1)
        class_topic_mastery.append({
            "topic": top_name,
            "percentage": pct,
            "mastery_level": "Mastered" if pct >= 80 else "Developing" if pct >= 50 else "Critical Gap",
            "samples": stat["student_count"]
        })

    # Submissions roster & completeness per exam
    exams_breakdown = []
    assignments_breakdown = []
    overdue_alerts = []
    submissions_roster = []

    for exam in exams:
        ex_attempts = [a for a in attempts if a.exam_id == exam.id]
        submitted_exam_attempts = [
            a for a in ex_attempts if a.status in ["Submitted", "Completed", "Evaluated"]
        ]
        comp_attempts = [a for a in ex_attempts if a.status in ["Completed", "Evaluated"]]
        ex_attempts_count = len(submitted_exam_attempts)
        ex_scored_attempts = [a for a in comp_attempts if a.score is not None]
        ex_avg = sum(a.score for a in ex_scored_attempts) / len(ex_scored_attempts) if ex_scored_attempts else 0.0

        # Check enrolled students in classroom if assigned
        enrolled_students = []
        if exam.classroom:
            enrolled_students = exam.classroom.students
        elif not exam.classroom_id:
            # All registered students can be considered potential cohort
            enrolled_students = db.query(User).filter(User.role == "Student").all()

        submitted_user_ids = {a.user_id for a in submitted_exam_attempts}
        missed_students = [s for s in enrolled_students if s.id not in submitted_user_ids]
        
        is_overdue = False
        if exam.due_date and exam.due_date < now:
            is_overdue = True
            for student in missed_students:
                overdue_alerts.append({
                    "exam_id": exam.id,
                    "exam_title": exam.title,
                    "subject": exam.subject,
                    "student_id": student.id,
                    "student_name": student.full_name,
                    "student_email": student.email,
                    "due_date": exam.due_date.strftime("%Y-%m-%d %H:%M") if exam.due_date else None,
                    "severity": "High"
                })

        completeness_pct = round((len(submitted_user_ids) / len(enrolled_students) * 100.0) if enrolled_students else (100.0 if ex_attempts_count > 0 else 0.0), 1)

        exams_breakdown.append({
            "exam_id": exam.id,
            "title": exam.title,
            "subject": exam.subject,
            "topic": exam.topic,
            "max_marks": exam.max_marks,
            "attempts_count": ex_attempts_count,
            "enrolled_count": len(enrolled_students),
            "completeness_pct": completeness_pct,
            "missed_count": len(missed_students),
            "due_date": exam.due_date.strftime("%Y-%m-%d %H:%M") if exam.due_date else None,
            "is_overdue": is_overdue,
            "average_score": round(ex_avg, 2),
            "pending_evaluation_count": len(submitted_exam_attempts) - len(comp_attempts)
        })

    for assignment in assignments:
        assignment_subs = [
            submission for submission in assignment_submissions
            if submission.assignment_id == assignment.id
        ]
        enrolled_students = (
            assignment.classroom.students
            if assignment.classroom
            else db.query(User).filter(User.role == "Student").all()
        )
        submitted_user_ids = {submission.student_id for submission in assignment_subs}
        missed_students = [student for student in enrolled_students if student.id not in submitted_user_ids]
        is_overdue = bool(assignment.due_date and assignment.due_date < now)
        if is_overdue:
            for student in missed_students:
                overdue_alerts.append({
                    "assessment_type": "Assignment",
                    "assignment_id": assignment.id,
                    "exam_title": assignment.title,
                    "subject": assignment.subject,
                    "student_id": student.id,
                    "student_name": student.full_name,
                    "student_email": student.email,
                    "due_date": assignment.due_date.strftime("%Y-%m-%d %H:%M"),
                    "severity": "High",
                })
        scored = [submission for submission in assignment_subs if submission.score is not None]
        average_score = sum(submission.score for submission in scored) / len(scored) if scored else 0.0
        assignments_breakdown.append({
            "assignment_id": assignment.id,
            "title": assignment.title,
            "subject": assignment.subject,
            "topic": assignment.topic,
            "max_marks": assignment.max_marks,
            "submissions_count": len(assignment_subs),
            "enrolled_count": len(enrolled_students),
            "completeness_pct": round((len(submitted_user_ids) / len(enrolled_students) * 100) if enrolled_students else (100.0 if assignment_subs else 0.0), 1),
            "missed_count": len(missed_students),
            "due_date": assignment.due_date.strftime("%Y-%m-%d %H:%M") if assignment.due_date else None,
            "is_overdue": is_overdue,
            "average_score": round(average_score, 2),
        })
        for submission in assignment_subs:
            student = submission.student
            submissions_roster.append({
                "submission_type": "Assignment",
                "submission_id": submission.id,
                "assignment_id": assignment.id,
                "exam_title": assignment.title,
                "subject": assignment.subject,
                "topic": assignment.topic,
                "student_id": submission.student_id,
                "student_name": student.full_name if student else "Student",
                "student_email": student.email if student else "",
                "score": submission.score,
                "max_marks": assignment.max_marks,
                "concept_understanding_pct": submission.concept_understanding_pct,
                "topic_mastery": normalize_topic_mastery_payload(submission.topic_mastery),
                "diagnostic_feedback": submission.diagnostic_feedback,
                "evaluation_metadata": submission.evaluation_metadata,
                "submission_notes": None,
                "status": submission.status,
                "submitted_at": (
                    submission.submitted_at.strftime("%Y-%m-%d %H:%M")
                    if submission.submitted_at
                    else "Pending"
                ),
            })

    # Detailed Submissions Roster with 1-click re-evaluation & student profile diagnostics
    for att in attempts:
        student = db.query(User).filter(User.id == att.user_id).first()
        exam_ref = db.query(Exam).filter(Exam.id == att.exam_id).first()
        submissions_roster.append({
            "attempt_id": att.id,
            "exam_id": att.exam_id,
            "exam_title": exam_ref.title if exam_ref else "Unknown",
            "subject": exam_ref.subject if exam_ref else "N/A",
            "topic": exam_ref.topic if exam_ref else "N/A",
            "student_id": att.user_id,
            "student_name": student.full_name if student else "Student",
            "student_email": student.email if student else "",
            "score": att.score,
            "max_marks": exam_ref.max_marks if exam_ref else 100.0,
            "concept_understanding_pct": att.concept_understanding_pct,
            "topic_mastery": normalize_topic_mastery_payload(att.topic_mastery),
            "diagnostic_feedback": att.diagnostic_feedback,
            "evaluation_metadata": att.evaluation_metadata,
            "attachment_filename": att.attachment_filename,
            "submission_notes": att.submission_notes,
            "status": att.status,
            "submitted_at": att.submitted_at.strftime("%Y-%m-%d %H:%M") if att.submitted_at else "In Progress"
        })

    return {
        "total_exams": total_exams,
        "total_assignments": total_assignments,
        "total_student_attempts": len(submitted_attempts),
        "total_assignment_submissions": len(assignment_submissions),
        "average_class_score": round(avg_score, 2),
        "average_concept_understanding_pct": avg_concept_pct,
        "overdue_count": len(overdue_alerts),
        "exams_breakdown": exams_breakdown,
        "assignments_breakdown": assignments_breakdown,
        "class_topic_mastery": class_topic_mastery,
        "subject_performance": subject_performance,
        "submissions_roster": sorted(submissions_roster, key=lambda x: x["submitted_at"], reverse=True),
        "overdue_alerts": overdue_alerts
    }
