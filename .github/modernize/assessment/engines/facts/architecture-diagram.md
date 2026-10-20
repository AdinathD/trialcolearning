# Architecture Diagram

ExamForge is a Next.js and FastAPI educational platform. It combines role-based assessment workflows, AI-assisted question generation and evaluation, RAG document retrieval, analytics, assignments, and live score updates.

## Application Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
~~~mermaid
flowchart TD
    subgraph ClientLayer["Client Layer"]
        Browser["Next.js Web Application"]
        StudentUI["Student Dashboard"]
        FacultyUI["Faculty Dashboard"]
        ExamUI["Exam and Result Pages"]
    end
    subgraph AppLayer["Application Layer"]
        FastAPI["FastAPI REST API"]
        Auth["JWT Authentication"]
        ExamAPI["Exam and Attempt APIs"]
        AssignmentAPI["Assignment APIs"]
        AnalyticsAPI["Analytics APIs"]
        RAGAPI["RAG Document APIs"]
        AIEngine["AI Evaluation and Generation"]
        Realtime["WebSocket Score Updates"]
    end
    subgraph DataLayer["Data Layer"]
        SQLAlchemy["SQLAlchemy ORM"]
        MySQL["MySQL Database"]
        VectorIndex[("Local Vector Index")]
        Uploads[("Local Upload Storage")]
    end
    subgraph ExternalLayer["External Services"]
        Gemini["Google Gemini API"]
        OpenAI["OpenAI API"]
        Stripe["Stripe Checkout"]
    end

    Browser -->|"HTTP and WebSocket"| FastAPI
    StudentUI -->|"student actions"| ExamAPI
    FacultyUI -->|"faculty actions"| ExamAPI
    ExamUI -->|"attempt and result actions"| ExamAPI
    FastAPI -->|"protects requests"| Auth
    FastAPI --> ExamAPI
    FastAPI --> AssignmentAPI
    FastAPI --> AnalyticsAPI
    FastAPI --> RAGAPI
    ExamAPI -->|"generate and evaluate"| AIEngine
    AssignmentAPI -->|"evaluate answers"| AIEngine
    AnalyticsAPI -->|"reads stored metrics"| SQLAlchemy
    RAGAPI -->|"retrieve context"| VectorIndex
    RAGAPI -->|"save source files"| Uploads
    AIEngine -->|"primary provider"| Gemini
    AIEngine -->|"fallback provider"| OpenAI
    ExamAPI -->|"broadcast scores"| Realtime
    ExamAPI --> SQLAlchemy
    AssignmentAPI --> SQLAlchemy
    Auth --> SQLAlchemy
    SQLAlchemy -->|"SQL queries"| MySQL
    FastAPI -->|"subscription checkout"| Stripe
~~~

### Technology Stack Summary

| Layer | Technology | Version | Purpose |
|---|---|---:|---|
| Frontend | Next.js | 13.4.19 | React application routing and rendering |
| Frontend | React | 18.2.0 | Interactive dashboards and exam workflows |
| Frontend | TypeScript | 5.1.3 | Client-side type checking |
| Frontend | Recharts | 2.7.2 | Student and faculty performance charts |
| Backend | Python FastAPI | requirements range | REST API, dependency injection, and OpenAPI docs |
| Backend | Pydantic | 2.x | Request, response, and AI payload validation |
| Backend | SQLAlchemy | 2.x | ORM and database access |
| Database | MySQL with PyMySQL | runtime configured | Users, exams, questions, attempts, assignments, and analytics data |
| Authentication | JWT with python-jose | requirements range | Stateless access tokens and role checks |
| AI | Google Gemini | runtime configured | Exam generation, subjective evaluation, and mastery analysis |
| AI fallback | OpenAI | runtime configured | Alternate provider when configured |
| Documents | pypdf and python-docx | requirements range | PDF and DOCX text extraction |
| Realtime | FastAPI WebSocket | FastAPI | Score update broadcasts |
| Payments | Stripe integration | runtime configured | Subscription checkout and webhook placeholder |

### Data Storage and External Services

