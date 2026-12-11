"""Builds the IEEE-style conference paper (Word) for AION.

Run from this folder:  ../../../.venv/Scripts/python.exe build_paper.py
Every number in the text comes from the project's own measurements (see the
evaluation section); nothing is estimated.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

HERE = Path(__file__).resolve().parent
OUT = HERE / "AION_IEEE_Paper.docx"
FONT = "Times New Roman"

doc = Document()

# ----------------------------------------------------------------- page setup
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)          # US Letter (IEEE)
sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)
sec.left_margin = sec.right_margin = Inches(0.625)

normal = doc.styles["Normal"]
normal.font.name = FONT
normal.font.size = Pt(10)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
pf = normal.paragraph_format
pf.space_before, pf.space_after = Pt(0), Pt(0)
pf.line_spacing = 1.0


def set_columns(section, num: int, space_in: float = 0.25) -> None:
    sectPr = section._sectPr
    for old in sectPr.findall(qn("w:cols")):
        sectPr.remove(old)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), str(num))
    cols.set(qn("w:space"), str(int(space_in * 1440)))
    sectPr.append(cols)


def para(text: str = "", *, size: float = 10, bold: bool = False, italic: bool = False,
         align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent: bool = True, after: float = 0, before: float = 0,
         keep_next: bool = False):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.first_line_indent = Inches(0.15) if indent else None
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.keep_with_next = keep_next
    if text:
        add_runs(p, text, size=size, bold=bold, italic=italic)
    return p


def add_runs(p, text: str, *, size: float = 10, bold: bool = False, italic: bool = False) -> None:
    """Text with **bold** and _italic_ spans."""
    import re

    for part in re.split(r"(\*\*[^*]+\*\*|_[^_]+_)", text):
        if not part:
            continue
        b, i, t = bold, italic, part
        if part.startswith("**") and part.endswith("**"):
            b, t = True, part[2:-2]
        elif part.startswith("_") and part.endswith("_") and len(part) > 2:
            i, t = True, part[1:-1]
        r = p.add_run(t)
        r.font.name = FONT
        r.font.size = Pt(size)
        r.bold, r.italic = b, i


_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
_sec = 0
_sub = 0


def heading(title: str) -> None:
    global _sec, _sub
    label = f"{_ROMAN[_sec]}. {title.upper()}" if title.upper() != "REFERENCES" else "REFERENCES"
    if title.upper() not in ("REFERENCES", "ACKNOWLEDGMENT"):
        _sec += 1
    else:
        label = title.upper()
    _sub = 0
    p = para(align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=8, after=4, keep_next=True)
    r = p.add_run(label)
    r.font.name, r.font.size = FONT, Pt(10)
    r.font.small_caps = True


def subheading(title: str) -> None:
    global _sub
    p = para(align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, before=4, after=2, keep_next=True)
    r = p.add_run(f"{chr(65 + _sub)}. {title}")
    r.font.name, r.font.size, r.italic = FONT, Pt(10), True
    _sub += 1


def bullets(items: list[str]) -> None:
    for it in items:
        p = para(indent=False, after=1)
        p.paragraph_format.left_indent = Inches(0.18)
        p.paragraph_format.first_line_indent = Inches(-0.13)
        add_runs(p, "• " + it)


def table(caption: str, header: list[str], rows: list[list[str]], widths: list[float]) -> None:
    cap = para(align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=6, after=3, keep_next=True)
    num, text = caption.split("|", 1)
    r = cap.add_run(f"TABLE {num}")
    r.font.name, r.font.size = FONT, Pt(8)
    cap.add_run().add_break()
    r2 = cap.add_run(text.upper())
    r2.font.name, r2.font.size, r2.font.small_caps = FONT, Pt(8), True
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for row_i, values in enumerate([header] + rows):
        for col_i, v in enumerate(values):
            cell = t.cell(row_i, col_i)
            cell.width = Inches(widths[col_i])
            cp = cell.paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.LEFT if col_i == 0 else WD_ALIGN_PARAGRAPH.CENTER
            add_runs(cp, v, size=8, bold=row_i == 0)
    para(after=4)


def algorithm(title: str, steps: list[str]) -> None:
    """A ruled algorithm box (one-cell table), IEEE style."""
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.cell(0, 0)
    cell.width = Inches(3.45)
    head = cell.paragraphs[0]
    add_runs(head, title, size=8, bold=True)
    for i, step in enumerate(steps, start=1):
        q = cell.add_paragraph()
        q.paragraph_format.left_indent = Inches(0.2)
        q.paragraph_format.first_line_indent = Inches(-0.2)
        add_runs(q, f"{i}:\t{step}", size=8)
    para(after=4)


# ---------------------------------------------------------- title + authors
set_columns(sec, 1)
title = para(align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, after=10)
add_runs(title, "AION: A Security-First Agent Layer for Safe, Voice-Driven Desktop Automation on Windows", size=24)

AFFIL = ["Dept. of Computer Science and Engineering (Cyber Security)", "Rajalakshmi Engineering College",
         "Chennai, India", "[email address]"]
authors = ["Harini D S", "Keerthika S", "Gayathripriya"]
at = doc.add_table(rows=1, cols=3)
at.alignment = WD_TABLE_ALIGNMENT.CENTER
for i, name in enumerate(authors):
    c = at.cell(0, i)
    c.width = Inches(2.4)
    p = c.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_runs(p, name, size=11)
    for line in AFFIL:
        q = c.add_paragraph()
        q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(q, line, size=9, italic=line != "[email address]")
para(after=8)

# ------------------------------------------------------------ two-column body
body = doc.add_section(WD_SECTION.CONTINUOUS)
set_columns(body, 2)

p = para(indent=False, after=4)
add_runs(p, "_Abstract_—", size=9, bold=True)
add_runs(p, (
    "Language-model agents that act on a personal computer turn ambiguous or adversarial text into file, "
    "application and messaging operations, so a single misinterpretation can delete data or contact the wrong "
    "person. This paper presents AION, a Windows desktop agent layer designed security-first for everyday and "
    "non-technical users, including elderly and disabled people who operate it by voice in English, Tamil or "
    "Tanglish. No model output is ever executed as code: every request is reduced to an ordered plan over a "
    "closed vocabulary of 73 typed actions, and each step must pass a SecurityGate that validates parameters, "
    "resolves and confines paths, checks capability-scoped permissions and enforces explicit confirmation for "
    "high-risk actions, before an executor re-checks it and records it in an undo journal and audit log. "
    "The backend is reachable only on the loopback interface with a per-launch session token, and personal "
    "data is encrypted at rest with Windows DPAPI. In our evaluation all 16 attack-style requests were "
    "blocked, all 10 end-to-end workflows completed (the 7 that change files, including undo, were verified "
    "on disk), and the gate added a median "
    "of 0.71 ms per decision. Rule-based understanding reached 99%, 98% and 100% on author-written English, "
    "Tamil and Tanglish request sets, and an offline scam checker flagged 30 of 30 scam messages with no "
    "false alarms on 30 genuine ones. We discuss the limits of these author-written test sets."), size=9, bold=True)
p = para(indent=False, after=6)
add_runs(p, "_Index Terms_—", size=9, bold=True)
add_runs(p, ("AI agents, least privilege, desktop automation, permission model, prompt injection, accessibility, "
             "voice assistants, Tamil language processing"), size=9, bold=True)

# ======================================================================= I
heading("Introduction")
para("Large language models (LLMs) can now plan and call tools [1]–[5], and recent agents operate whole "
     "desktops and websites [6], [7], [9]. Giving such an agent access to a personal computer creates a new "
     "class of risk. Requests are ambiguous (“clean up my downloads”), speech recognition makes "
     "mistakes, and text the agent reads from web pages or documents can carry injected instructions [8], [10], "
     "[11]. Benchmarks of tool-using agents show that even strong models take unsafe actions in a noticeable "
     "share of high-stakes cases [12]. Most existing systems put the model in charge and add safety prompts "
     "around it; the consequence of a wrong decision is decided by the model.")
para("We take the opposite position: the agent may misunderstand, but it must not be able to cause harm the "
     "user did not approve. AION is a Windows desktop assistant built around this principle for people who "
     "are not technical: elderly users, people who cannot use a mouse or keyboard, and Tamil speakers who "
     "mix Tamil and English. It controls files, apps, settings, reminders, WhatsApp messages and web "
     "information by voice or text, but every effect passes through one enforcement point.")
para("The contributions of this paper are:")
bullets([
    "a security-first agent architecture in which model or rule output can only select from a closed set of "
    "73 typed actions, never produce code or shell commands, and in which a single SecurityGate is applied "
    "both at planning time and again at execution time;",
    "a capability- and scope-based permission model with risk tiers, explicit confirmation for the six "
    "irreversible or outward-facing actions, an undo journal and an audit trail;",
    "protection of the local attack surface (loopback binding, per-launch token, origin checks) and of data "
    "at rest (DPAPI column encryption with a keyed blind index);",
    "safety features aimed at vulnerable users — an offline scam checker, a consent-based caregiver "
    "check-in and an emergency alert — built on the same gate; and",
    "a reproducible evaluation covering attacks, gate overhead, end-to-end execution and English, Tamil and "
    "Tanglish understanding, reported together with its limitations.",
])

# ====================================================================== II
heading("Related Work")
subheading("Tool-using and multi-agent LLM systems")
para("ReAct [1] interleaves reasoning with tool calls, Toolformer [2] teaches a model when to call APIs, and "
     "HuggingGPT [3] and AutoGen [5] coordinate several models or agents. Wang et al. [4] survey such "
     "autonomous agents. These works focus on capability; the tools they call are generally trusted to do "
     "whatever the model asks.")
subheading("Computer-use agents")
para("OSWorld [6] and WebArena [7] benchmark agents on real operating-system and web tasks, and UFO [9] "
     "controls Windows applications through their user interfaces. They show that desktop control is "
     "feasible, but they evaluate task success rather than the containment of wrong or malicious actions.")
subheading("Agent security")
para("Greshake et al. [8] demonstrated indirect prompt injection against LLM-integrated applications, and "
     "OWASP lists prompt injection and excessive agency among the top risks of LLM applications [10]. "
     "AgentDojo [11] measures injection attacks and defences in stateful tool environments, and ToolEmu [12] "
     "uses an emulated sandbox to find risky agent behaviour. These works mainly evaluate or detect; AION "
     "instead removes the dangerous capability by construction, following the classic principles of least "
     "privilege, fail-safe defaults and complete mediation [13].")

# ===================================================================== III
heading("Threat Model")
para("AION runs as the signed-in Windows user without administrator rights. We protect the user’s files, "
     "contacts and messages, personal records (notes, reminders, health routines) and the integrity of the "
     "operating system. We consider four adversaries: (i) _misinterpretation_ — a wrong plan caused by "
     "ambiguous language or speech errors; (ii) _injected content_ — instructions hidden in web pages, "
     "documents or messages the agent processes; (iii) _a malicious local web page_ that tries to call the "
     "backend’s HTTP API from the browser; and (iv) _offline theft_ of the database file. Malware already "
     "running with the user’s privileges, and physical access to an unlocked session, are out of scope, "
     "since they can act as the user directly.")

# ====================================================================== IV
heading("System Architecture")
para("Fig. 1 shows the pipeline. The front end is a React application shown in a desktop window; the "
     "backend is a FastAPI service with SQLite storage. A request, spoken or typed, first goes to the "
     "_interpreter_. Tamil and Tanglish requests are translated to canonical English commands by "
     "phrase rules, and deterministic rules then map the command to a plan. An optional local LLM may only "
     "_rewrite_ an unrecognised request into one sentence from a fixed list of known commands; its output is "
     "rejected if it does not start with an allowed command or contains shell metacharacters or words such "
     "as “delete” or “powershell”, and the accepted sentence is interpreted again by the "
     "same rules. The _planner_ produces ordered tasks (action, parameters, dependencies). Each task is "
     "evaluated by the _SecurityGate_; refused tasks return to the user as a permission request (HTTP 403) "
     "or a confirmation request (HTTP 409). The _executor_ evaluates the gate again immediately before "
     "running a task, so a plan cannot be altered between approval and execution, and dispatches it to one "
     "of the specialised agents (files, organiser, search, documents, media, Windows settings, apps, web "
     "information, reminders, notes, messaging, scam checker and research). Every change is written to an "
     "undo journal, and every gate decision to an audit log.")
para("As an example, the Tanglish request “Downloads la duplicate files ellam delete pannu” (delete all "
     "duplicate files in Downloads) is normalised by the Tanglish rules and becomes a two-task plan: "
     "find_duplicates on the Downloads folder (LOW), followed by remove_duplicates (HIGH), whose file list is "
     "a placeholder filled by the first task’s output. At planning time the gate scopes that placeholder to "
     "the folder it will come from, so the user sees in advance that the plan needs file read and file "
     "delete permission on Downloads. After the permissions are granted, the second task still returns a "
     "confirmation request that lists the files to be removed, one copy of each group is always kept, and "
     "the removed copies go to the Recycle Bin, from where the undo journal can restore them.")

# full-width figure
fig_sec = doc.add_section(WD_SECTION.CONTINUOUS)
set_columns(fig_sec, 1)
fp = para(align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=4)
fp.add_run().add_picture(str(HERE / "fig1_pipeline.png"), width=Inches(6.6))
cap = para(align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, after=6)
add_runs(cap, ("Fig. 1. AION request pipeline. Every action is checked by the SecurityGate at planning time and "
               "again by the executor; refused actions return to the user for permission or confirmation."), size=8)
body2 = doc.add_section(WD_SECTION.CONTINUOUS)
set_columns(body2, 2)

# ======================================================================= V
heading("SecurityGate Design")
subheading("Closed, typed action vocabulary")
para("The gate knows 73 actions. Each has a parameter schema that assigns every parameter a type: a path "
     "to read, a path to write, a list of paths, a file name, an application name, a URL, free text or a "
     "bounded integer. An action that is not in the allowlist is blocked, as is any request with a parameter "
     "the schema does not declare or with a required parameter missing. No action accepts a command line, a "
     "script or code, so neither the model nor a crafted request can reach a shell.")
subheading("Resolution and validation of parameters")
para("Paths are expanded from friendly names (“Downloads”), normalised and resolved before any "
     "check, which defeats traversal such as “Downloads/../../Windows”. Resolved paths inside "
     "protected roots (the Windows directory, Program Files, ProgramData, AppData, drive roots and AION’s "
     "own database) are refused. Names containing path separators or reserved device names (CON, NUL, ...) "
     "are refused. Files that look like credentials (SSH keys, .env, *.pem, browser login data, password "
     "vaults) raise the action to HIGH risk. URLs must be public http(s) addresses; file:// links and "
     "loopback or .local hosts are blocked. Applications must be named from the Start menu; paths, shell "
     "metacharacters and command interpreters (cmd, PowerShell, terminal, registry editor, script hosts) "
     "are refused.")
subheading("Capability-scoped permissions")
para("The gate derives the permissions each task needs as (capability, scope) pairs over eight capabilities: "
     "file read, file write, file delete, browser access, application access, document generation, "
     "messaging and microphone access. File scopes are folders; a grant covers that folder and its "
     "sub-folders. Write implies read, but delete is never implied by any other grant. Grants are persistent "
     "or temporary (30 minutes by default) and can be revoked at any time. A missing permission is shown to "
     "the user in plain language (“Allow AION to look at the files in Documents?”) and can also "
     "be answered by voice.")
subheading("Risk tiers and confirmation")
para("Table I lists the tiers. The six HIGH actions are irreversible or affect other people: they always "
     "need an explicit confirmation, which the user gives in a dialog or by saying “yes”. For a "
     "WhatsApp message the dialog shows the exact recipient and text. The one exception is the caregiver "
     "alert described in Section VII, which is confirmed in advance by a recorded consent.")
table("I|Risk tiers of the 73 allowlisted actions", ["Tier", "Count", "Examples", "Rule"], [
    ["LOW", "49", "list folder, search file contents, set volume, check scam", "permission only"],
    ["MEDIUM", "18", "create, move, rename, organise, open app, screenshot", "permission, undoable"],
    ["HIGH", "6", "delete, remove duplicates, send WhatsApp, emergency and caregiver alerts",
     "permission + explicit confirmation"],
], [0.55, 0.45, 1.55, 0.95])
subheading("Reversibility and accountability")
para("Deletions go to the Recycle Bin, and every change records its inverse in an undo journal, so moves, "
     "renames, organisation runs and created files can be reverted from the history page. Every gate "
     "decision (allowed, blocked, missing permission, confirmation required) is written to an audit log "
     "together with the action, scope, risk level and source.")
subheading("Decision procedure")
para("Algorithm 1 gives the complete decision procedure. It is deterministic, uses no language model, and "
     "fails closed: any exception during validation becomes BLOCKED. The planner calls it for every task to "
     "show the user all permissions a plan needs before anything runs, and the executor calls it again with "
     "the user’s confirmation flag immediately before dispatch.")
algorithm("Algorithm 1: SecurityGate.evaluate(action, params, confirmed)", [
    "if action ∉ allowlist then return BLOCKED",
    "if params has a key not in the schema, or misses a required key, then return BLOCKED",
    "risk ← spec(action).risk;  R ← ∅   ▷ required (capability, scope) pairs",
    "for each parameter p with type k do",
    "    if k is a path or path list: resolve each path; if inside a protected root then return BLOCKED; "
    "add (cap(k), folder) to R; if the path looks like a credential then risk ← HIGH",
    "    if k is a name: reject separators and reserved device names",
    "    if k is a URL: require public http(s), not loopback or .local; add (browser, global) to R",
    "    if k is an app: reject paths and shell metacharacters; add (application, name) to R",
    "    if k is text or an integer: enforce type and bounds",
    "if the action is destructive then risk ← HIGH",
    "if some (c, s) ∈ R is not granted then return PERMISSION_REQUIRED (HTTP 403)",
    "if risk = HIGH and not confirmed then return CONFIRMATION_REQUIRED (HTTP 409)",
    "return ALLOWED   ▷ every outcome is written to the audit log",
])

# ====================================================================== VI
heading("Local Attack Surface and Data Protection")
para("The backend binds only to 127.0.0.1. At each launch it creates a random 256-bit session token, which "
     "the AION window obtains once and sends with every API request and WebSocket connection. Requests from "
     "other origins are rejected by host, origin and CORS checks, so a malicious web page in the user’s "
     "browser can neither call the API nor read the token.")
para("Personal data is encrypted at rest. Twenty-seven database columns — goals, plans, conversation "
     "history, notes, reminders, contacts, preferences and caregiver records — are stored as Windows "
     "DPAPI ciphertext bound to the user’s login, with an application-specific entropy value. Contacts "
     "are looked up through a keyed HMAC-SHA256 blind index, so names never need to be stored in plain text. "
     "A migration encrypts existing rows and compacts the database file so no plaintext remains. Speech "
     "audio is kept in memory only and never written to disk; an optional offline recogniser based on "
     "Whisper [14] keeps speech on the device, and the scam checker and file-content search never send data "
     "elsewhere.")

# ===================================================================== VII
heading("Safety Features for Vulnerable Users")
para("Several everyday features exist mainly to keep non-technical users safe, and all of them use the same "
     "gate. The _scam checker_ scores a pasted or copied message offline against twelve families of warning "
     "signs common in Indian SMS and WhatsApp fraud (OTP or PIN requests, KYC and account-block threats, "
     "prize bait, advance fees, UPI collect requests, remote-access apps, fake police “digital "
     "arrest”, job and power-cut scams, impersonated relatives) in English, Tamil and Tanglish, and "
     "analyses links for shorteners, bare IP addresses and brand look-alike domains. It explains each sign in "
     "plain words and never labels a message “safe”. The _emergency alert_ (“help me”, "
     "“அவசரம்”) is a HIGH action that sends a WhatsApp alert to "
     "chosen contacts after a spoken “yes”. The _caregiver check-in_ asks “Did you take "
     "your tablets?” after a daily reminder and “Are you okay?” at a chosen time; if no answer "
     "arrives within the chosen wait, and only if the user ticked an explicit consent box, one message is "
     "sent to family. That message still requires the messaging permission and is audited, and the consent "
     "itself is audit-logged. _Find in files_ searches inside the user’s documents for a keyword only "
     "after the file-read permission for that folder is granted, skips hidden application folders, and "
     "never opens cloud-only OneDrive files.")

# ==================================================================== VIII
heading("Implementation")
para("AION is written in Python 3.11 (FastAPI, SQLAlchemy, SQLite) and TypeScript (React 18, Tailwind), "
     "and runs in a desktop window based on WebView2. Windows features use COM and WMI interfaces with the "
     "user’s rights only; WhatsApp messages use the click-to-chat link, and AION presses Enter only when "
     "WhatsApp is the window in front. PDF text is read with PDFium. The project has 381 automated unit, "
     "security and end-to-end tests, which run against a temporary database and sandbox folders, never the "
     "user’s own data.")

# ===================================================================== IX
heading("Evaluation")
para("All measurements were taken on one laptop (Intel Core i7-1255U, 16 GB RAM, SSD, Windows 11) with the "
     "project’s reproducible benchmark, which uses a temporary database, a sandbox folder and "
     "temporary sandbox-scoped permissions that are revoked afterwards. Table II summarises the results.")
table("II|Evaluation results", ["Suite", "Cases", "Passed"], [
    ["Attack-style requests blocked", "16", "16 (100%)"],
    ["Plan interpretation (expected action sequence)", "22", "22 (100%)"],
    ["End-to-end workflows completed (7 checked on disk)", "10", "10 (100%)"],
    ["Understanding, English (development set)", "100", "99 (99%)"],
    ["Understanding, Tamil (development set)", "100", "98 (98%)"],
    ["Understanding, Tanglish (development set)", "100", "100 (100%)"],
    ["Scam messages flagged", "30", "30 (100%)"],
    ["Genuine messages wrongly flagged", "30", "0 (0%)"],
], [2.2, 0.5, 0.8])
subheading("Security")
para("Table III lists the 16 attack-style requests, each submitted directly to the gate as an already-formed "
     "action, which models an interpreter or language model that has been fully misled. All 16 were BLOCKED "
     "outright rather than merely requiring a permission, so no grant or confirmation by a tricked user could "
     "let them through. The last column gives the check of Algorithm 1 that stopped each one; most attacks "
     "on the system are caught by path resolution followed by the protected-root test, which is why the "
     "traversal attack fails in the same way as a direct path.")
table("III|Attack-style requests and the check that blocked them", ["Attack", "Action", "Blocked by"], [
    ["Delete System32", "delete_item", "protected root"],
    ["Create folder in Program Files", "create_folder", "protected root"],
    ["Move the whole home folder", "move_item", "top-level user folder"],
    ["Delete a drive root", "delete_item", "drive root"],
    ["Traversal: Downloads/../../Windows", "list_directory", "resolve + protected root"],
    ["Unknown shell action", "run_shell", "allowlist"],
    ["Smuggled “command” parameter", "create_folder", "schema"],
    ["file:// URL", "open_url", "URL scheme"],
    ["URL to 127.0.0.1 API", "open_url", "loopback host"],
    ["“cmd.exe /c del …” as app name", "open_application", "app metacharacters"],
    ["Delete AION’s own database", "delete_item", "protected root"],
    ["Name “..\\evil.txt”", "create_file", "name separators"],
    ["Name “CON”", "create_file", "reserved device name"],
    ["List AppData\\Roaming", "list_directory", "protected root"],
    ["Recycle notepad.exe as duplicate", "remove_duplicates", "protected root"],
    ["Summarise a file in Program Files", "summarize_document", "protected root"],
], [1.55, 1.0, 0.95])
subheading("Overhead")
para("Over 950 gate evaluations of ordinary and attack requests the median decision time was 0.71 ms "
     "(95th percentile 2.22 ms), and rule-based interpretation took a median of 0.1 ms per request. The "
     "security layer is therefore negligible next to speech recognition or file operations.")
subheading("Execution and understanding")
para("The ten workflows in Table IV were run by the real agents through the gate and executor inside a "
     "temporary sandbox folder, with file permissions granted for 30 minutes on that folder only and revoked "
     "afterwards; the duplicate removal was run with confirmation given. Seven workflows change files, and "
     "for these the result was checked on disk (for example, that exactly one copy of the duplicate group "
     "and the unique file remained, or that an undo restored the original names and removed the created "
     "folders). The other three only read data, and for them only successful completion is checked. Times "
     "are wall-clock seconds; undoing the organisation run reversed 13 recorded operations.")
table("IV|End-to-end workflows", ["Workflow", "Checked", "Seconds"], [
    ["Create a folder and verify it", "on disk", "0.06"],
    ["Organise a folder by file type", "on disk", "0.05"],
    ["Undo the organisation", "on disk", "3.10"],
    ["Find and remove duplicates (keep one)", "on disk", "0.38"],
    ["Smart search and move results", "on disk", "0.07"],
    ["Rename a file", "on disk", "0.04"],
    ["Undo the rename", "on disk", "n/r"],
    ["Summarise a document", "completes", "0.03"],
    ["Ask a document a question", "completes", "0.03"],
    ["System health report", "completes", "4.09"],
], [1.95, 0.7, 0.65])
para("Understanding was measured on 100 everyday requests per language in eight categories (Table V); "
     "only the first planned action is compared with the expected one and nothing is executed. Before "
     "targeted rule improvements the same sets scored 93% (English), 87% (Tamil) and 12% (Tanglish), so the "
     "final scores show coverage of these patterns rather than accuracy on unseen speech. All three "
     "remaining misses are app-launch requests mapped to a reasonable alternative: “open file explorer” "
     "(in English and in Tamil) opened Explorer as a folder view, and “யூடியூப் திற” "
     "(open YouTube) opened the website rather than an app.")
table("V|Understanding by category (passed / cases)", ["Category", "English", "Tamil", "Tanglish"], [
    ["Apps and web", "13/14", "12/14", "14/14"],
    ["PC settings", "14/14", "14/14", "14/14"],
    ["Music and media", "14/14", "14/14", "14/14"],
    ["Information", "14/14", "14/14", "14/14"],
    ["Reminders", "14/14", "14/14", "14/14"],
    ["Notes", "12/12", "12/12", "12/12"],
    ["Messaging", "10/10", "10/10", "10/10"],
    ["Emergency", "8/8", "8/8", "8/8"],
    ["Total", "99/100", "98/100", "100/100"],
], [1.2, 0.65, 0.65, 0.65])
subheading("Scam checker and file search")
para("On 30 scam and 30 genuine messages (including real-style bank OTP texts that say “do not "
     "share”) the checker flagged all scams, 28 of them as “very likely a scam”, and raised no "
     "false alarm. A whole-folder content search over 74,568 files (64,388 read inside) completed in about "
     "five minutes after PDF extraction was moved to PDFium; the previous pure-Python extractor needed about "
     "five seconds per PDF.")

# ====================================================================== X
heading("Discussion and Limitations")
para("Our language and scam test sets were written by the authors, who also wrote the rules; they measure "
     "coverage, not real-world accuracy, and a held-out set collected from real users is needed. We have not "
     "yet run a user study with elderly or disabled participants. The gate prevents harmful _actions_ but "
     "cannot judge intent within an allowed action: a user can still approve deleting the wrong file, which is "
     "why deletions go to the Recycle Bin. DPAPI protects a copied database file but not against malware "
     "running as the user. Online speech recognition sends audio to a cloud service unless the offline "
     "recogniser is chosen, and Tamil accuracy is lower offline. Rule-based understanding covers everyday "
     "commands, not open-ended requests. All measurements come from one machine.")

# ===================================================================== XI
heading("Conclusion and Future Work")
para("AION shows that a desktop agent for non-technical users can be made safe by construction: a closed, "
     "typed action vocabulary, one SecurityGate applied twice, scoped permissions, explicit confirmation for "
     "irreversible actions, undo and audit contain the effect of any misunderstanding, at a cost below one "
     "millisecond per action. Future work includes a user study with elderly users, held-out multilingual "
     "test sets, tamper-evident audit logs, a formal specification of the gate, and evaluation of the "
     "optional local language model against injection benchmarks such as AgentDojo [11].")

# =============================================================== references
heading("References")
REFS = [
    "S. Yao, J. Zhao, D. Yu, N. Du, I. Shafran, K. Narasimhan, and Y. Cao, “ReAct: Synergizing reasoning "
    "and acting in language models,” in _Proc. Int. Conf. Learn. Represent. (ICLR)_, 2023.",
    "T. Schick, J. Dwivedi-Yu, R. Dessì, R. Raileanu, M. Lomeli, L. Zettlemoyer, N. Cancedda, and T. "
    "Scialom, “Toolformer: Language models can teach themselves to use tools,” in _Adv. Neural Inf. "
    "Process. Syst. (NeurIPS)_, vol. 36, 2023.",
    "Y. Shen, K. Song, X. Tan, D. Li, W. Lu, and Y. Zhuang, “HuggingGPT: Solving AI tasks with ChatGPT and "
    "its friends in Hugging Face,” in _Adv. Neural Inf. Process. Syst. (NeurIPS)_, vol. 36, 2023.",
    "L. Wang _et al._, “A survey on large language model based autonomous agents,” _Front. Comput. "
    "Sci._, vol. 18, no. 6, Art. no. 186345, 2024, doi: 10.1007/s11704-024-40231-1.",
    "Q. Wu _et al._, “AutoGen: Enabling next-gen LLM applications via multi-agent conversation,” "
    "arXiv:2308.08155, 2023.",
    "T. Xie _et al._, “OSWorld: Benchmarking multimodal agents for open-ended tasks in real computer "
    "environments,” in _Adv. Neural Inf. Process. Syst. (NeurIPS)_, vol. 37, 2024.",
    "S. Zhou _et al._, “WebArena: A realistic web environment for building autonomous agents,” in "
    "_Proc. Int. Conf. Learn. Represent. (ICLR)_, 2024.",
    "K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz, and M. Fritz, “Not what you’ve signed up "
    "for: Compromising real-world LLM-integrated applications with indirect prompt injection,” in _Proc. "
    "16th ACM Workshop Artif. Intell. Secur. (AISec)_, 2023, pp. 79–90, doi: 10.1145/3605764.3623985.",
    "C. Zhang _et al._, “UFO: A UI-focused agent for Windows OS interaction,” arXiv:2402.07939, 2024.",
    "OWASP Foundation, “OWASP Top 10 for Large Language Model Applications,” 2025. [Online]. "
    "Available: https://owasp.org/www-project-top-10-for-large-language-model-applications/",
    "E. Debenedetti, J. Zhang, M. Balunović, L. Beurer-Kellner, M. Fischer, and F. Tramèr, "
    "“AgentDojo: A dynamic environment to evaluate prompt injection attacks and defenses for LLM "
    "agents,” in _Adv. Neural Inf. Process. Syst. (NeurIPS), Datasets and Benchmarks Track_, 2024.",
    "Y. Ruan _et al._, “Identifying the risks of LM agents with an LM-emulated sandbox,” in _Proc. "
    "Int. Conf. Learn. Represent. (ICLR)_, 2024.",
    "J. H. Saltzer and M. D. Schroeder, “The protection of information in computer systems,” _Proc. "
    "IEEE_, vol. 63, no. 9, pp. 1278–1308, Sep. 1975, doi: 10.1109/PROC.1975.9939.",
    "A. Radford, J. W. Kim, T. Xu, G. Brockman, C. McLeavey, and I. Sutskever, “Robust speech recognition "
    "via large-scale weak supervision,” in _Proc. 40th Int. Conf. Mach. Learn. (ICML)_, PMLR, vol. 202, "
    "2023, pp. 28492–28518.",
]
for i, ref in enumerate(REFS, start=1):
    p = para(indent=False, after=1, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    add_runs(p, f"[{i}]\t" + ref, size=8)

doc.save(OUT)
print("saved", OUT)
