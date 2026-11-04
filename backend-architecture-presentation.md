# ExamForge Backend Architecture

This document gives a simple, presentation-ready view of how the ExamForge backend works. The backend is a FastAPI application that authenticates users, manages exams and assignments, evaluates answers, generates AI content, retrieves RAG context, and stores results.

## Simple Backend Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
~~~mermaid
flowchart TD
    Client["Web Client"] -->|"HTTP requests and WebSocket connections"| API["FastAPI Application"]

    subgraph Gateway["Backend Entry and Security"]
        API
        CORS["CORS Middleware"]
        Auth["JWT Authentication"]
        Roles["Role Checks"]
    end

    subgraph Routes["API Routers"]
        Exam["Exam and Attempt Router"]
        Assignment["Assignment Router"]
        Analytics["Analytics Router"]
        RAG["RAG Router"]
        Other["Auth Classroom Study Plan and Subscription"]
    end

    subgraph Services["Processing Services"]
        AI["AI Generation and Evaluation"]
        Code["Safe Code Evaluation"]
        Retrieval["Document Parsing and Retrieval"]
        Live["WebSocket Score Updates"]
    end

    subgraph Storage["Storage"]
        ORM["SQLAlchemy ORM"]
        DB[("Database")]
        Files[("Uploaded Files")]
        Index[("Local RAG Index")]
    end

    Provider["Gemini or OpenAI"] -->|"AI response"| AI
    API --> CORS
    CORS --> Auth
    Auth --> Roles
    Roles --> Routes
    Exam -->|"create and submit"| AI
    Exam -->|"run coding tests"| Code
    Exam -->|"broadcast results"| Live
    Assignment -->|"evaluate answers"| AI
    RAG -->|"parse and search"| Retrieval
    Retrieval --> Files
    Retrieval --> Index
    Analytics -->|"read stored metrics"| ORM
    Exam --> ORM
    Assignment --> ORM
    Other --> ORM
    ORM --> DB
    AI -->|"provider call"| Provider
    Live -->|"score event"| Client
~~~

## How a Request Works

1. **The client sends a request.** The Next.js application calls an endpoint such as `/api/v1/exams`, `/api/v1/assignments`, or `/api/v1/analytics`.
2. **FastAPI receives the request.** `backend/app/main.py` creates the application, enables CORS, registers routers, and exposes `/docs` and `/redoc`.
3. **Authentication runs.** Protected endpoints decode the JWT token and load the current user. Passwords are stored as bcrypt hashes; passwords are never stored in plain text.
4. **Role authorization runs.** Dependencies restrict operations to the correct role. For example, faculty actions require a teacher or administrator, while students can access their own attempts and results.
5. **The router validates input.** Pydantic schemas validate request fields and define the response shape.
6. **Business processing runs.** The selected router creates an exam, records an answer, evaluates a submission, retrieves analytics, or processes a document.
7. **The result is persisted.** SQLAlchemy writes users, exams, questions, attempts, assignments, scores, mastery data, and feedback to the database.
8. **The API returns the result.** The frontend displays the response. Exam score events can also be sent through the WebSocket manager.

## Main Backend Areas