The MySQL database is the source of truth for users, exams, questions, attempts, answers, assignments, submissions, mastery results, diagnostic feedback, and leaderboard records. Uploaded documents and submission files are stored on local disk. RAG chunks and optional embeddings are serialized to `backend/uploads/vector_index.json`. Gemini is the primary AI provider when configured; OpenAI is an optional fallback. Stripe is used by the subscription endpoints, while score updates use an in-process WebSocket manager.

### Key Architectural Decisions

- FastAPI routers separate authentication, exams, assignments, analytics, RAG, subscriptions, study plans, classrooms, and WebSocket concerns.
- The AI layer validates provider output with Pydantic and uses deterministic scoring and mock generation when providers are unavailable.
- Role checks are enforced in backend dependencies rather than relying only on frontend visibility.
- The frontend dashboard uses role-specific tab sections while retaining shared API and state handlers.

## Component Relationships

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
~~~mermaid
flowchart LR
    subgraph cPresentation["Presentation"]
        cDash["Dashboard Page"]
        cExamPage["Exam Taking Page"]
        cResult["Result Page"]
        cStudy["Study Plan Page"]
        cAPIClient["Axios API Client"]
    end
    subgraph cBusiness["Business Logic"]
        cAuthRouter["Auth Router"]
        cExamRouter["Exam Router"]
        cAssignmentRouter["Assignment Router"]
        cAnalyticsRouter["Analytics Router"]
        cRAGRouter["RAG Router"]
        cLLM["AI LLM Module"]
        cCodeEval["Code Evaluator"]
        cLeaderboard["Leaderboard Updater"]
    end
    subgraph cData["Data Access"]
        cDeps["Role Dependencies"]
        cSession["Database Session"]
        cModels["SQLAlchemy Models"]
        cSchemas["Pydantic Schemas"]
        cIndex["Vector Store Index"]
    end
    subgraph cInfrastructure["Infrastructure"]
        cSecurity["JWT Security"]
        cFiles["Upload and File Storage"]
        cWebSocket["WebSocket Manager"]
        cConfig["Settings Configuration"]
    end

    cDash -->|"calls"| cAPIClient
    cExamPage -->|"calls"| cAPIClient
    cResult -->|"calls"| cAPIClient
    cStudy -->|"calls"| cAPIClient
    cAPIClient -->|"REST requests"| cAuthRouter
    cAPIClient -->|"REST requests"| cExamRouter
    cAPIClient -->|"REST requests"| cAssignmentRouter
    cAPIClient -->|"REST requests"| cAnalyticsRouter
    cAPIClient -->|"REST requests"| cRAGRouter
    cAuthRouter -->|"checks"| cDeps
    cExamRouter -->|"checks"| cDeps
    cAssignmentRouter -->|"checks"| cDeps
    cAnalyticsRouter -->|"checks"| cDeps
    cDeps -->|"decodes token"| cSecurity
    cAuthRouter -->|"hash and token"| cSecurity
    cExamRouter -->|"validates"| cSchemas
    cAssignmentRouter -->|"validates"| cSchemas
    cExamRouter -->|"generates and evaluates"| cLLM
    cAssignmentRouter -->|"evaluates"| cLLM
    cExamRouter -->|"runs code tests"| cCodeEval
    cExamRouter -->|"updates points"| cLeaderboard
    cExamRouter -->|"broadcasts score"| cWebSocket
    cRAGRouter -->|"extracts files"| cFiles
    cRAGRouter -->|"indexes and searches"| cIndex
    cExamRouter -->|"queries"| cSession
    cAssignmentRouter -->|"queries"| cSession
    cAnalyticsRouter -->|"queries"| cSession
    cSession -->|"maps"| cModels
    cLLM -->|"uses settings"| cConfig
    cSession -->|"uses settings"| cConfig
~~~

### Component Inventory

