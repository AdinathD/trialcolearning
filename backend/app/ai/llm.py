import json
import logging
import re
from difflib import SequenceMatcher
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.core.config import settings
from app.schemas.schemas import ExamGenerateRequest

logger = logging.getLogger(__name__)

# Define structure for LLM JSON output
class AIQuestionStructure(BaseModel):
    text: str = Field(description="The question prompt")
    type: str = Field(description="Question type: MCQ, Coding, Theory, FillInBlank, TrueFalse")
    options: Optional[List[str]] = Field(default=None, description="List of 4 choices if MCQ. Null for others.")
    correct_answer: str = Field(description="Correct choice code like 'A' for MCQs, exact word for FillInBlank, 'True' or 'False' for True/False, or detailed response criteria/source code for Theory/Coding.")
    explanation: str = Field(description="Step by step reasoning for the answer")
    difficulty: str = Field(description="Easy, Medium, or Hard")
    topic: str = Field(description="Subtopic of the question")
    tags: List[str] = Field(description="Key concept tags")
    marks: float = Field(default=5.0, description="Marks assigned to the question")
    bloom_level: str = Field(default="Understand", description="Bloom taxonomy: Remember, Understand, Apply, Analyze, Evaluate, Create")

class AIExamStructure(BaseModel):
    title: str = Field(description="Sleek title for the exam")
    description: str = Field(description="Course description/instructions")
    questions: List[AIQuestionStructure] = Field(description="List of generated questions")


def _first_value(data: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return value
    return default


def _normalize_exam_payload(payload: Dict[str, Any], req: ExamGenerateRequest) -> Dict[str, Any]:
    """Normalize common provider field names before validating our internal contract."""
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raise ValueError("LLM response must contain a questions array")

    questions = []
    for number, raw_question in enumerate(raw_questions, start=1):
        if not isinstance(raw_question, dict):
            raise ValueError(f"LLM question {number} must be an object")
        question_type = _first_value(
            raw_question, "type", "question_type", "format", default=req.question_types[0]
        )
        questions.append({
            "text": _first_value(raw_question, "text", "question", "question_text"),
            "type": question_type,
            "options": _first_value(raw_question, "options", "choices"),
            "correct_answer": _first_value(
                raw_question, "correct_answer", "answer", "expected_answer", "solution", default=""
            ),
            "explanation": _first_value(
                raw_question, "explanation", "rationale", "answer_explanation", default=""
            ),
            "difficulty": _first_value(
                raw_question, "difficulty", "difficulty_level", default=req.difficulty
            ),
            "topic": _first_value(
                raw_question, "topic", "subtopic", "concept", default=req.topic
            ),
            "tags": _first_value(
                raw_question, "tags", "key_concepts", "concepts", default=[]
            ),
            "marks": _first_value(raw_question, "marks", "points", "points_possible", default=5.0),
            "bloom_level": _first_value(
                raw_question, "bloom_level", "cognitive_level", default=req.bloom_level
            ),
        })

    normalized = {
        "title": _first_value(payload, "title", "exam_title", default=f"AI Generated: {req.topic}"),
        "description": _first_value(
            payload, "description", "exam_description", "instructions",
            default=f"AI-generated assessment for {req.subject}: {req.topic}."
        ),
        "questions": questions,
    }
    return AIExamStructure.model_validate(normalized).model_dump()


def _evaluation_metadata(source: str, model: Optional[str] = None, error: Optional[str] = None) -> Dict[str, Any]:
    metadata: Dict[str, Any] = {
        "source": source,
        "model": model,
        "fallback_used": source == "deterministic_fallback",
        "provisional": source == "deterministic_fallback",
    }
    if error:
        metadata["error"] = error
    if source == "deterministic_fallback":
        metadata.update({
            "diagnostic_basis": "score-derived heuristic",
            "learning_gaps_are_inferred": True,
            "review_required": True,
        })
    return metadata


def generate_exam_ai(req: ExamGenerateRequest) -> Dict[str, Any]:
    """
    Generates exam questions using Gemini, OpenAI, or falls back to programmatic generation.
    """
    context_instruction = (
        f"\n\n{req.generation_context}\n"
        if req.generation_context
        else ""
    )
    prompt = (
        f"Generate an exam paper about '{req.subject}' focusing on the topic '{req.topic}'.\n"
        f"Target Difficulty: {req.difficulty}\n"
        f"Bloom Taxonomy Level: {req.bloom_level}\n"
        f"Number of Questions: {req.num_questions}\n"
        f"Allowed Question Types: {', '.join(req.question_types)}\n"
        f"Language: {req.language}\n\n"
        f"Ensure that coding questions contain simple starter templates. "
        f"Each MCQ must have exactly 4 options. Return ONLY valid JSON with top-level "
        f"title, description, and questions fields. Each question must use text, type, "
        f"options, correct_answer, explanation, difficulty, topic, tags, marks, and bloom_level."
        f"{context_instruction}"
    )

    provider_error = None
    # Let's try Gemini first if selected and configured
    if settings.DEFAULT_LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        try:
            logger.info("Generating using Gemini Client...")
            from google import genai
            from google.genai import types
            
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            # Use structured schema mode
            response = client.models.generate_content(
                model='gemini-3.8-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.7,
                )
            )
            return _normalize_exam_payload(json.loads(response.text), req)
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Gemini generation failed: {e}. Falling back to default or mock.")
            
    # Try Groq after Gemini fails or is not configured. Groq exposes an
    # OpenAI-compatible API, so the existing SDK can be reused.
    if settings.GROQ_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "groq"
        or (
            settings.DEFAULT_LLM_PROVIDER == "gemini"
            and (provider_error is not None or not settings.GEMINI_API_KEY)
        )
    ):
        try:
            logger.info("Generating using Groq Client...")
            import openai

            client = openai.OpenAI(
                api_key=settings.GROQ_API_KEY,
                base_url="https://api.groq.com/openai/v1",
            )
            response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "You are a senior university professor and examiner. Generate high-quality exams matching the requested schema. Return JSON only."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.7,
            )
            data = json.loads(response.choices[0].message.content)
            return _normalize_exam_payload(data, req)
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Groq generation failed: {e}.")

    # Try OpenAI last in the hosted-model fallback chain.
    if settings.OPENAI_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "openai"
        or (
            settings.DEFAULT_LLM_PROVIDER in ["gemini", "groq"]
            and provider_error is not None
        )
    ):
        try:
            logger.info("Generating using OpenAI Client...")
            import openai
            
            client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a senior university professor and examiner. Generate high-quality exams matching the requested schema. Return JSON only."},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.7,
            )
            data = json.loads(response.choices[0].message.content)
            return _normalize_exam_payload(data, req)
        except Exception as e:
            logger.error(f"OpenAI generation failed: {e}.")

    # Fallback to local mock programmatic generation if no LLM credentials are setup or if they fail
    logger.warning("No LLM credentials found or LLM calls failed. Serving premium mock questions.")
    return get_mock_questions(req)


