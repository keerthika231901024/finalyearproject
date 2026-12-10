# AION

Adaptive Goal-Oriented AI Operating Layer with Autonomous Workflow Learning

## Project Overview
AION is a Windows desktop AI operating layer that runs on top of Windows, not a replacement operating system. It combines a compact conversational assistant UI, least-privilege permission controls, and real automation engines for file, application, and browser workflows.

Primary interaction model:

1. Small AION tray/icon presence
2. Compact floating assistant
3. Natural-language goal input
4. Plan explanation and approval
5. Controlled execution through allowlisted actions
6. Verification, history, and learning updates

## Problem Statement
Most desktop automation tools are either script-heavy for technical users or opaque/noisy for non-technical users. AION addresses this by providing:

- Goal-first natural language interaction
- Explicit user approvals
- Capability-scoped permissions
- Multi-agent orchestration
- Persistent memory and workflow learning

## Proposed Solution
AION uses a backend orchestration engine and a lightweight frontend assistant:

- GoalInterpreter converts user intent to structured tasks.
- TaskPlanner validates order and required capabilities.
- PermissionManager enforces least privilege.
- AutomationExecutor routes tasks to specialized agents.
- RecoveryEngine handles common failures.
- SQLite memory stores workflows, executions, preferences, and learning stats.

## Architecture

### Backend
- FastAPI API + WebSocket progress stream
- Pydantic structured models
- SQLAlchemy SQLite persistence
- Agent-based controlled execution

### Frontend
- React + Vite + TypeScript
- Tailwind compact floating assistant UI
- Real-time workflow updates
- First-time onboarding conversation

### Desktop Integration
- Tray launcher via pystray (backend/desktop/tray_app.py)

## Core Modules
- Goal Agent and Interpreter: parse natural language safely
- Planner Agent and TaskPlanner: generate executable workflow plans
- File Agent: real pathlib/shutil operations
- Browser Agent: Playwright-based public web automation
- Application Agent: safe app launch with installed-app checks
- Memory Agent and MemoryManager: workflow/prefs persistence
- Recovery Agent and RecoveryEngine: failure handling and retries
- LearningEngine: repeated successful workflow detection
- ActionRegistry + Validator + PermissionManager: security boundaries

## Technology Stack
- Python 3.12+
- FastAPI
- Pydantic
- SQLAlchemy
- SQLite
- python-dotenv
- OpenAI API abstraction layer
- Playwright
- pathlib, shutil, psutil
- ReportLab for research PDFs; pypdf for PDF file operations
- pywin32 and pystray for desktop integration
- React + Vite + TypeScript + Tailwind CSS
- pytest

## Security Architecture
AION uses a controlled automation layer:

- Allowlisted actions only
- Capability checks per task
- Scope-level permission checks
- Optional destructive-operation confirmation flags
- No arbitrary shell/code execution from LLM outputs
- Structured logging without secret exposure
- **Personal data encrypted at rest** (`backend/security/crypto.py`): requests, chat context, notes,
  reminders, contacts, preferences, task details and the undo journal are encrypted with the Windows
  Data Protection API (DPAPI) before they are written to SQLite, so only the same Windows account on the
  same PC can read them (a copied `aion.db` is unreadable). Contact look-ups use an HMAC "blind index".
  Migration 2 encrypted existing rows and rebuilt the file (`VACUUM`) so no plaintext is left in free
  pages. Limit: software running as the same Windows user can still ask DPAPI to decrypt; whole-disk
  protection needs Windows Device Encryption / BitLocker. The security audit log stays readable.

## Permission Model
Permissions are capability-based and scope-aware.

Examples:

- file_access for Downloads directory
- browser_access for public URL actions
- application_access for app launch actions

Permissions are requested and granted through API endpoints and enforced before task execution.

## Multi-Agent Architecture
- GoalAgent
- PlannerAgent
- FileAgent
- BrowserAgent
- ApplicationAgent
- MemoryAgent
- RecoveryAgent
- AgentManager for routing

## Workflow Learning
LearningEngine evaluates workflow repetition and success/failure rates.
When a workflow crosses threshold and remains successful, it can be marked learned after user decision.

## Failure Recovery
RecoveryEngine currently handles common recoverable file-path scenarios and returns structured recovery payloads. Non-recoverable failures are preserved with explicit reasons.

## Installation