| Component | Layer | Type | Responsibility |
|---|---|---|---|
| `DashboardPage` | Presentation | React page | Role-specific student and faculty dashboards, tabs, forms, and API actions |
| `ExamTakingPage` | Presentation | React page | Loads an attempt, records answers, handles navigation and submission |
| `ExamResultPage` | Presentation | React page | Displays marks, mastery, feedback, and downloadable result output |
| `StudyPlanPage` | Presentation | React page | Requests and displays personalized study plans |
| `api.ts` | Presentation | Axios client | Adds the JWT token and handles unauthorized responses |
| `auth.py` | Business Logic | FastAPI router | Registration, login, current-user response, and token issuance |
| `exams.py` | Business Logic | FastAPI router | Exam CRUD, attempts, grading, evaluation, uploads, and leaderboard updates |
| `assignments.py` | Business Logic | FastAPI router | Assignment creation, listing, submission, and AI evaluation |
| `analytics.py` | Business Logic | FastAPI router | Student progress, faculty aggregates, mastery, completeness, and overdue alerts |
| `rag.py` | Business Logic | FastAPI router | Document upload, indexing, retrieval, and context-aware exam generation |
| `llm.py` | Business Logic | AI service module | Exam generation, response normalization, subjective grading, mastery analysis, and study plans |
| `code_evaluator.py` | Business Logic | Utility service | Executes coding submissions against test cases and calculates coding scores |
| `security.py` | Infrastructure | Security utility | Password hashing, JWT creation, JWT decoding, and password verification |
| `deps.py` | Data and security | FastAPI dependencies | Loads users from tokens and enforces Student, Teacher, and Admin permissions |
| `session.py` | Data Access | Database provider | Creates SQLAlchemy sessions and exposes the configured engine |
| `models.py` | Data Access | ORM model set | Maps users, exams, questions, attempts, answers, assignments, files, and audit records |
| `schemas.py` | Data Access | Pydantic schemas | Validates API inputs and serializes database responses |
| `rag_engine.py` | Data Access | Retrieval utility | Extracts text, chunks documents, searches chunks, and persists the local index |
| `ws.py` | Infrastructure | WebSocket manager | Tracks exam connections and broadcasts score updates |
| `config.py` | Infrastructure | Settings object | Loads database, API, upload, provider, and authentication configuration |

## Function Working Guide

### Authentication and authorization

| Function | File | Working |
|---|---|---|
| `register` | `backend/app/api/auth.py` | Validates a new user, hashes the password, stores the user, and returns account data |
| `login` | `backend/app/api/auth.py` | Verifies credentials and returns a signed JWT with role information |
| `get_current_user` | `backend/app/api/deps.py` | Decodes the bearer token and loads the matching database user |
| `get_current_teacher` | `backend/app/api/deps.py` | Rejects users who are not Teacher or Admin |
| `get_current_admin` | `backend/app/api/deps.py` | Rejects users who are not Admin |
| `create_access_token` | `backend/app/core/security.py` | Signs a token containing the user identity and expiration |
| `verify_password` | `backend/app/core/security.py` | Compares a plain password with its stored hash |
| `get_password_hash` | `backend/app/core/security.py` | Creates a secure password hash |

### Exam and answer workflow

| Function | File | Working |
|---|---|---|
| `generate_exam` | `backend/app/api/exams.py` | Requests AI questions, creates an exam, stores questions, and calculates maximum marks |
| `create_exam` | `backend/app/api/exams.py` | Stores manually supplied exam and question data |
| `list_exams` | `backend/app/api/exams.py` | Returns exams visible to the authenticated user |
| `get_exam` | `backend/app/api/exams.py` | Loads one exam and its questions |
| `start_exam_attempt` | `backend/app/api/exams.py` | Creates a student attempt for an exam |
| `submit_exam_attempt` | `backend/app/api/exams.py` | Grades objective answers, evaluates theory answers, stores answer records, calculates the total, and runs mastery analysis |
| `get_exam_attempt` | `backend/app/api/exams.py` | Returns an attempt subject to student ownership or faculty authorization |
| `evaluate_submission_faculty` | `backend/app/api/exams.py` | Re-evaluates a submitted attempt and refreshes mastery and diagnostics |
| `update_leaderboard_for_submission` | `backend/app/api/exams.py` | Updates XP, accuracy, and badges using the final score |
| `broadcast_score_update` | `backend/app/api/exams.py` | Sends a score event to connected live-exam clients |