def evaluate_subjective_answer_ai(question_text: str, model_answer: str, student_answer: str) -> Dict[str, Any]:
    """
    Evaluates a subjective question using AI. Returns evaluation schema.
    """
    prompt = (
        f"Question: {question_text}\n"
        f"Model Answer Guide: {model_answer}\n"
        f"Student Answer: {student_answer}\n\n"
        f"Perform an evaluation of the student's answer. Compare semantic similarity, keywords match, grammar, and correctness.\n"
        f"Return a JSON object containing:\n"
        f"- 'score': float (from 0 to 1.0, where 1.0 is fully correct)\n"
        f"- 'is_correct': bool\n"
        f"- 'feedback': str (constructive criticism, corrections, and positive remarks)\n"
        f"- 'key_missing_terms': list of strings (important keywords the student missed)"
    )

    class EvaluationResult(BaseModel):
        score: float = Field(ge=0.0, le=1.0)
        is_correct: bool
        feedback: str = Field(min_length=1)
        key_missing_terms: List[str] = Field(default_factory=list)

    provider_error = None
    if settings.DEFAULT_LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            response = client.models.generate_content(
                model='gemini-3.8-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                )
            )
            result = EvaluationResult.model_validate_json(response.text)
            return {
                **result.model_dump(),
                "evaluation_metadata": _evaluation_metadata("gemini", "gemini-3.8-flash"),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Gemini subjective evaluation failed: {e}")

    if settings.GROQ_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "groq"
        or (
            settings.DEFAULT_LLM_PROVIDER == "gemini"
            and (provider_error is not None or not settings.GEMINI_API_KEY)
        )
    ):
        try:
            import openai
            client = openai.OpenAI(
                api_key=settings.GROQ_API_KEY,
                base_url="https://api.groq.com/openai/v1",
            )
            response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "Evaluate the answer and return only JSON matching the requested fields."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
            result = EvaluationResult.model_validate_json(response.choices[0].message.content)
            return {
                **result.model_dump(),
                "evaluation_metadata": _evaluation_metadata("groq", settings.GROQ_MODEL),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Groq subjective evaluation failed: {e}")

    if settings.OPENAI_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "openai"
        or (
            settings.DEFAULT_LLM_PROVIDER in ["gemini", "groq"]
            and provider_error is not None
        )
    ):
        try:
            import openai
            client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "Evaluate the answer and return only JSON matching the requested fields."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
            result = EvaluationResult.model_validate_json(response.choices[0].message.content)
            return {
                **result.model_dump(),
                "evaluation_metadata": _evaluation_metadata("openai", "gpt-4o-mini"),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"OpenAI subjective evaluation failed: {e}")

    # Keep submissions useful when the provider is unavailable, while clearly
    # marking the result as provisional rather than presenting it as AI output.
    reference_tokens = {
        token for token in re.findall(r"[a-zA-Z0-9]+", model_answer.lower())
        if len(token) > 2
    }
    answer_tokens = {
        token for token in re.findall(r"[a-zA-Z0-9]+", student_answer.lower())
        if len(token) > 2
    }
    overlap = (
        len(reference_tokens & answer_tokens) / len(reference_tokens)
        if reference_tokens else 0.0
    )
    similarity = SequenceMatcher(None, model_answer.lower(), student_answer.lower()).ratio()
    score = round(max(overlap, similarity * 0.75), 2) if student_answer.strip() else 0.0
    score = min(1.0, score)
    is_correct = score >= 0.6
    missing_terms = sorted(reference_tokens - answer_tokens)[:8]
    feedback = (
        "AI evaluation was unavailable. This provisional score is based on reference-answer "
        "similarity only and is not a validated assessment of understanding. Faculty review is required."
    )
    return {
        "score": score,
        "is_correct": is_correct,
        "feedback": feedback,
        "key_missing_terms": missing_terms,
        "evaluation_metadata": _evaluation_metadata("deterministic_fallback", error=provider_error),
    }


