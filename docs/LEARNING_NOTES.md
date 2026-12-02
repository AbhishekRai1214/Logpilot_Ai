# LogPilot AI — Learning Notes & Architecture Decisions

This document captures core engineering concepts, architecture trade-offs, commands, and key takeaways as we develop LogPilot AI.

---

## Milestone 0: Environment & Foundation Planning

### Concepts Learned
1. **Monorepo Architecture**:
   - Monorepos host multiple applications (e.g. Next.js frontend) and microservices (e.g. FastAPI analyzer) in a single versioned repository.
   - Simplifies unified CI/CD, coordinated interface updates, and shared documentation.
2. **Deterministic Code Analysis vs. Probabilistic LLMs**:
   - *Deterministic analysis* (via AST) checks rigid grammatical syntax and structure without guesswork (e.g. "Is this except block empty?"). It produces 100% reproducible results for zero monetary cost.
   - *Probabilistic analysis* (via LLMs) understands semantic context and natural language (e.g. "What logical error caused this DivisionByZeroError?").
   - Rule of thumb: Always run deterministic checks first, feed high-value context to the LLM second.
3. **ASGI (Asynchronous Server Gateway Interface)**:
   - Modern standard for async Python web applications, enabling non-blocking I/O across thousands of concurrent requests.

---



## Milestone 1: Monorepo Setup & Service Health Checks

### Concepts Learned
1. **Python Virtual Environments (`venv`)**:
   - Python packages installed via `pip` are global by default on Windows/Linux. A `venv` creates an isolated directory containing its own Python binary and `site-packages`, preventing dependency collisions across projects.
2. **FastAPI & Pydantic V2**:
   - FastAPI leverages Pydantic for data validation, schema generation (OpenAPI), and type safety.
   - Using `BaseSettings` (`pydantic-settings`) guarantees that environment variables are strictly validated at application startup (failing fast if required variables are missing).
3. **BFF (Backend-For-Frontend) Pattern**:
   - Next.js Route Handlers act as a secure intermediary layer between the browser client and internal microservices (like FastAPI).
   - This ensures sensitive internal service URLs and backend tokens never leak directly to the client browser.
4. **CORS (Cross-Origin Resource Sharing)**:
   - Security mechanism implemented by browsers to restrict web applications running at one origin from requesting resources from a different origin unless explicitly permitted via HTTP headers (`Access-Control-Allow-Origin`).

### Useful Commands (Windows PowerShell)

#### Python Virtual Environment & FastAPI
```powershell
# Create virtual environment
python -m venv services/analyzer/.venv

# Activate virtual environment
.\services\analyzer\.venv\Scripts\Activate.ps1

# Install requirements
.\services\analyzer\.venv\Scripts\pip install -r services/analyzer/requirements.txt

# Run FastAPI dev server
.\services\analyzer\.venv\Scripts\uvicorn app.main:app --reload --port 8000 --app-dir services/analyzer

# Run analyzer tests
.\services\analyzer\.venv\Scripts\pytest services/analyzer/tests
```

#### Next.js Web App
```powershell
# Install Next.js dependencies
npm --prefix apps/web install

# Run Next.js dev server
npm --prefix apps/web run dev
```

---

## Milestone 2: Python AST Code Scanner & Rule Engine

### Concepts Learned
1. **Abstract Syntax Trees (AST)**:
   - Compilers convert raw source code into an AST before bytecode generation.
   - Python's built-in `ast` module (`import ast`) lets us inspect this structure without executing untrusted code or relying on fragile regex.
2. **`ast.NodeVisitor` Pattern**:
   - The Visitor pattern walks the tree hierarchically.
   - Subclassing `ast.NodeVisitor` and implementing methods like `visit_Try` or `visit_FunctionDef` allows us to isolate specific grammar constructs.
3. **Regex vs. AST for Code Analysis**:
   - *Regex fails* on multiline blocks, comments containing keywords, nested try/except blocks, string literals containing `except:`, and dynamic scope.
   - *AST succeeds* because it understands grammar, statement boundaries, and operator precedence natively.
4. **False-Positive Prevention**:
   - Not every function without a log is defective.
   - Our scanner only flags code where an exception is caught, but either silenced (`pass`, `...`), swallowed without re-raising or logging, or replaced with a silent fallback return.
   - If `logger.exception()` or `logger.warning()` is present, the handler is marked valid and zero findings are generated.

