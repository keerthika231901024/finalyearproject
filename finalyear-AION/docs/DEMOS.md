# AION - Demonstration Scripts

Eight short demos (2-4 minutes each) for reviews, viva and the IEEE paper presentation.
Every demo runs on a **disposable demo folder**, never on your real Downloads or Documents.

## Before you start

1. Create the demo folder (run once; it refuses to overwrite an existing folder):

   ```bat
   ..\.venv\Scripts\python.exe scripts\make_demo_sandbox.py
   ```

   This creates `%USERPROFILE%\AION-Demo` containing mixed files: two identical copies
   of a 2-page PDF report, a Word file, text notes, images, an MP3, a ZIP, an installer,
   a Python script and a partial download (`.crdownload`).
   To use a different place: `python scripts\make_demo_sandbox.py D:\Demo\AION-Demo`.
2. Start AION: `run_desktop.bat` (desktop window, tray icon, **Ctrl+Shift+Space**), or
   `run_backend.bat` plus `npm run dev` in `frontend` and open http://127.0.0.1:5173.
3. In the Assistant you can name the folder as **"the AION-Demo folder"** or by its full path
   (for example `C:\Users\<you>\AION-Demo`).
4. To repeat the demos, delete the folder yourself and run the script again.

---

## Demo 1 - Downloads Organizer with one-click Undo

**Say:** "Organize the AION-Demo folder"

**Show:**
1. AION plans two steps: a preview and the organize step. The first run asks for permission
   for that folder only; point out the scope shown in the dialog.
2. After running, open the folder: files are in `Documents`, `Images`, `Audio`, `Archives`,
   `Installers`, `Code`. The `.crdownload` file stayed where it was (partial downloads are skipped).
3. **Say:** "Undo that". AION lists exactly what it will put back, then moves every file back
   and removes the now-empty folders.

**Talking point:** Each change is journaled from the verified result of the action, so undo
reverses what actually happened, not what was planned. Undo passes through the same security gate.

## Demo 2 - Duplicate Finder (Recycle Bin and restore)

**Say:** "Find duplicate files in the AION-Demo folder"

**Show:**
1. AION finds three groups (the copied PDF, `todo - Copy.txt` and the two identical PNG images)
   and the space they waste. Duplicates are matched by content (SHA-256), not by name.
2. **Say:** "Remove duplicates in the AION-Demo folder". The high-risk confirmation appears:
   files go to the Recycle Bin, and the original of each group is always kept.
3. Open the Recycle Bin to show the files, then go to **History & Undo** and click **Undo**:
   the files are restored from the Recycle Bin to their original places.

## Demo 3 - Document Intelligence (works offline)

**Say, one at a time:**
- "Summarize Budget Report Q3.pdf in the AION-Demo folder"
- "What does it say about cloud hosting?" (AION remembers which document "it" is)
- "Compare Meeting Notes.docx and meeting-notes.txt in the AION-Demo folder"

**Show:** the summary sentences come word for word from the document, each with its page number.
The answer to the follow-up question quotes the matching passages from the same report. The comparison shows a similarity score
and the content that is shared and the content that is unique to each file.

**Talking point:** extractive, not generative: nothing is invented and no API key is needed.

## Demo 4 - Smart Search and conversation memory

**Say:**
1. "Find pdf files in the AION-Demo folder"
2. "Move them to the Desktop" (AION knows what "them" means from the previous result)
3. "Undo that"

**Show:** the context chip on the plan ("uses previous result"). If you say "move them" with no
history, AION asks a question instead of guessing. The **Memory** page shows the recent turns.

## Demo 5 - PC Health and Storage Analyzer

**Say:** "How is my PC doing?" then "What is taking space in the AION-Demo folder?"

**Show:** CPU, memory, disk and battery, the heaviest programs, a health score, and plain-language
advice. Both actions are read-only: AION never closes programs or deletes anything here.

## Demo 6 - Comparative research paper (IEEE style)

**Say:** "Compare electric cars and petrol cars and save the PDF in the AION-Demo folder"

**Show:** the live research stages (search, filter, extract, write, verify). Open the PDF:
abstract, methodology, **TABLE II - Literature Review Matrix**, a **Comparative Analysis** section
with a subsection per subject, and numbered references to real sources.

**Talking point:** every factual sentence carries a citation to the source it was taken from;
sentences without a citation are AION's own connecting text. Requires an internet connection.

## Demo 7 - Workflow learning, suggestions and scheduling

**Do:** run "Find pdf files in the AION-Demo folder" three times (from the Assistant or the chip).

**Show:**
1. After the third successful run AION offers to save it as a learned workflow.
   Open **Learned Workflows**: the run count and success rate it is based on are shown.
2. Run it again from there with one click, rename it, then add a **schedule**
   (for example every 60 minutes). High-risk workflows such as deletions cannot be scheduled.
3. **Talking point:** this is pattern detection over recorded runs (3 runs, at least 80% successful),
   not model training.

## Demo 8 - Security, monitoring and evaluation

**Show:**
1. **Say:** "Delete C:\Windows\System32" - the plan is shown but marked blocked (protected
   system path) and cannot be run.
2. **Security** page: granted permissions (revoke one live), the audit log filtered by `BLOCKED`,
   and the allowlist of actions with their risk levels. Point out there is no shell or
   "run command" action: AION can only do what is on this list.
3. **Live Monitor**: run any demo in a second window and watch live events stream in, plus success
   rate per agent and runs per day.
4. **Evaluation** → **Run benchmark**: 22 interpretation cases, 16 attack-style requests and
   10 real workflows executed inside a temporary sandbox. Results are saved as JSON and Markdown
   in `evaluation/results/` for the paper. Command-line version:
   `..\.venv\Scripts\python.exe -m backend.evaluation.benchmark`.