### AI generation and evaluation

| Function | File | Working |
|---|---|---|
| `generate_exam_ai` | `backend/app/ai/llm.py` | Builds the exam prompt, calls Gemini or OpenAI, normalizes provider field names, validates the result, and falls back to mock questions |
| `_normalize_exam_payload` | `backend/app/ai/llm.py` | Maps provider names such as `question` and `points` into the internal question schema |
| `evaluate_subjective_answer_ai` | `backend/app/ai/llm.py` | Sends a theory answer and reference answer to the provider, validates score and feedback, and uses similarity fallback if needed |
| `analyze_submission_mastery_ai` | `backend/app/ai/llm.py` | Derives topic scores, concept understanding, mastery levels, learning gaps, remediation actions, and targeted feedback |
| `_mastery_result_payload` | `backend/app/ai/llm.py` | Converts the provider-safe topic list into the stored topic-keyed object |
| `generate_study_plan_ai` | `backend/app/ai/llm.py` | Generates a personalized plan from performance data |
| `execute_code_safely` | `backend/app/utils/code_evaluator.py` | Runs coding answers with limits and returns test-case results |
| `get_mock_test_cases` | `backend/app/utils/code_evaluator.py` | Supplies local test cases for supported coding topics |

### Assignments and analytics

| Function | File | Working |
|---|---|---|
| `create_assignment` | `backend/app/api/assignments.py` | Stores a faculty assignment and optional rubric |
| `list_assignments` | `backend/app/api/assignments.py` | Lists assignments available to the current role |
| `submit_assignment` | `backend/app/api/assignments.py` | Evaluates a student response, stores score and diagnostics, and returns the submission |
| `list_my_assignment_submissions` | `backend/app/api/assignments.py` | Returns the student's assignment history |
| `list_teacher_assignment_submissions` | `backend/app/api/assignments.py` | Returns faculty-visible assignment submissions |
| `get_student_analytics` | `backend/app/api/analytics.py` | Aggregates scores, history, weak topics, subject performance, feedback, and submissions |
| `get_teacher_analytics` | `backend/app/api/analytics.py` | Aggregates class metrics, topic mastery, completeness, overdue alerts, and submission roster |
| `get_global_leaderboard` | `backend/app/api/analytics.py` | Returns leaderboard records |

### RAG and document processing

| Function | File | Working |
|---|---|---|
| `upload_document` | `backend/app/api/rag.py` | Saves a PDF, DOCX, or TXT file, extracts text, chunks it, records metadata, and updates the local index |
| `list_uploaded_files` | `backend/app/api/rag.py` | Lists indexed file metadata |
| `generate_exam_from_document` | `backend/app/api/rag.py` | Retrieves matching chunks, passes context separately to the AI generator, and keeps the stored topic within the database limit |
| `extract_text_from_file` | `backend/app/utils/rag_engine.py` | Extracts text from supported document formats |
| `chunk_text` | `backend/app/utils/rag_engine.py` | Splits normalized text into searchable chunks |
| `VectorStoreIndex.add_chunks` | `backend/app/utils/rag_engine.py` | Adds chunks and file metadata to the index |
| `VectorStoreIndex.search` | `backend/app/utils/rag_engine.py` | Performs embedding search when available or keyword similarity fallback |
| `VectorStoreIndex.save` | `backend/app/utils/rag_engine.py` | Persists chunks, embeddings, and metadata to JSON |
| `VectorStoreIndex.load` | `backend/app/utils/rag_engine.py` | Restores the local index from JSON |

### Auxiliary API and platform functions