### Implemented Diagnostic Rules
- **LP001 (`EMPTY_EXCEPT`)** [Severity: HIGH]: Catches an exception but only executes `pass` or `...`.
- **LP002 (`BARE_EXCEPT`)** [Severity: HIGH]: Uses `except:` without an exception type, catching `SystemExit` and hiding syntax/runtime faults.
- **LP003 (`SWALLOWED_EXCEPTION`)** [Severity: CRITICAL]: Catches `Exception` or errors without re-raising or recording structured logs.
- **LP004 (`UNLOGGED_FALLBACK`)** [Severity: MEDIUM]: Returns a default/fallback value upon failure without recording why the primary operation failed.

---

## Milestone 3: Scan Dashboard & Findings Explorer

### Concepts Learned
1. **Full-Stack Schema Alignment**:
   - Defining matching TypeScript interfaces in `apps/web/src/types/scanner.ts` corresponding to Python Pydantic models in `services/analyzer/app/scanner/models.py`.
   - Guarantees complete end-to-end type safety between FastAPI and Next.js.
2. **Next.js BFF (Backend-For-Frontend) Proxying**:
   - `apps/web/src/app/api/scan/route.ts` wraps the call to FastAPI with abort controllers (`AbortController`) to prevent hanging connections (15s timeout).
   - Sanitizes and formats error messages if the Python service is offline, returning HTTP 502 Bad Gateway with actionable remediation tips.
3. **Interactive Code Evidence Presentation**:
   - Preserves whitespace and line numbering in code snippets for developers.
   - Provides multi-tier filtering (search query, severity pills) using React's `useMemo` for zero-lag client-side filtering across hundreds of findings.
4. **Resilient Developer UX**:
   - Quick-select presets (`examples/buggy-python-project`, `services/analyzer/app`) so developers and testers can audit code with a single click.
   - Loading skeletons and animated spinners (`lucide-react`) for non-blocking asynchronous UI updates.

---

## Architecture Review & Hardening Pass

### Concepts Learned & Security Hardening
1. **Path Traversal Defense (`relative_to` containment check)**:
   - Untrusted users can pass malicious strings like `../../../../Windows/System32` or `/etc/shadow`.
   - By resolving paths to absolute form (`Path.resolve()`) and validating `target.relative_to(allowed_root)`, Python raises `ValueError` if the target is outside the authorized boundary.
   - We map this to an immediate `HTTP 403 Forbidden` response.
2. **Denial-of-Service (DoS) Protection via Resource Limits**:
   - Compilers and AST parsers consume memory proportional to file size.
   - Added guards before parsing: `file_size > settings.MAX_FILE_SIZE_BYTES` (1MB limit) skips oversized files with a warning, and `MAX_FILES_PER_SCAN` (500 files) caps recursion breadth.
3. **AST Finding Deduplication Hierarchy**:
   - A single AST exception block like `except: return 0` could naively trigger multiple overlapping rules (`LP002` bare except, `LP003` swallowed except, and `LP004` unlogged fallback).
   - Solved using a **Priority Decision Tree**:
     - *Priority 1*: `LP001` (Empty block — most specific diagnostic).
     - *Priority 2*: `LP002` (Bare except — catches critical system signals).
     - *Priority 3*: `LP003` (Swallowed exception without logging or re-raise).
     - *Priority 4*: `LP004` (Unlogged fallback return).
   - This ensures each AST node generates exactly **one primary, high-value finding**.
4. **Contract Modernization & Certainty Classification**:
   - Added `scan_id` (UUID4) and `status` (`completed`, `failed`, `partial`) to prepare for future asynchronous background jobs.
   - Added `confidence: "certain"` to distinguish deterministic AST grammar findings from future probabilistic AI guesses.

---

## Milestone 4: Configurable AI Provider & Root Cause Diagnosis

### Concepts Learned
1. **Deterministic Mock vs. Probabilistic LLM Provider Separation**:
   - Built a provider abstraction (`DiagnosisProvider` base class) with pluggable implementations (`MockDiagnosisProvider`, `OpenAIDiagnosisProvider`).
   - The mock provider yields instant, reproducible, zero-cost diagnoses for offline development and CI test suites without flaky network dependencies.