| Area | Main location | Working responsibility |
|---|---|---|
| Application startup | [`backend/app/main.py`](../../../../../backend/app/main.py) | Creates the FastAPI app, configures CORS, initializes tables, performs startup schema checks, seeds demo users, and registers routers. |
| Configuration | [`backend/app/core/config.py`](../../../../../backend/app/core/config.py) | Loads database, JWT, upload, and AI provider settings from environment variables or defaults. |
| Database access | [`backend/app/database/session.py`](../../../../../backend/app/database/session.py) | Creates the SQLAlchemy engine and provides one database session per request. |
| Authentication | [`backend/app/api/auth.py`](../../../../../backend/app/api/auth.py) and [`backend/app/core/security.py`](../../../../../backend/app/core/security.py) | Registers users, verifies bcrypt passwords, issues JWTs, and validates access tokens. |
| Exams | [`backend/app/api/exams.py`](../../../../../backend/app/api/exams.py) | Creates exams, stores questions, starts attempts, records answers, calculates marks, and returns results. |
| Assignments | [`backend/app/api/assignments.py`](../../../../../backend/app/api/assignments.py) | Creates assignments, accepts submissions, and stores assignment evaluation results. |
| Analytics | [`backend/app/api/analytics.py`](../../../../../backend/app/api/analytics.py) | Aggregates scores, topic mastery, concept-understanding percentages, learning-gap signals, and submission status. |
| RAG | [`backend/app/api/rag.py`](../../../../../backend/app/api/rag.py) and [`backend/app/utils/rag_engine.py`](../../../../../backend/app/utils/rag_engine.py) | Extracts PDF, DOCX, and text content, chunks it, stores a local index, retrieves relevant chunks, and supplies context to exam generation. |
| AI processing | [`backend/app/ai/llm.py`](../../../../../backend/app/ai/llm.py) | Calls the configured provider, normalizes provider output, evaluates subjective answers, generates exams, and calculates mastery diagnostics. |
| Coding evaluation | [`backend/app/utils/code_executor.py`](../../../../../backend/app/utils/code_executor.py) | Runs coding submissions against controlled test cases and returns the coding score. |
| Live updates | [`backend/app/api/ws.py`](../../../../../backend/app/api/ws.py) | Maintains WebSocket connections and broadcasts score events to connected clients. |
| Data models | [`backend/app/models/models.py`](../../../../../backend/app/models/models.py) | Defines users, exams, questions, attempts, answers, assignments, submissions, and diagnostic fields. |
| API schemas | [`backend/app/schemas/schemas.py`](../../../../../backend/app/schemas/schemas.py) | Defines typed request and response contracts used by FastAPI and Pydantic. |

## Core Working Flows

### 1. Exam creation

1. A faculty member submits exam settings.
2. The exam router validates the request.
3. The AI module generates questions when AI generation is selected.
4. Provider field variants are normalized into the internal exam schema.
5. The exam, questions, marks, difficulty, and metadata are saved in the database.
6. The generated exam is returned to the faculty interface.

### 2. Student submission and evaluation

1. The student submits answers for an active attempt.
2. Objective answers are compared with stored correct answers.
3. Coding answers are executed against controlled test cases.
4. Theory answers are evaluated by the configured AI provider when available.
5. If the provider is unavailable, deterministic score and text-similarity logic is used.
6. Earned marks and total marks are persisted.
7. Topic mastery and concept-understanding percentage are calculated from the stored scores.
8. Feedback and learning-gap signals are saved with the attempt.

### 3. RAG exam generation

1. Faculty uploads a PDF, DOCX, or text document.
2. The backend extracts text and divides it into searchable chunks.
3. Chunks and optional embeddings are saved in the local RAG index.
4. A generation request searches the index for relevant chunks.
5. Retrieved context is sent to the AI generator separately from the database topic field.
6. The generated questions are normalized and saved as a normal exam.

### 4. Analytics

1. Analytics endpoints query persisted attempts and assignment submissions.
2. The backend groups scores by student, subject, topic, and assignment.
3. It calculates aggregate marks, completion status, topic mastery, and concept metrics.
4. Diagnostic feedback and provisional status are returned to the faculty or student view.

## AI and Diagnostic Reliability

The backend distinguishes provider-backed analysis from deterministic fallback analysis:

- Provider-backed results are generated by Gemini or OpenAI and validated against the backend schemas.
- Fallback results are based on stored scores, token overlap, and similarity heuristics.
- Fallback results include `provisional`, `review_required`, and `learning_gaps_are_inferred` metadata.
- Fallback learning gaps are score-based signals for review; they are not presented as confirmed student-specific diagnoses.
- Uploaded submission files are currently stored with their metadata. They are not automatically converted into individual question answers for grading.

## Presentation Summary

**In one sentence:** The ExamForge backend receives authenticated requests through FastAPI, routes them to exam, assignment, analytics, or RAG services, uses AI and deterministic evaluators to process learning data, and persists the resulting scores and diagnostics in the database.

**Important implementation boundary:** Typed exam answers and assignment responses are automatically evaluated. PDF, DOCX, and TXT submission uploads are stored, but automatic extraction and question mapping for those files is not yet implemented.