class TopicMasteryItem(BaseModel):
    earned_score: float = Field(default=0.0)
    total_score: float = Field(default=0.0)
    percentage: float = Field(default=0.0)
    mastery_level: str = Field(default="Developing", description="Mastered, Developing, or Critical Gap")
    missing_concepts: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)


class TopicMasteryResult(TopicMasteryItem):
    topic: str


class LearningGapItem(BaseModel):
    topic: str
    severity: str = Field(description="High, Medium, or Low")
    gap_summary: str
    remediation_action: str

class MasteryAnalysisResult(BaseModel):
    concept_understanding_pct: float = Field(description="Overall conceptual understanding percentage from 0 to 100")
    topic_mastery: List[TopicMasteryResult] = Field(description="Mastery results for each topic")
    learning_gaps: List[LearningGapItem] = Field(default_factory=list)
    targeted_feedback: str = Field(description="Actionable diagnostic guidance for academic growth")
    summary_verdict: str = Field(description="Concise summary assessment statement")


def normalize_topic_mastery_payload(payload: Any) -> Dict[str, Dict[str, Any]]:
    """Normalize mastery payloads produced by current and legacy evaluators."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return {}
    if isinstance(payload, list):
        entries = {
            item.get("topic", "General Concept"): item
            for item in payload
            if isinstance(item, dict)
        }
    elif isinstance(payload, dict):
        entries = payload
    else:
        return {}

    normalized: Dict[str, Dict[str, Any]] = {}
    aliases = {
        "earned_score": ("earned_score", "earned_score_val", "earned"),
        "total_score": ("total_score", "total_score_val", "total"),
        "percentage": ("percentage", "percentage_val"),
        "mastery_level": ("mastery_level", "mastery_level_val"),
        "missing_concepts": ("missing_concepts", "missing_concepts_val"),
        "strengths": ("strengths", "strengths_val"),
    }
    for topic, value in entries.items():
        if not isinstance(value, dict):
            continue
        item: Dict[str, Any] = {}
        for canonical_key, candidate_keys in aliases.items():
            for candidate_key in candidate_keys:
                if candidate_key in value:
                    item[canonical_key] = value[candidate_key]
                    break
        for key, item_value in value.items():
            if key not in {candidate for candidates in aliases.values() for candidate in candidates}:
                item[key] = item_value
        if "percentage" not in item:
            try:
                earned = float(item.get("earned_score", 0))
                total = float(item.get("total_score", 0))
                if total > 0:
                    item["percentage"] = round(earned / total * 100, 1)
            except (TypeError, ValueError):
                pass
        normalized[str(topic)] = item
    return normalized


def _mastery_result_payload(result: MasteryAnalysisResult) -> Dict[str, Any]:
    payload = result.model_dump()
    payload["topic_mastery"] = normalize_topic_mastery_payload(payload["topic_mastery"])
    return payload


def analyze_submission_mastery_ai(
    subject: str,
    exam_title: str,
    submission_data: List[Dict[str, Any]],
    overall_score: float,
    max_marks: float
) -> Dict[str, Any]:
    """
    Automated Evaluation Agent: Analyzes individual student submissions to quantify
    topic mastery and compute a percentage-based measure of concept understanding per subject/topic,
    detecting learning gaps and generating targeted diagnostic feedback.
    """
    prompt = (
        f"You are an expert AI Academic Evaluation Agent in {subject}.\n"
        f"Analyze this student's exam submission for '{exam_title}'.\n"
        f"Overall Score: {overall_score}/{max_marks}.\n"
        f"Submission Details:\n{json.dumps(submission_data, indent=2)}\n\n"
        "Quantify topic mastery and compute a percentage-based measure of concept understanding (0-100%). "
        "Highlight learning gaps with severity (High/Medium/Low) and continuous improvement actions. "
        "Return ONLY one JSON object with exactly this structure:\n"
        "{\n"
        '  "concept_understanding_pct": 0.0,\n'
        '  "topic_mastery": [{\n'
        '    "topic": "topic name",\n'
        '      "earned_score": 0.0,\n'
        '      "total_score": 0.0,\n'
        '      "percentage": 0.0,\n'
        '      "mastery_level": "Mastered",\n'
        '      "missing_concepts": [],\n'
        '      "strengths": []\n'
        "  }],\n"
        '  "learning_gaps": [{\n'
        '    "topic": "topic name",\n'
        '    "severity": "High",\n'
        '    "gap_summary": "Brief description of the gap",\n'
        '    "remediation_action": "Specific next action"\n'
        "  }],\n"
        '  "targeted_feedback": "Actionable guidance",\n'
        '  "summary_verdict": "Concise assessment"\n'
        "}\n"
        "The topic_mastery value must be an array of objects, with one object per topic. "
        "Do not use alternative field names such as overall_performance, gap_description, or action."
    )

    provider_error = None
    if settings.DEFAULT_LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            response = client.models.generate_content(
                model='gemini-3.8-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=MasteryAnalysisResult,
                    temperature=0.2,
                )
            )
            result = MasteryAnalysisResult.model_validate_json(response.text)
            return {
                **_mastery_result_payload(result),
                "evaluation_metadata": _evaluation_metadata("gemini", "gemini-3.8-flash"),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Gemini mastery analysis failed: {e}")

    if settings.GROQ_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "groq"
        or (
            settings.DEFAULT_LLM_PROVIDER == "gemini"
            and (provider_error is not None or not settings.GEMINI_API_KEY)
        )
    ):
        try:
            import openai
            client = openai.OpenAI(
                api_key=settings.GROQ_API_KEY,
                base_url="https://api.groq.com/openai/v1",
            )
            response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "Analyze the submission and return only JSON matching the requested schema."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
            result = MasteryAnalysisResult.model_validate_json(
                response.choices[0].message.content
            )
            return {
                **_mastery_result_payload(result),
                "evaluation_metadata": _evaluation_metadata("groq", settings.GROQ_MODEL),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"Groq mastery analysis failed: {e}")

    if settings.OPENAI_API_KEY and (
        settings.DEFAULT_LLM_PROVIDER == "openai"
        or (
            settings.DEFAULT_LLM_PROVIDER in ["gemini", "groq"]
            and provider_error is not None
        )
    ):
        try:
            import openai
            client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "Analyze the submission and return only JSON matching the requested schema."},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
            result = MasteryAnalysisResult.model_validate_json(response.choices[0].message.content)
            return {
                **_mastery_result_payload(result),
                "evaluation_metadata": _evaluation_metadata("openai", "gpt-4o-mini"),
            }
        except Exception as e:
            provider_error = str(e)
            logger.error(f"OpenAI mastery analysis failed: {e}")

    # Robust deterministic fallback calculation
    topic_map: Dict[str, Dict[str, float]] = {}
    for item in submission_data:
        t = item.get("topic", "General Concept")
        if t not in topic_map:
            topic_map[t] = {"earned": 0.0, "total": 0.0, "correct_count": 0, "count": 0}
        q_score = float(item.get("score_earned", 0.0))
        q_max = float(item.get("marks", 1.0))
        topic_map[t]["earned"] += q_score
        topic_map[t]["total"] += q_max
        topic_map[t]["count"] += 1
        if item.get("is_correct", False):
            topic_map[t]["correct_count"] += 1

    topic_mastery = {}
    learning_gaps = []
    total_pct_sum = 0.0

    for t_name, stat in topic_map.items():
        pct = round((stat["earned"] / stat["total"] * 100.0) if stat["total"] > 0 else 0.0, 1)
        total_pct_sum += pct
        missing_terms = [
            str(term).strip()
            for item in submission_data
            if item.get("topic", "General Concept") == t_name
            for term in item.get("key_missing_terms", [])
            if str(term).strip()
        ]
        missing_terms = list(dict.fromkeys(missing_terms))
        if pct >= 80.0:
            level = "Mastered"
            missing = []
            strengths = ["Strong foundational recall and accurate problem formulation"]
        elif pct >= 50.0:
            level = "Developing"
            missing = missing_terms or ["Edge-case handling", "Core theoretical subtleties"]
            strengths = ["Basic definitions and structure understood"]
            learning_gaps.append({
                "topic": ", ".join(missing_terms) if missing_terms else t_name,
                "severity": "Medium",
                "gap_summary": f"Score-based signal for possible difficulty with {t_name} ({pct}% mastery); this is not a confirmed diagnosis.",
                "remediation_action": f"Review {t_name} materials and complete targeted practice; confirm with faculty feedback."
            })
        else:
            level = "Critical Gap"
            missing = missing_terms or ["Fundamental definitions", "System mechanics", "Analytical application"]
            strengths = ["Initial attempt made"]
            learning_gaps.append({
                "topic": ", ".join(missing_terms) if missing_terms else t_name,
                "severity": "High",
                "gap_summary": f"Low score suggests {t_name} may need review ({pct}% mastery); this is not a confirmed diagnosis.",
                "remediation_action": f"Review {t_name} fundamentals and request faculty confirmation before treating this as a learning gap."
            })

        topic_mastery[t_name] = {
            "earned_score": round(stat["earned"], 2),
            "total_score": round(stat["total"], 2),
            "percentage": pct,
            "mastery_level": level,
            "missing_concepts": missing,
            "strengths": strengths
        }

    overall_concept_pct = round(total_pct_sum / len(topic_map) if topic_map else (overall_score / max_marks * 100 if max_marks > 0 else 0.0), 1)

    if overall_concept_pct >= 80:
        feedback = f"Superb conceptual understanding across {subject}. Continue practicing higher Bloom-level synthesis problems."
    elif overall_concept_pct >= 55:
        feedback = f"Solid foundation in {subject}, but several key concepts in {', '.join([g['topic'] for g in learning_gaps]) or 'the curriculum'} require focused remediation."
    else:
        feedback = f"Substantial conceptual gaps identified in {subject}. Immediate review of missed topics and structured retakes are advised."

    return {
        "concept_understanding_pct": overall_concept_pct,
        "topic_mastery": topic_mastery,
        "learning_gaps": learning_gaps,
        "targeted_feedback": feedback,
        "summary_verdict": f"{overall_concept_pct}% Concept Comprehension ({'Proficient' if overall_concept_pct >= 80 else 'Developing' if overall_concept_pct >= 50 else 'Needs Attention'})",
        "evaluation_metadata": {
            **_evaluation_metadata("deterministic_fallback", error=provider_error),
            "diagnostic_basis": "topic score thresholds and rubric heuristics",
        },
    }


def generate_study_plan_ai(performance_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generates a personalized study plan based on past exam performance.
    """
    prompt = (
        "Generate a 7-day personalized study plan based on the following exam performance data:\n"
        f"{json.dumps(performance_data, indent=2)}\n\n"
        "Identify weak areas and provide specific daily tasks. Return ONLY valid JSON matching this schema:\n"
        "{\n"
        '  "overview": "Brief summary of strengths and weaknesses",\n'
        '  "days": [\n'
        '    { "day": 1, "topic": "Topic Name", "tasks": ["Task 1", "Task 2"] }\n'
        '  ]\n'
        "}"
    )

    if settings.DEFAULT_LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        try:
            from google import genai
            from google.genai import types
            
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            response = client.models.generate_content(
                model='gemini-3.8-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.4,
                )
            )
            return json.loads(response.text)
        except Exception as e:
            logger.error(f"Gemini study plan generation failed: {e}")

    # Fallback response
    return {
        "overview": "Simulated Study Plan. You need to focus on foundational topics highlighted in your recent attempts.",
        "days": [
            { "day": 1, "topic": "Review Incorrect Answers", "tasks": ["Go through the last exam", "Identify patterns"] },
            { "day": 2, "topic": "Core Fundamentals", "tasks": ["Read textbook chapter 1", "Solve 5 easy problems"] },
            { "day": 3, "topic": "Advanced Application", "tasks": ["Practice coding exercises", "Review Edge Cases"] },
            { "day": 4, "topic": "Mock Test", "tasks": ["Take a new mock exam", "Evaluate score"] }
        ]
    }