2. **Defensive Secret Redaction**:
   - Before source excerpts or evidence snippets are dispatched to external LLMs or stored, a redaction sanitizer scrubs sensitive patterns:
     - OpenAI / Cloud API keys (`sk-...`, `AKIA...`)
     - GitHub Personal Access Tokens (`ghp_...`)
     - Bearer tokens (`Bearer eyJ...`)
     - Password assignments (`password = "..."`)
3. **Excerpt Bounding & Prompt Injection Mitigation**:
   - Unbounded source code injection can balloon token costs or trigger prompt injections.
   - Source context is bounded to a maximum of 40 lines and 1,000 characters, truncated with clear indicators.
4. **BFF Proxying with Interactive Drawer UX**:
   - Next.js Route Handler `/api/diagnose` proxies requests securely to FastAPI.
   - Interactive slide-over drawer displays root-cause summaries, evidence analysis, recommended actions, and confidence indicators.

---

## Milestone 5: Safe Logging Patch Generation & Human Review

### Concepts Learned
1. **Surgical Patch Synthesis**:
   - Automated repair cannot guess arbitrary business logic, but it can safely insert structured logging and proper exception chaining (`except ZeroDivisionError as exc: logger.exception(...)`).
2. **In-Memory AST Dry-Run Syntax Validation**:
   - Every generated patch is applied in-memory and parsed via `ast.parse()` to guarantee syntactical correctness before presenting to developers.
   - Zero dynamic code execution is permitted during patch generation.
3. **Optimistic Locking via SHA-256 Fingerprints**:
   - Every patch proposal calculates a SHA-256 digest of the source file at proposal time.
   - If concurrent edits modify the underlying file before patch approval, fingerprint mismatch aborts the action to prevent corrupting developer changes.
4. **Unified Diff Generation & Human-in-the-Loop Review**:
   - Generates standard unified diffs (`--- a/...`, `+++ b/...`) with color-coded additions, deletions, and hunk headers.
   - Developers maintain explicit control through an approval state machine: `proposed` -> `approved` | `rejected` -> `validated`.

---

## Milestone 6: Sandboxed Execution & Patch Validation

### Concepts Learned
1. **Isolated Copy-on-Write Workspaces**:
   - Untrusted code or candidate patches must never run directly in the host repository.
   - The sandbox creates an isolated temporary directory, mirrors the repository structure, applies the candidate patch in isolation, and runs pytest test suites.
2. **Resource Throttling & Process Containment**:
   - Process execution is bounded by strict timeouts (configurable 10s–30s) and terminates tree processes via `taskkill /F /T` (Windows) or `process.kill()` to prevent runaway fork bombs.
   - Stdout and stderr streams are capped at 32KB to prevent memory exhaustion from verbose infinite loops.
3. **Security Audit & Environment Sanitization**:
   - Environment variables stripped of sensitive secrets before spawning child test runner processes.
   - Workspace boundaries strictly asserted to prevent directory escapes.

---

## Milestone 7: Persistence, SQLAlchemy Async ORM & Historical Scans

### Concepts Learned
1. **Async Database Engine & Connection Pooling**:
   - Utilized SQLAlchemy 2.0 Async (`create_async_engine`) with `async_sessionmaker`.
   - Dual-mode support: zero-configuration asynchronous SQLite (`aiosqlite`) for local development, and asynchronous PostgreSQL (`asyncpg`) for production.
2. **Repository Pattern for Data Access**:
   - Decoupled FastAPI route handlers from raw database SQL queries by encapsulating CRUD operations inside dedicated repositories:
     - `projects`: Multi-tenant organization and allowed workspace boundaries.
     - `scans`: Lifecycle tracking (`running` -> `completed` / `failed`) with execution duration and summary stats.
     - `findings`: Idempotent upserting with 4KB evidence bounding and scan associations.
     - `diagnoses`: Historical LLM and mock audit logs.
     - `patches` & `validations`: Full review status tracking and test run execution history.
3. **Best-Effort Non-Blocking Persistence**:
   - Scanner execution is never blocked by database outages: if database insertion fails, errors are logged and the scan report is still returned to the client seamlessly.
4. **FastAPI Lifespan Table Management**:
   - Database schema creation hook managed cleanly through FastAPI `lifespan(app)` context manager, initializing tables at startup and disposing connection pools on shutdown.

---

## Milestone 8: Codebase Context Retrieval & Agent Orchestration