| Function | File | Working |
|---|---|---|
| `create_classroom` | `backend/app/api/classrooms.py` | Creates a teacher-owned classroom with a generated join code |
| `get_classrooms` | `backend/app/api/classrooms.py` | Lists classrooms visible to the current user |
| `join_classroom` | `backend/app/api/classrooms.py` | Adds a student to a classroom using its join code |
| `generate_join_code` | `backend/app/api/classrooms.py` | Creates a short classroom invitation code |
| `create_checkout_session` | `backend/app/api/subscriptions.py` | Starts the configured subscription checkout flow |
| `stripe_webhook_mock` | `backend/app/api/subscriptions.py` | Provides the current subscription webhook placeholder |
| `generate_study_plan` | `backend/app/api/study_plans.py` | Loads performance data and requests a personalized study plan |
| `get_db` | `backend/app/database/session.py` | Provides and closes a SQLAlchemy request session |
| `read_root` | `backend/app/main.py` | Reports API service status and documentation links |
| `seed_database` | `backend/app/main.py` | Creates missing schema columns and demo accounts at startup |
| `debug_exception_handler` | `backend/app/main.py` | Logs unhandled request errors and returns diagnostic HTTP output |
| `ConnectionManager` | `backend/app/api/ws.py` | Tracks WebSocket clients and sends exam score events |
| `generate_exam_pdf` | `backend/app/utils/pdf_generator.py` | Renders exam questions into a downloadable PDF |
| `cn` | `frontend/src/lib/utils.ts` | Merges conditional Tailwind class names |
| `fetchClassrooms` | `frontend/src/app/dashboard/classrooms/page.tsx` | Loads classroom membership data |
| `handleCreateClassroom` | `frontend/src/app/dashboard/classrooms/page.tsx` | Creates a classroom from the faculty form |
| `handleJoinClassroom` | `frontend/src/app/dashboard/classrooms/page.tsx` | Joins a classroom from the student form |
| `handleSubscribe` | `frontend/src/app/pricing/page.tsx` | Starts subscription checkout from the pricing page |

### Frontend handlers

| Function | File | Working |
|---|---|---|
| `fetchExams` | `frontend/src/app/dashboard/page.tsx` | Loads exams for the current dashboard |
| `fetchStudentAnalytics` | `frontend/src/app/dashboard/page.tsx` | Loads student metrics and diagnostics |
| `fetchTeacherAnalytics` | `frontend/src/app/dashboard/page.tsx` | Loads faculty aggregates and roster data |
| `fetchAssignments` | `frontend/src/app/dashboard/page.tsx` | Loads assignments and role-specific submissions |
| `handleGenerateExam` | `frontend/src/app/dashboard/page.tsx` | Sends the normal AI exam-generation request |
| `handleRAGGenerate` | `frontend/src/app/dashboard/page.tsx` | Sends the selected indexed document and generation parameters |
| `handleFileUpload` | `frontend/src/app/dashboard/page.tsx` | Uploads and indexes faculty study material |
| `handleSubmitAssignment` | `frontend/src/app/dashboard/page.tsx` | Submits a student's written assignment |
| `handleStudentUploadSubmission` | `frontend/src/app/dashboard/page.tsx` | Uploads a student's PDF, DOCX, or TXT submission |
| `handleFacultyTriggerEvaluation` | `frontend/src/app/dashboard/page.tsx` | Requests a faculty re-evaluation and refreshes analytics |
| `handleStartExam` | `frontend/src/app/dashboard/page.tsx` | Creates an attempt and navigates to the exam |
| `handleSubmitExam` | `frontend/src/app/exam/[id]/page.tsx` | Sends answers and navigates to the result |
| `fetchResultDetails` | `frontend/src/app/result/[id]/page.tsx` | Loads the stored evaluation report |
| `handleDownloadPDF` | `frontend/src/app/result/[id]/page.tsx` | Generates a client-side result PDF |

## Working and Verification Notes

The score and mastery values are data-backed. Objective scores are calculated from stored question marks and submitted answers. Theory scores come from the configured AI provider or the deterministic similarity fallback. Topic mastery is calculated from each topic's earned and total marks, while subject metrics and learning gaps are aggregated from persisted attempt and assignment records.

The frontend build has been validated with `npm run build`, and backend modules have been validated with Python compilation. The build still reports an unrelated warning that the installed `debug` dependency cannot resolve `supports-color`; this warning does not prevent the application from building.

Document uploads are stored and indexed, but uploaded exam-answer documents are not automatically mapped back to individual exam questions. Direct exam answers and typed assignments are evaluated automatically; document submissions remain available for faculty review and re-evaluation.