### 1) Clone / open workspace
Use this repository as the workspace root.

### 2) Backend setup
From repository root:

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 3) Environment setup
Copy .env.example to .env and set values:

- OPENAI_API_KEY
- AION_HOST
- AION_PORT
- AION_FRONTEND_URL
- AION_RESEARCH_ENABLED (optional; set to `false` to disable Research & PDF)

### 4) Frontend setup
From frontend folder:

npm install

### 5) Playwright setup
From repository root:

.\.venv\Scripts\python.exe -m playwright install chromium

## Running AION

### Start backend
From repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

### Start frontend
From frontend folder:

npm run dev

### Start the desktop app
From the project folder: `run_desktop.bat` (builds the frontend if needed, starts the backend,
opens AION in its own window with a tray icon; Ctrl+Shift+Space brings it to the front).

Desktop icon: double-click `create_shortcut.bat` once. It puts an **AION** icon on the Desktop and in the
Start menu (search "AION"), which opens the app without a console window. Messages go to
`database/desktop.log`.

## Testing
From repository root:

python -m pytest -q tests

(unit, security and end-to-end tests: 381 at the time of writing; they use a temporary database and a
temporary home folder, and the Windows controls are replaced by stand-ins, so nothing on the PC changes.)

Benchmark for the paper: `python -m backend.evaluation.benchmark` (or Evaluation > Run benchmark).
It includes a language-understanding suite of 100 English + 100 Tamil everyday requests
(`backend/evaluation/language_set.py`). The set was written by the project team, not collected from
users. The first run scored 93/100 English and 87/100 Tamil (saved as
`evaluation/results/language-baseline-*.json`); the misses were then fixed, giving 99/100 and 98/100.
Because the fixes were guided by this set, report the baseline too, and use a fresh set of phrasings
from real users for an unbiased figure.

Manual live-API workflows are in `tests/manual/`. They are not collected by pytest because they can create, move, or delete files when run against a live backend.

## Feature Set (Phase II)

The interface is a desktop-style app with a sidebar: **Home, Assistant, Reminders & Notes, Smart Tools,
Workflow Studio, Research, Learned Workflows, History & Undo, Memory, Live Monitor, Evaluation, Security,
Settings**. Simple mode (Settings) shows only the everyday pages.

| Feature | What it does | Safety |
|---|---|---|
| Undo Agent | Every change is journaled from the verified result; "undo that" or the History page reverses it (moves back, renames back, restores from the Recycle Bin, removes only unmodified files it created) | Undo passes through the security gate |
| Folder Organizer | Sorts a folder by file type or by month, with a preview first | Skips partial downloads, hidden and just-modified files; never overwrites |
| Duplicate Finder | Content-based (SHA-256) duplicate groups and wasted space | Keeps the original; re-checks before removal; Recycle Bin only; high-risk confirmation |
| Document Intelligence | Summarise, ask questions and compare PDF / Word / text files | Extractive: quotes the document with page numbers, works offline |
| PC Health and Storage Analyzer | CPU, memory, disks, battery, heaviest programs, folder sizes | Read-only |
| Smart Search | Type, name, age and size filters, chainable with "and move them to ..." | Same permission checks |
| Conversation memory | "move them to Desktop", "summarize it", "do that again", "undo that" | Asks a question instead of guessing |
| Workflow learning | Repeated workflows (3 runs, at least 80% success) are offered as learned workflows; time-of-day suggestions | Pattern detection over recorded runs, not model training |
| Scheduled workflows | Run learned workflows on an interval (minimum 15 min) | High-risk workflows cannot be scheduled; skipped when permission is missing |
| Comparison research papers | "Compare A and B" produces an IEEE-style paper with a Comparative Analysis section and a literature review matrix | Cited sentences come from real sources |
| Live Monitor | Live event stream, runs per day, success rate per agent, CPU and memory | Read-only |
| Evaluation | Benchmark of interpretation, security and real execution inside a temporary sandbox, saved to `evaluation/results/` | Never touches personal folders |
| Desktop app and voice | `run_desktop.bat`: own window, tray icon, Ctrl+Shift+Space; push-to-talk voice input and optional spoken replies | Listens only while the mic button is active; no audio is stored |

## Everyday Agents (for non-technical users)

The Home page is one microphone, one text box, a row of quick controls and example sentences.
Everything below works by voice or by typing, and every change can be undone.