### Concepts Learned
1. **Deterministic AST Codebase Retrieval**:
   - Instead of sending isolated single-line snippets to an LLM or patch synthesizer, the `CodebaseIndex` parses the enclosing Python project with `ast.parse` (zero code execution) to extract:
     - Module imports & project logging conventions (`logging.getLogger(__name__)`, `structlog`, `loguru`).
     - Enclosing function/method signatures and docstrings.
     - Cross-file caller references and candidate test files.
   - Nearest project root is inferred safely within `allowed_root` using marker files (`pyproject.toml`, `pytest.ini`, `setup.py`, `requirements.txt`).
2. **Stateful `StateGraph` Workflow Orchestration**:
   - Modeled after LangGraph's `StateGraph` architecture with explicit typed state (`AgentWorkflowState`), deterministic edges, conditional branching, and a `MAX_GRAPH_HOPS` infinite-loop guard.
   - Pipeline stages: `retrieve_context` -> `diagnose_finding` -> `synthesize_patch` -> `verify_patch` -> (`refine_patch` retry loop on dry-run mismatch) -> `sandbox_check` -> `human_review_gate`.
3. **Self-Healing Patch Refinement & Human-in-the-Loop Gate**:
   - If initial patch dry-run fails due to snippet mismatch, `refine_patch` re-aligns against exact on-disk lines and re-validates via `ast.parse` up to `max_repair_attempts`.
   - The graph always halts at `human_review_gate` (`awaiting_approval`) — unapproved patches never touch files on disk.

---

## Milestone 9: Containerization, CI/CD & Production Readiness

### Concepts Learned
1. **Multi-Stage Docker Builds & Non-Root Containers**:
   - Next.js uses `output: "standalone"` with a 3-stage `node:22-alpine` build (`deps` -> `builder` -> `runner`), reducing final image footprint and running as non-root `nextjs`.
   - FastAPI runs on `python:3.13-slim` under a dedicated `logpilot` system user with built-in `/api/v1/health` container health checks.
2. **Docker Compose Service Mesh & Boundary Preservation**:
   - `docker-compose.yml` orchestrates `postgres:16-alpine`, `analyzer`, and `web` with explicit healthcheck dependencies (`condition: service_healthy`) and `ALLOWED_BASE_DIR=/workspace` so security containment works identically inside containers.
3. **Automated CI Verification**:
   - GitHub Actions (`.github/workflows/ci.yml`) enforces backend `pytest` suites, frontend TypeScript (`tsc --noEmit`), ESLint (`npm run lint`), production Next.js build, and `docker compose config -q` validation on every push and PR.

---

## Architecture Decision Records (ADRs)

### ADR 001: Monorepo with Next.js (App Router) and FastAPI
- **Context**: Need a responsive dashboard for developers and a robust Python service for source code parsing, AST inspection, and AI workflows.
- **Decision**: Keep Next.js in `apps/web` and FastAPI in `services/analyzer`.
- **Consequence**: Clear separation between UI concerns and analytical processing. Contract testing (via schemas) ensures they stay synchronized.

### ADR 002: Fail-Fast Configuration via Pydantic Settings
- **Context**: Missing environment variables often cause runtime crashes in production after deployment.
- **Decision**: Use `pydantic-settings` to parse and validate all environment variables at boot time.
- **Consequence**: The service refuses to boot if configuration is invalid, providing immediate feedback during deployments.

### ADR 003: Safe AST Dry-Run Syntax Validation for Patches
- **Context**: AI-generated code patches risk introducing syntax errors or broken indentation into developer repositories.
- **Decision**: Validate every proposed code patch using `ast.parse` in-memory prior to developer review or disk writes.
- **Consequence**: Broken syntax is rejected at generation time with zero dynamic code execution risk.

### ADR 004: Copy-on-Write Workspace Sandbox for Patch Testing
- **Context**: Running pytest on candidate patches directly in the developer's source tree could corrupt active code or execute unwanted side effects.
- **Decision**: Clone target project files into an ephemeral workspace directory before patch execution.
- **Consequence**: Tests run in complete filesystem isolation and the workspace is safely destroyed afterwards.

### ADR 005: Async SQLAlchemy ORM with Pluggable Drivers (SQLite / PostgreSQL)
- **Context**: Developers need zero-dependency local setup, while production environments require robust concurrent relational storage.
- **Decision**: Use SQLAlchemy 2.0 with asynchronous drivers (`aiosqlite` for local dev, `asyncpg` for production).
- **Consequence**: Zero configuration needed to run locally out-of-the-box, with seamless production deployment to PostgreSQL.
