# LogPilot AI
> AI-Powered Bug Diagnosis, Context Retrieval & Safe Logging Remediation Platform

LogPilot AI combines **deterministic Python AST static analysis**, **multi-file codebase context retrieval**, **AI-assisted root-cause diagnosis**, **surgical unified-diff patch synthesis**, **ephemeral container sandbox validation**, and a **human-in-the-loop review workflow** inside a unified Next.js + FastAPI monorepo.

---

## Core Capabilities

- **Deterministic AST Code Scanner (`LP001`–`LP005`)**: Detects empty `except` blocks (`pass`/`...`), bare `except:` clauses, swallowed exceptions, unlogged fallbacks, and risky unlogged operations without false positives on properly logged handlers.
- **Codebase Context Retrieval (`app/retrieval`)**: Indexes enclosing Python projects via AST to extract module imports, project logging conventions (`logging.getLogger`, `structlog`, `loguru`), enclosing symbol signatures, cross-file callers, and related test files with automatic secret redaction.
- **Stateful Agentic Orchestration (`app/agent`)**: Executes a `StateGraph` remediation pipeline (`retrieve_context` -> `diagnose_finding` -> `synthesize_patch` -> `verify_patch` -> self-healing `refine_patch` loop -> `sandbox_check` -> `human_review_gate`).
- **Safe Logging Patch Engine (`app/patch`)**: Synthesizes minimal unified diffs, validates syntax in-memory via `ast.parse`, detects concurrent edits with SHA-256 file fingerprints, and never mutates files on disk without explicit human approval.
- **Isolated Sandbox Test Runner (`app/sandbox`)**: Clones target projects into disposable workspaces and executes tests inside hardened Docker containers (`--network none`, `--read-only`, `--cap-drop ALL`, memory/CPU/PID quotas, timeout kill switch).
- **Async Persistence & History (`app/db`)**: SQLAlchemy 2.0 async ORM supporting zero-setup SQLite (`aiosqlite`) locally and PostgreSQL (`asyncpg`) in production.

---

## Architecture Overview

```
LogpilotAi/
├── apps/
│   └── web/                        # Next.js 16 (App Router, TypeScript, Tailwind CSS v4)
│       ├── src/app/api/            # BFF proxy routes (/api/scan, /api/diagnose, /api/patch/*, /api/sandbox/*, /api/agent/*, /api/retrieval/*)
│       ├── src/components/         # Interactive dashboard, findings explorer, diff viewer, agent trace panel
│       └── Dockerfile              # Multi-stage standalone production build
├── services/
│   └── analyzer/                   # FastAPI Python 3.13 microservice
│       ├── app/
│       │   ├── api/v1/             # REST endpoints (/health, /scan, /diagnose, /patch, /sandbox, /retrieval, /agent, /projects, /history)
│       │   ├── scanner/            # AST visitor & CodeScanner engine
│       │   ├── retrieval/          # AST symbol indexer & context retriever
│       │   ├── diagnosis/          # Mock & OpenAI diagnosis providers + secret redaction
│       │   ├── patch/              # Patch generator, AST dry-run, unified diff, state machine
│       │   ├── sandbox/            # Disposable workspace & hardened Docker test runner
│       │   ├── agent/              # LangGraph-style StateGraph orchestrator
│       │   └── db/                 # Async SQLAlchemy ORM models & repositories
│       ├── tests/                  # 148 automated pytest unit & integration tests
│       └── Dockerfile              # Non-root Python 3.13 container image
├── examples/
│   └── buggy-python-project/       # Sample Python codebase with intentional logging anti-patterns + tests
├── docs/
│   ├── LEARNING_NOTES.md           # Engineering concepts & Architecture Decision Records (ADRs)
│   └── PROGRESS.md                 # Milestone checklist & test verification log
├── .github/workflows/ci.yml        # GitHub Actions CI pipeline
└── docker-compose.yml              # Full stack: PostgreSQL 16 + FastAPI Analyzer + Next.js Web
```

---

## Quickstart Guide

### Option A: Docker Compose Full Stack (Recommended for Demo)

```bash
docker compose up --build
```

- **Web Dashboard**: [http://localhost:3000](http://localhost:3000)
- **Analyzer Swagger Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **PostgreSQL 16**: `localhost:5432` (database `logpilot`)

> Try scanning `examples/buggy-python-project` from the dashboard, then click **Auto-Investigate with Agent** on any finding to trace retrieval, diagnosis, and unified diff synthesis.

---

### Option B: Local Development (Windows PowerShell)

#### 1. Python Analyzer Service (`services/analyzer`)
```powershell
python -m venv services/analyzer/.venv
.\services\analyzer\.venv\Scripts\pip install -r services\analyzer\requirements.txt

# Run all 148 backend tests
.\services\analyzer\.venv\Scripts\pytest -c services\analyzer\pytest.ini services\analyzer\tests

# Start FastAPI dev server (uses local SQLite by default)
.\services\analyzer\.venv\Scripts\uvicorn app.main:app --reload --port 8000 --app-dir services/analyzer
```

#### 2. Next.js Web Application (`apps/web`)
```powershell
npm --prefix apps/web install
npm --prefix apps/web run lint
npm --prefix apps/web run build
npm --prefix apps/web run dev
```

---

## Key API Endpoints

| Service | Method & Path | Purpose |
| :--- | :--- | :--- |
| Analyzer | `GET /api/v1/health` | Service health & active provider checks |
| Analyzer | `POST /api/v1/scan` | Run deterministic AST scan and persist findings |
| Analyzer | `POST /api/v1/retrieval/context` | Index project symbols, callers, logger style, and tests |
| Analyzer | `POST /api/v1/diagnose` | Generate AI or deterministic mock root-cause diagnosis |
| Analyzer | `POST /api/v1/patch/generate` | Propose minimal unified diff with in-memory AST check |
| Analyzer | `POST /api/v1/patch/action` | Approve, reject, or validate a proposed patch |
| Analyzer | `POST /api/v1/sandbox/run` | Execute tests for a patch inside an isolated Docker container |
| Analyzer | `POST /api/v1/agent/orchestrate` | Run full Retrieval -> Diagnosis -> Patch -> Verify workflow |
| Analyzer | `GET /api/v1/history/scans` | Browse persisted scan history |

---

## Milestones Summary

| Milestone | Description | Status |
| :--- | :--- | :--- |
| **Milestone 0** | Inspection & Foundation Planning | Completed ✅ |
| **Milestone 1** | Monorepo Setup & Service Health Mesh | Completed ✅ |
| **Milestone 2** | Python AST Static Code Scanner & Buggy Project | Completed ✅ |
| **Milestone 3** | Scan Dashboard & Finding Inspector | Completed ✅ |
| **Milestone 4** | Configurable AI Provider & Root Cause Diagnosis | Completed ✅ |
| **Milestone 5** | Safe Logging Patch Generation & Human Review | Completed ✅ |
| **Milestone 6** | Sandboxed Execution & Patch Validation | Completed ✅ |
| **Milestone 7** | Async Persistence & Project History | Completed ✅ |
| **Milestone 8** | Retrieval & Stateful Agent Orchestration | Completed ✅ |
| **Milestone 9** | CI/CD, Containerization & Portfolio Demo | Completed ✅ |
