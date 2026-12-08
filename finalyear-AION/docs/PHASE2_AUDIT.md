# AION Phase II: Audit, Gap Analysis and Implementation Plan

Audit date: 5 December 2026. Repository state: `main` at `72bf7cc` plus the
uncommitted work in progress (research workflow and related edits), which
was preserved.

## 1. Baseline (before any Phase II change)

| Check | Command | Result |
|---|---|---|
| Backend unit tests | `python -m pytest -q tests/unit` | **20 passed**, 0 failed (Python 3.11.5 in `.venv`) |
| Frontend type check | `npx tsc --noEmit` | passed (0 errors) |
| Frontend build | `npx vite build` | passed (167 kB JS) |
| Frontend lint | none | **no linter configured** |
| Integration / security tests | none | `tests/integration` and `tests/security` did not exist |

Baseline test-isolation problems:

* The unit tests wrote to the **real `database/aion.db`** (which is also tracked in git).
* `test_file_agent.py` created files in the user's **real `~/Downloads/AION_Project`**.
* The README says Python 3.12+, but the venv runs 3.11.5. Python 3.11 is used and supported.

## 2. Implementation status by module

| Module | Status | Notes |
|---|---|---|
| FastAPI app, REST + WebSocket | Implemented | |
| GoalInterpreter | Partial | Mostly keyword rules. The LLM path makes one attempt with no correction retry. No conversation context or reference resolution. |
| TaskPlanner | Partial | Was a capability list only. No dependency graph, conditions, parallelism, timeouts or replanning. |
| AutomationExecutor | Partial, had bugs | Sequential only. See bugs B1–B4. |
| FileAgent / FileOperations | Implemented | Real pathlib/shutil operations with verification. Delete was permanent (`rmtree`). |
| BrowserAgent | Partial | Search and open work. `download_file` only opens the page and downloads nothing. |
| ApplicationAgent | Partial | Opens 5 known apps only. No running-app checks, file associations or closing. |
| ResearchReportAgent + workflow | Implemented | Bing excerpts, PDF output, permission pause. No DOCX, full-text extraction or source scoring. |
| LearningEngine | Not working as intended | See bug B5. |
| ContextEngine | Minimal | Reports the OS, working directory and running process names only. |
| RecoveryEngine | Minimal | Handles a few path cases. No undo journal. |
| MemoryManager | Implemented | No conversation context. No privacy controls beyond preferences. |
| Desktop tray (pystray) | Partial | Opens the UI in a browser. No native window. |
| Voice | Missing | |
| Evaluation module | Missing | |
| Database migrations | Missing | Used `create_all` only, which never alters existing tables. |

## 3. Correctness bugs found

| ID | Bug | Impact | Status |
|---|---|---|---|
| B1 | The executor marked every agent result COMPLETED, even when the agent returned `{"status": "FAILED"}` | Failed operations were reported as successful | **Fixed (Stage 1)** |
| B2 | The README's Demo 1 goal matched the "create folder" rule before the PDF rule, so the files were never moved | Demo 1 did not work | **Fixed (Stage 1)** |
| B3 | `find_files` got an unknown `extension` argument, and the executor read `files` from the wrong key | The PDF move step was a no-op or crashed | **Fixed (Stage 1)** |
| B4 | Synchronous Playwright ran inside the asyncio event loop | Browser tasks run through workflows fail | **Fixed (Stage 1)**: agents run in a worker thread |
| B5 | The learning engine counts *task* executions, and every plan creates a new workflow row | A single 5-task run becomes a "learned" candidate, while repeated goals never accumulate | Open, Stage 2 |
| B6 | The delete rule matched the substring `rm` ("platform", "form", "information") | Harmless goals could produce delete plans | **Fixed (Stage 1)** with whole-word matching |
| B7 | The frontend compared `p.scope` against a backend field named `resource_path` | Permission prompts appeared every time | **Fixed** (the backend now returns both fields) |
| B8 | `AION_DB_URL` in `.env.example` is ignored | Misleading configuration | Open. Use `AION_DB_PATH`. |
| B9 | The browser executor scoped permissions by URL, but grants were made for `global` | Browser tasks were always denied | **Fixed**: one `browser_access` / `global` grant |

## 4. Security findings