def get_mock_questions(req: ExamGenerateRequest) -> Dict[str, Any]:
    """
    Programmatic high-quality question generator fallback.
    """
    topic_clean = req.topic.lower()
    subject_clean = req.subject.lower()
    
    questions = []
    
    # MCQ mock question
    if "MCQ" in req.question_types:
        questions.append(
            AIQuestionStructure(
                text=f"Which of the following best describes the primary advantage of utilizing {req.topic} in {req.subject}?",
                type="MCQ",
                options=[
                    f"It significantly reduces the complexity of {req.topic}.",
                    f"It provides a scalable architecture for {req.subject}.",
                    f"It is the only valid methodology for {req.topic}.",
                    f"None of the above."
                ],
                correct_answer="B",
                explanation=f"When analyzing {req.topic}, scalability and efficient structuring are often the primary advantages highlighted in modern {req.subject}.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Core Concept"],
                marks=4.0,
                bloom_level="Understand"
            )
        )
        questions.append(
            AIQuestionStructure(
                text=f"In the context of {req.topic}, which principle is considered fundamentally idempotent?",
                type="MCQ",
                options=["State mutation", "Data traversal", "Idempotent resolution", "Cache validation"],
                correct_answer="C",
                explanation=f"For {req.topic}, ensuring operations yield the same result safely is key.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Advanced"],
                marks=4.0,
                bloom_level="Remember"
            )
        )
        
    # Coding mock question
    if "Coding" in req.question_types:
        questions.append(
            AIQuestionStructure(
                text=(
                    f"Write a comprehensive implementation or algorithm that effectively demonstrates {req.topic}. "
                    f"Ensure your solution adheres to the standard conventions of {req.subject}."
                ),
                type="Coding",
                options=None,
                correct_answer=(
                    f"def solve_{req.topic.replace(' ', '_').lower()}():\n"
                    f"    # TODO: Implement core logic for {req.topic}\n"
                    f"    pass"
                ),
                explanation=f"A standard implementation involves initializing the state and processing the constraints of {req.topic}.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Implementation"],
                marks=10.0,
                bloom_level="Create"
            )
        )
        
    # Theory / subjective mock question
    if "Theory" in req.question_types or ("Theory" not in req.question_types and len(questions) < req.num_questions):
        questions.append(
            AIQuestionStructure(
                text=f"Explain the primary differences between various approaches to {req.topic}. Compare them in terms of efficiency, readability, and modern {req.subject} standards.",
                type="Theory",
                options=None,
                correct_answer=(
                    f"The foundational approach to {req.topic} focuses on structural integrity, "
                    f"whereas modern {req.subject} methodologies prioritize rapid execution and adaptability."
                ),
                explanation=f"A complete answer should address both historical and modern perspectives on {req.topic}.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Theory"],
                marks=8.0,
                bloom_level="Analyze"
            )
        )
        
    # True/False mock question
    if "TrueFalse" in req.question_types:
        questions.append(
            AIQuestionStructure(
                text=f"Under the hood, {req.topic} is implemented purely as a continuous block of memory, preventing any arbitrary modifications.",
                type="TrueFalse",
                options=["True", "False"],
                correct_answer="False",
                explanation=f"While {req.topic} maintains structure, modern systems almost always allow dynamic expansion and modification in {req.subject}.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Fundamentals"],
                marks=2.0,
                bloom_level="Understand"
            )
        )
        
    # Fill in the blank mock question
    if "FillInBlank" in req.question_types:
        questions.append(
            AIQuestionStructure(
                text=f"The specialized process of caching or optimizing calculations specifically for {req.topic} is called ____________.",
                type="FillInBlank",
                options=None,
                correct_answer="memoization",
                explanation=f"Caching expensive operations is universally known as memoization, heavily utilized in {req.topic}.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic, "Optimization"],
                marks=3.0,
                bloom_level="Remember"
            )
        )

    # Fallback to a generic text question if no types matched or questions list is empty
    if not questions:
        questions.append(
            AIQuestionStructure(
                text=f"Explain the core principles of {req.topic} in the context of {req.subject}.",
                type="Theory",
                options=None,
                correct_answer=f"The student should demonstrate a foundational understanding of {req.topic}.",
                explanation=f"A general subjective question since no specific mock question types matched.",
                difficulty=req.difficulty,
                topic=req.topic,
                tags=[req.topic],
                marks=5.0,
                bloom_level="Understand"
            )
        )

    # Trim/pad to requested number of questions
    final_questions = questions[:]
    variant_number = 1
    while len(final_questions) < req.num_questions:
        clone = questions[(len(final_questions) - len(questions)) % len(questions)].model_copy()
        if clone.type == "MCQ":
            mcq_variants = [
                (
                    f"Which operation is most appropriate when working with {req.topic}?",
                    ["A", "B", "C", "D"],
                    "A",
                    f"Selecting the operation that directly addresses the {req.topic} task is the most efficient choice.",
                ),
                (
                    f"Which property should a reliable {req.topic} implementation preserve?",
                    ["Unbounded duplication", "Correctness and consistency", "Random ordering", "Unused storage"],
                    "B",
                    f"Correctness and consistency are essential properties of a reliable {req.topic} implementation.",
                ),
                (
                    f"Which consideration improves the scalability of {req.topic} solutions?",
                    ["Ignoring input size", "Using unnecessary copies", "Choosing suitable time and space trade-offs", "Removing validation"],
                    "C",
                    f"Suitable time and space trade-offs allow {req.topic} solutions to scale with larger inputs.",
                ),
            ]
            text, options, correct, explanation = mcq_variants[(variant_number - 1) % len(mcq_variants)]
            clone.text = text
            clone.options = options
            clone.correct_answer = correct
            clone.explanation = explanation
        elif clone.type == "Theory":
            theory_variants = [
                (
                    f"Explain how the choice of representation affects the efficiency of {req.topic}.",
                    f"A complete answer should compare representations for {req.topic}, including their time and space trade-offs.",
                ),
                (
                    f"Describe two practical applications of {req.topic} and explain why each is suitable.",
                    f"A complete answer should connect {req.topic} to practical applications and justify the design choice.",
                ),
                (
                    f"Analyze the main limitations of common {req.topic} approaches and suggest improvements.",
                    f"A complete answer should identify limitations of {req.topic} approaches and propose technically justified improvements.",
                ),
            ]
            text, explanation = theory_variants[(variant_number - 1) % len(theory_variants)]
            clone.text = text
            clone.correct_answer = explanation
            clone.explanation = explanation
        else:
            clone.text = f"{clone.text} (Practice question {variant_number})"
        variant_number += 1
        final_questions.append(clone)
    
    final_questions = final_questions[:req.num_questions]
    
    # Convert Pydantic objects to dicts to match LLM json.loads behavior
    return {
        "title": f"Exam Paper - {req.topic} ({req.difficulty})",
        "description": f"AI-Generated quiz testing concepts in {req.subject} / {req.topic}. Designed for {req.difficulty} level.",
        "questions": [q.model_dump() for q in final_questions]
    }