| Agent | Examples | How it works / safety |
|---|---|---|
| Music & Media | "play Ilaiyaraaja songs", "next song", "pause" | Plays matching songs from the Music folder; if none match, opens YouTube. Media keys for play/pause/next |
| Apps | "open WhatsApp", "open Word" | Any app in the Start menu "All apps" list, matched by name. Command Prompt, PowerShell, Terminal, Registry Editor and script hosts are always refused |
| PC Settings | "set volume to 40", "brightness down", "turn on dark mode", "open wifi settings", "take a screenshot" | The signed-in user's own settings only; no administrator rights; undo restores the previous value |
| Reminders & Timers | "remind me at 5 pm to call mom", "set a 10 minute timer" | Windows notification plus an in-app pop-up that is read aloud |
| Daily medicine & routines | "remind me every day at 8 am to take my tablets", "தினமும் காலை 8 மணிக்கு மாத்திரை சாப்பிட நினைவூட்டு", Reminders page > Daily medicine | Repeats every day; a day missed while AION was closed fires once, then moves to the next day |
| Emergency help | "help me", "emergency", "I fell down", "அவசரம்", "உதவி வேண்டும்" | Sends a WhatsApp alert to the contacts chosen in Settings > Emergency help (with the user's name, time and an optional address). HIGH risk: a large "Send help alert?" dialog asks first, answerable by voice ("yes"). Plain "help" still lists commands |
| Caregiver check-in | Settings > Caregiver check-in (off by default) | After a daily reminder AION asks "Did you do it?" (big buttons or "yes"; "Not yet" asks again in 15 minutes, twice at most), and once a day at a chosen time "Are you okay?" ("I need help" opens the normal emergency alert). If a question is still unanswered after the chosen wait (10 to 240 minutes) **and** the user ticked an explicit consent box, AION sends one calm WhatsApp message to the emergency contacts. That message still goes through the SecurityGate (messaging permission, audit log); the consent stands in for the confirm click and is itself audit-logged. Without consent a missed check is only recorded. Works only while the PC and AION are on; a daily check-in missed by more than 3 hours is skipped rather than alarming family |
| Find in files | "find files that mention invoice", "which file has GST number?", "search my files for budget 2026", "GST இருக்கும் ஃபைல் கண்டுபிடி", "invoice irukura file thedu", sidebar > Find in files | Live scan of the whole user folder (or Documents / Downloads / Desktop / any folder): every file by name, and inside every file that holds text: plain text and code of any kind, PDF (with page number), Word, Excel, PowerPoint and OpenDocument (with slide / sheet). Several words = all must appear; "quoted words" = exact phrase. Shows the file, its folder and the matching lines, with "Show in folder" and "Copy location". Needs the read permission for that folder (asked through the normal permission dialog). Nothing is indexed, saved or sent; hidden app-settings folders (`.vscode` ...), Python environments, `node_modules` and AppData are skipped, and OneDrive "online-only" files are matched by name but never opened (opening would download them). Photos, videos, programs, archives, old binary .doc/.xls/.ppt and scanned PDFs are found by name only (no OCR) |
| Scam checker | "is this message safe: <message>", "is the copied message a scam?", "இது மோசடியா?", "idhu scam ah", Home > Is this message safe? | Offline rules (`backend/services/scam_check.py`): OTP/PIN/CVV requests, KYC and account-block threats, prize and lottery bait, fees to "release" money, UPI collect / PIN-to-receive tricks, remote-access apps, fake police / "digital arrest", job scams, power-cut threats, "new number" family scams, and shortened, bare-IP or look-alike links (e.g. `sbi-kyc.xyz`). English, Tamil and Tanglish keywords. Explains each sign in plain words and points to the 1930 helpline. The message is never sent anywhere, saved or echoed back; the clipboard is read only when the user asks to check "the copied message". "No signs found" is never presented as "safe" |
| Notes & Lists | "add milk and eggs to my shopping list", "show my notes" | Stored in the local database; removing a note can be undone |
| WhatsApp messages | "say hi to Amma", "message Ravi saying I'll be late", "அம்மாவுக்கு ஹாய் அனுப்பு", "save Amma's number as 98765 43210" | Contacts are saved by the user in AION (Settings > WhatsApp contacts), on this PC only. Uses WhatsApp's click-to-chat link; AION presses Enter only when WhatsApp is the window in front. HIGH risk: the person and the exact words are confirmed before every message; a sent message cannot be undone |
| Quick Answers | "weather in Chennai", "what time is it", "what is 15% of 2400", "search Google for ...", "tell me about my PC" | Weather from Open-Meteo; calculations with a restricted evaluator (no code execution) |

## Voice, Hands-free Mode and Tamil

- **Read aloud**: "read this page", "read my reminders", "read my notes" (Tamil: "இந்தப் பக்கத்தை படி"),
  or the *Read page* button under the microphone.
- **Easy-to-see mode**: bigger text and buttons with stronger contrast - "bigger text" / "பெரிய எழுத்து",
  the *Bigger text* button, or Settings > Simple mode.
- **Offline voice** (Settings > Voice > Speech recognition): Whisper "small" (faster-whisper, about 480 MB,
  downloaded once into `models/whisper/`) recognises speech on this PC, so the audio never leaves the
  computer. English is accurate; Tamil is less accurate than the online recogniser, which stays the
  default. If the internet is down and the offline voice is downloaded, AION switches automatically.
  Measured on this laptop's CPU: a 4-second sentence takes about 4 seconds to recognise.
- **Smarter understanding (local AI, optional)**: with [Ollama](https://ollama.com) installed and the
  `qwen2.5:3b` model downloaded (Settings > Smarter understanding), requests the rules don't understand
  are rewritten by the local model as ONE known AION command, which the normal rules and SecurityGate then
  handle. The model never executes anything; its output must match the command list and is rejected if it
  contains shell-like text. Off by default; never used by tests or the benchmark.

- **Push-to-talk** (default): press the microphone, speak, and AION stops listening when you stop.
  Audio stays in memory, is sent once to Google's speech service for recognition (internet needed) and
  is discarded. Nothing is recorded to disk. Replies can be spoken with the voices installed in Windows.
- **Hands-free mode** (opt-in, sidebar switch or Settings) is for people who cannot use a mouse or
  keyboard. While the AION window is open it listens and acts only on sentences that start with
  "AION" (after a reply, a follow-up within 10 seconds needs no name). Voice also controls the app
  itself: "go to settings", "go back", "scroll down", "click save", "type hello", "press enter",
  "yes"/"no" for permission questions, "stop", "stop listening", "what can I say".
  AION waits until it has finished speaking before it listens, so it never hears itself.
- **Tamil** (Settings > Voice > தமிழ்): spoken or typed everyday Tamil is understood, including the
  English words Tamil speakers use in Tamil script (வாட்ஸ்அப், வால்யூம், செட்டிங்ஸ்), Tamil word order and
  case endings: "வாட்ஸ்அப் திற", "இளையராஜா பாட்டு போடு", "சத்தம் 40 வை",
  "மாலை 5 மணிக்கு அம்மாவுக்கு போன் பண்ண நினைவூட்டு", "சென்னை வானிலை", "செட்டிங்ஸ்க்கு போ".
  Replies and the menus are shown in Tamil. Spoken Tamil replies need the free Windows Tamil voice
  (Speech settings > Add voices > Tamil (India)); without it, replies are spoken in English.
  This is a fixed phrase list (`backend/services/tamil.py`), not machine translation.

Step-by-step demonstrations: **[DEMOS.md](DEMOS.md)**
(`python scripts/make_demo_sandbox.py` creates a disposable demo folder).

## Demonstration Workflows

### Demo 1: PDF organization
Goal:
Create a folder called AION_Demo in my Downloads folder and move all PDF files from Downloads into it.

Expected:
- Goal interpreted into structured tasks
- Plan generated
- file_access permission requested/granted
- User approval recorded
- Files actually found/moved/verified
- Execution history persisted
- Learning stats updated

### Demo 2: Browser research
Goal:
Open Chrome and search for AION AI operating system research papers.

Expected:
- BrowserAgent workflow plan
- browser_access permission
- Approval and execution
- Browser opens/public search performed
- Execution history persisted

### Demo 3: Learning detection
Repeat Demo 1 several times. After threshold:
- Learning candidate appears
- User can save learned workflow
- Learned workflows are listed and reusable

## API Surface
- GET /api/health
- POST /api/goal/interpret
- POST /api/workflow/plan
- POST /api/workflow/approve
- POST /api/workflow/execute
- GET /api/workflow/history
- GET /api/workflow/{id}
- GET /api/memory
- POST /api/memory/preferences
- GET /api/learning/workflows
- POST /api/learning/{id}/run
- POST /api/learning/{id}/save
- GET /api/system/context
- GET /api/permissions
- POST /api/permissions/request
- POST /api/permissions/grant
- POST /api/permissions/revoke
- WS /ws/workflow/{workflow_id}
- POST /api/workflow/plan-tasks, GET /api/workflow/runs
- POST /api/tools/run
- GET /api/undo/history, GET|POST /api/undo/{workflow_id}
- GET|DELETE /api/context
- GET /api/learning/candidates, POST /api/learning/learned, POST /api/learning/dismiss
- POST /api/learning/learned/{id}/plan, POST /api/learning/learned/{id}/rename, DELETE /api/learning/learned/{id}
- GET|POST /api/schedules, POST /api/schedules/{id}/toggle, POST /api/schedules/{id}/run, DELETE /api/schedules/{id}
- GET /api/agents, GET /api/monitor/overview, WS /ws/monitor
- GET /api/evaluation/metrics, POST /api/evaluation/run, GET /api/evaluation/latest

## Autonomous Research and Document Generation

The optional Research & PDF tab is an additive feature; the existing goal workflow,
file create/delete APIs, and their permission flow remain available separately.
Set `AION_RESEARCH_ENABLED=false` to disable the feature without disabling AION.

The user submits one research goal in the UI. AION uses the Goal Agent to extract
the research topic, creates a task plan through the existing Planner Agent, gathers
public search-result excerpts and references through the Browser Agent, and formats
the results as a PDF. Before writing to the user's Downloads directory, the
Permission Manager checks `file_access`. If permission is not already granted,
the workflow pauses for the user to allow access once or save a persistent grant.
The File Agent saves the report without overwriting an existing file and verifies
the PDF signature and file existence. Progress is streamed over a dedicated
WebSocket; workflow plans and execution outcomes are also recorded through AION's
existing memory and learning components.

New API endpoints:

- `GET /api/research/status`
- `POST /api/research/plan`
- `POST /api/research/{workflow_id}/execute`
- `POST /api/research/{workflow_id}/authorize`
- `POST /api/research/{workflow_id}/cancel`
- `GET /api/research/{workflow_id}`
- `WS /ws/research/{workflow_id}`

The report cites the source titles, URLs, and excerpts returned by web search.
Search-result excerpts are an initial research summary, not a substitute for
reviewing the full referenced sources.

## Current Limitations
- Dependency installation and runtime verification are required on the target machine before full E2E execution.
- Browser automation currently focuses on public navigation/search patterns.
- Recovery strategy is implemented for common path issues and can be expanded.
- The desktop window uses pywebview when installed, otherwise Edge/Chrome in app mode.
- Online voice recognition uses Google's speech service; the optional offline voice (Whisper small) works without internet but is less accurate for Tamil and slower on a CPU.
- The local-AI fallback requires the user to install Ollama and a ~2 GB model; it was tested with a simulated model server, not a live model, during development.
- Tamil and Hindi understanding covers everyday commands only; other requests should be in English.
- The scam checker is rule based: new scam wordings will be missed until a rule covers them. Its test set (30 scam + 30 genuine messages) was written by the same authors as the rules, so its score (30/30 flagged, 0/30 false alarms) measures coverage, not real-world accuracy.
- Find in files reads files live every time. Measured on the development PC: the whole user folder (74,568 files, 64,388 read inside) took about 5 minutes; a single folder such as Documents takes seconds. PDFs are read with PDFium (pypdfium2), one at a time because PDFium is not thread-safe; without it the pure-Python pypdf fallback is many times slower. Each PDF has a time budget of 6 s, after which the result says how many pages were read. Tamil words typed in Tamil script only match Tamil text ("GST நம்பர்" does not match "GST number").
- Caregiver check-ins run only while the PC is on and AION is open; they are not a medical alert system.
- Brightness control works on built-in laptop screens, not most external monitors.
- Research synthesis is extractive; LLM-written synthesis would need an API key and is not enabled.

## Future Scope
- Optional LLM-written synthesis, clearly separated from quoted source content
- More undo coverage for application and browser actions