| ID | Severity | Finding | Status |
|---|---|---|---|
| S1 | **Critical** | No `/api/file/*` endpoint checked permissions. Any caller could move or delete files anywhere outside the small protected list. | **Fixed**: all go through `SecurityGate` |
| S2 | **Critical** | No API authentication, and the file endpoints take query parameters, so **any web page** could send a "simple" cross-site POST (e.g. `/api/file/move`) without a CORS preflight | **Fixed**: Origin allowlist, per-launch session token, Host check |
| S3 | High | WebSockets had no Origin or token check (cross-site WebSocket hijacking) | **Fixed** |
| S4 | High | A move checked permission only on the destination, never the source | **Fixed** |
| S5 | High | `/workflow/execute` trusted an `approved: true` field in the request and never checked that approval was recorded | **Fixed**: requires a prior `/approve` (409 otherwise) |
| S6 | High | Delete confirmation existed only in the UI, and deletion was permanent `rmtree` | **Fixed**: server-side HIGH-risk confirmation and Recycle Bin |
| S7 | High | `FileAgent.execute` called `getattr(self, action)`, so any attribute could be invoked | **Fixed**: explicit allowlist |
| S8 | Medium | Protected directories were hardcoded `C:\...` strings, with no AppData, no AION database and no drive-root rules. Relative paths resolved against the backend's working directory. | **Fixed** |
| S9 | Medium | No junction or symlink handling. Deleting through a junction would act on its target. | **Fixed**: canonical resolution, and destructive actions on links are blocked |
| S10 | Medium | LLM-generated parameters were not validated (extra keys, names containing `..\`, arbitrary search-engine URLs) | **Fixed**: per-action parameter schema |
| S11 | Medium | No security audit trail | **Fixed**: `security_audit_events` table and `/api/security/audit` |
| S12 | Medium | Unit tests used the real database and real Downloads folder | **Fixed** |
| S13 | Low | `database/aion.db` is committed to git and can hold goals and paths | Open. **Needs your decision** (untrack it?) |
| S14 | Low | Webpage text reaches the LLM interpreter unsanitised (prompt injection) | Partly mitigated: the LLM can only emit allowlisted actions that the gate re-checks. Explicit untrusted-content handling is Stage 2/3 work. |
| S15 | Info | Time-of-check/time-of-use between path validation and the file operation is not fully eliminated | Documented limitation |

## 5. Stage 1 report (completed 5 Dec 2026)

**Features implemented**
- **SecurityGate**: one enforcement point used by the executor, the planner (dry run) and the direct API.
  - Allowlisted actions only, and per-action parameter schemas.
  - Canonical paths with junction and symlink checks.
  - Protected system and application locations, AION's own database, drive roots, and top-level user folders.
  - Separate READ, WRITE and DELETE capabilities (`file_read`, `file_access`, `file_delete`).
  - Risk levels LOW, MEDIUM, HIGH and BLOCKED, with HIGH requiring confirmation.
  - Sensitive-file detection, and refusal of local and non-HTTP URLs.
  - An audit entry for every decision.
- **PermissionManager**: temporary grants with expiry, revocation by id, refusal of drive-root or protected grants, case-insensitive scope matching, and WRITE implying READ but never DELETE.
- **Local-session authorization**: per-launch token, Origin and Host checks, restricted CORS, and WebSocket tokens.
- **Recycle Bin deletion** by default. Permanent deletion only on explicit request.
- **Executor**:
  - Re-validates every task after `__from_task__` placeholders are filled with verified results.
  - Detects failure payloads.
  - Supports dependency-aware skipping and cancellation, with a single bounded retry after a successful recovery.
  - Sends progress events with real processed/total counts.
- **Planner**: per-task risk, blocked status, missing permissions, and duplicate or unknown dependency checks.
- **Database migrations** (`backend/memory/migrations.py`) with an automatic timestamped backup. Verified on a copy of the real database: 130 workflows, 209 executions and 13 grants preserved.
- **Frontend**: session token, server-reported missing permissions, a HIGH-risk confirmation passed to the server, temporary "allow once" grants (30 minutes), and honest per-task results.

**Tests executed**: `pytest tests/unit tests/security`: **52 passed, 0 failed, 0 skipped** (20 original and 32 new). The junction tests ran on Windows. The frontend type check and production build pass. A live smoke test against uvicorn checked the 401, 403 (foreign origin), 200 (preflight) and BLOCKED responses and the audit log.

**Intentional behaviour changes**:
1. Read-only actions now need `file_read` rather than `file_access`, so one planner test assertion was updated.
2. Delete operations need a separate `file_delete` grant plus confirmation.
3. API clients must send `X-AION-Token`.

## 6. Prioritised plan and acceptance criteria

| Stage | Dates | Scope | Acceptance criteria |
|---|---|---|---|
| 1 Security core | 5 Dec ✅ | as above | Done. Tests in `tests/security`. |
| 2 Interpretation, context and learning | 6–12 Dec | Conversation sessions table; references to verified results ("those files", "it"); clarification responses; LLM output validated against the gate's schema with at most 2 correction retries; explicit unsupported-goal responses. Learning by normalised signatures, counted per workflow run, with parameterised templates that you approve, edit, disable or delete. | The Demo 2 sequence (find, then combine, rename, open) resolves its references from the stored results of earlier tasks and never guesses a path. Repeating Demo 1 on 3 different folders produces exactly 1 candidate with source and destination parameters. A learned run is re-validated by the gate. |
| 3 Planning, recovery and undo | 12–16 Dec | Dependency graph, safe parallel execution of independent READ tasks, timeouts, conditional tasks; operation journal; undo for rename, move, created items and copies; recovery taxonomy (locked file, conflict, network, LLM). | A failed task triggers a bounded retry or a suggested alternative without duplicating side effects. Undo restores the exact prior state and is offered only for journalled reversible operations. |
| First review | 18–19 Dec | Demos 1, 2, 5 and 6 | |
| 4 Desktop and UI | 17–22 Dec | pywebview window, tray, global hotkey, single instance, launcher scripts; Assistant, Workflow Studio, Learned, Research, Memory, Security and Settings views | Starts with one command and needs no browser. Every button calls a real endpoint. |
| 5 Voice, research and documents | 22–25 Dec | Push-to-talk speech-to-text (Windows speech / optional local model), text-to-speech, DOCX output, local PDF/TXT summarisation, source scoring and deduplication | Demos 3, 4 and 8 |
| 6 System testing | 26 Dec–3 Jan | Integration, WebSocket and frontend tests | |
| 7 Evaluation | 4–10 Jan | Benchmark dataset, harness and CSV/JSON results with charts | Results are real measured values; anything not run is marked "not evaluated" |
| 8 Final validation | 11–12 Jan | Installation on a clean machine, all 8 demos | |

## 7. Decisions needed from you

1. **`database/aion.db` in git**: should it be untracked (`git rm --cached`)? That keeps your local data but stops committing it.
2. **Speech engine** (Stage 5): the Windows built-in engine (offline, no extra download) or a local Whisper model (more accurate, larger download).
3. **LLM provider**: keep OpenAI `gpt-4o-mini` as the default, or add a second provider?
