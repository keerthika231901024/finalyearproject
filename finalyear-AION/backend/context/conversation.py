"""Conversation memory and reference resolution.

After every workflow AION remembers which files and folders the result
involved (their *final* locations, taken from verified agent output). A later
command can then refer to them:

    "find PDFs in Downloads from this week"   ->  remembers the files found
    "move them to Desktop"                    ->  move_files(those files, Desktop)
    "open it" / "open that folder"            ->  open_in_explorer(last item / folder)
    "rename it to final.pdf"                  ->  rename_item(last item, final.pdf)
    "summarize it"                            ->  summarize_document(last document)
    "what does it say about budget?"          ->  ask_document(last document, question)
    "organize that folder" / "find duplicates there"
    "do that again"                           ->  repeats the previous workflow

Resolution is deterministic and conservative: if a reference cannot be tied to
something concrete, AION asks instead of guessing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.models.database_models import ConversationTurnRecord
from backend.models.schemas import GoalInterpretation, TaskModel

DOC_SUFFIXES = {".pdf", ".docx", ".txt", ".md", ".csv", ".log", ".rst", ".html", ".htm"}
_REF = r"(them|those(?: files| documents| pdfs| items)?|these(?: files| documents| pdfs| items)?|it|that(?: file| folder| document| paper| report| pdf)?|this(?: file| folder| document)?|the (?:same )?(?:files?|folder|documents?|paper|report|pdfs?|results?)|there|the last (?:files?|folder|document|paper|report))"
_REF_RE = re.compile(rf"\b{_REF}\b", re.IGNORECASE)
_LOCATIONS = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures",
              "music": "Music", "videos": "Videos"}


@dataclass
class Turn:
    goal: str
    workflow_id: str | None
    summary: str
    files: list[str]
    folders: list[str]


def _existing(paths: list[str]) -> list[str]:
    out, seen = [], set()
    for p in paths:
        key = p.lower()
        if key not in seen and Path(p).exists():
            seen.add(key)
            out.append(p)
    return out


def items_from_results(results: list[Any]) -> tuple[list[str], list[str]]:
    """Final locations of the files/folders a workflow produced or touched."""
    files: list[str] = []
    folders: list[str] = []
    for result in results:
        status = getattr(getattr(result, "status", None), "value", getattr(result, "status", None))
        output = getattr(result, "output", None) or {}
        if status not in ("COMPLETED", "RECOVERED") or not isinstance(output, dict):
            continue
        action = getattr(result, "action", "") or output.get("action", "")
        if action == "move_files":
            files += [r.get("path") for r in output.get("results") or [] if r.get("status") == "COMPLETED" and r.get("path")]
        elif action == "organize_directory":
            files += [m["destination"] for m in output.get("moves") or []]
            folders += output.get("created_folders") or []
            if output.get("path"):
                folders.append(output["path"])
        elif action in ("remove_duplicates",):
            continue
        elif isinstance(output.get("files"), list) and output["files"]:
            files += [f["path"] if isinstance(f, dict) else str(f) for f in output["files"]]
        elif action in ("find_files",):
            files += [f["path"] for f in (output.get("details") or {}).get("files", [])]
        path = output.get("path")
        if path and action not in ("find_files", "smart_search", "list_directory", "find_duplicates",
                                   "folder_size_report", "preview_organization", "organize_directory"):
            if Path(path).is_dir():
                folders.append(path)
            elif Path(path).is_file():
                files.append(path)
        elif path and action in ("find_files", "smart_search", "list_directory", "find_duplicates",
                                 "folder_size_report", "preview_organization"):
            folders.append(path)
    files = _existing(files)
    folders = _existing(folders + [str(Path(f).parent) for f in files[:1]])
    return files[:500], folders[:20]


class ConversationMemory:
    def __init__(self, max_turns: int = 30) -> None:
        self.max_turns = max_turns

    def record(self, goal: str, workflow_id: str | None, summary: str, files: list[str], folders: list[str]) -> None:
        with SessionLocal() as db:
            db.add(ConversationTurnRecord(goal=goal[:2000], workflow_id=workflow_id, summary=summary[:2000],
                                          files=json.dumps(files[:500]), folders=json.dumps(folders[:20])))
            db.commit()

    def record_results(self, goal: str, workflow_id: str, results: list[Any]) -> None:
        files, folders = items_from_results(results)
        ok = sum(getattr(getattr(r, "status", None), "value", "") in ("COMPLETED", "RECOVERED") for r in results)
        summary = f"{ok}/{len(results)} task(s) succeeded"
        if files:
            summary += f"; {len(files)} file(s)"
        if folders:
            summary += f"; folder {Path(folders[0]).name}"
        self.record(goal, workflow_id, summary, files, folders)

    def turns(self, limit: int = 10) -> list[Turn]:
        with SessionLocal() as db:
            rows = db.execute(select(ConversationTurnRecord).order_by(ConversationTurnRecord.id.desc())
                              .limit(limit)).scalars().all()
            return [Turn(r.goal, r.workflow_id, r.summary, json.loads(r.files or "[]"), json.loads(r.folders or "[]"))
                    for r in rows]

    def state(self, limit: int = 10) -> list[dict[str, Any]]:
        return [{"goal": t.goal, "workflow_id": t.workflow_id, "summary": t.summary,
                 "files": t.files[:20], "file_count": len(t.files), "folders": t.folders} for t in self.turns(limit)]

    def clear(self) -> None:
        with SessionLocal() as db:
            db.query(ConversationTurnRecord).delete()
            db.commit()

    # ------------------------------------------------------------ helpers

    def _last_with(self, kind: str) -> Turn | None:
        for turn in self.turns(self.max_turns):
            items = _existing(turn.files if kind == "files" else turn.folders)
            if items:
                return Turn(turn.goal, turn.workflow_id, turn.summary,
                            items if kind == "files" else turn.files, items if kind == "folders" else turn.folders)
        return None

    def last_files(self) -> list[str]:
        turn = self._last_with("files")
        return turn.files if turn else []

    def last_folder(self) -> str | None:
        turn = self._last_with("folders")
        return turn.folders[0] if turn else None

    def last_document(self) -> str | None:
        for turn in self.turns(self.max_turns):
            for f in turn.files:
                if Path(f).suffix.lower() in DOC_SUFFIXES and Path(f).is_file():
                    return f
        return None


class ClarificationNeeded(ValueError):
    """The goal refers to something AION cannot identify."""


def has_reference(goal: str) -> bool:
    return bool(_REF_RE.search(goal))


def _destination(text: str) -> tuple[str | None, str | None]:
    """(base folder, new folder name) from the part after "to"/"into"."""
    home = Path.home()
    new_folder = None
    m = re.search(r"(?:new\s+)?folder\s+(?:called|named)\s+[\"']?([\w\-. ]+?)[\"']?(?=\s+(?:on|in|at|inside)\b|[.,;]|$)",
                  text, re.IGNORECASE)
    if m:
        new_folder = m.group(1).strip()
    for word, folder in _LOCATIONS.items():
        if re.search(rf"\b{word}\b", text, re.IGNORECASE):
            return str(home / folder), new_folder
    m = re.search(r"\b(?:to|into)\s+(?:the\s+)?[\"']?([A-Za-z]:[\\/][^\"']+)[\"']?", text)
    if m:
        return m.group(1).strip(), new_folder
    return (str(home / "Downloads") if new_folder else None), new_folder


class ReferenceResolver:
    def __init__(self, memory: ConversationMemory) -> None:
        self.memory = memory

    def resolve(self, goal: str) -> GoalInterpretation | None:
        text = " ".join(goal.strip().split())
        low = text.lower()

        # "do it again" / "repeat that" / "run the same again"
        if re.search(r"\b(again|repeat (?:that|it|the last)|same (?:thing|as before))\b", low) and not re.search(
                r"\.(pdf|docx|txt)\b", low):
            turns = self.memory.turns(1)
            if not turns:
                raise ClarificationNeeded("There is no previous workflow to repeat yet.")
            return None if turns[0].workflow_id is None else GoalInterpretation(
                goal=f"__repeat__:{turns[0].workflow_id}", tasks=[])

        if not has_reference(text):
            return None
        # The goal produces its own items ("find PDFs ... and move them") or names
        # an explicit file ("delete the file a.txt"): not a reference to earlier results.
        head = re.split(r"\b(?:to|as|into)\b", text, maxsplit=1)[0]
        if re.search(r"\b(find|search|look for|list|locate|create|make|download|research)\b", low) or \
                re.search(r"[\w\-]+\.[A-Za-z0-9]{2,5}\b", head) or re.search(r"\b(called|named)\b", head, re.I):
            return None

        files = self.memory.last_files()
        folder = self.memory.last_folder()
        single = files[0] if len(files) == 1 else None
        target_item = single or (folder if re.search(r"\b(folder|there)\b", low) else None)

        def need(what: str) -> ClarificationNeeded:
            return ClarificationNeeded(f"I'm not sure which {what} you mean. Please name it, or run a search first.")

        # move / copy them to X
        m = re.search(r"\b(move|copy)\b(.*?)\b(?:to|into)\b(.*)$", text, re.IGNORECASE)
        if m and _REF_RE.search(m.group(2) or ""):
            verb = m.group(1).lower()
            base, new_folder = _destination(m.group(3))
            if not base:
                raise ClarificationNeeded("Where should I put them? Say Desktop, Documents, Downloads or a folder name.")
            if not files:
                raise need("files")
            tasks: list[TaskModel] = []
            dest = base
            if new_folder:
                tasks.append(TaskModel(id="task_1", action="create_folder", agent="FileAgent",
                                       parameters={"parent": base, "name": new_folder}))
                dest = str(Path(base) / new_folder)
            n = len(tasks)
            if verb == "move":
                tasks.append(TaskModel(id=f"task_{n + 1}", action="move_files", agent="FileAgent",
                                       parameters={"files": files, "destination_directory": dest},
                                       depends_on=[t.id for t in tasks]))
            else:
                for i, f in enumerate(files[:50]):
                    tasks.append(TaskModel(id=f"task_{n + i + 1}", action="copy_item", agent="FileAgent",
                                           parameters={"source": f, "destination": dest}))
            tasks.append(TaskModel(id=f"task_{len(tasks) + 1}", action="verify", agent="FileAgent",
                                   parameters={"path": dest}))
            return GoalInterpretation(goal=f"{verb.capitalize()} {len(files)} file(s) from the previous result to "
                                           f"{Path(dest).name}", tasks=tasks)

        # delete / remove them
        if re.search(r"\b(delete|remove|trash|bin)\b", low):
            if not files:
                raise need("files")
            if len(files) > 50:
                raise ClarificationNeeded("That refers to more than 50 files; please narrow it down first.")
            tasks = [TaskModel(id=f"task_{i + 1}", action="delete_item", agent="FileAgent", parameters={"path": f})
                     for i, f in enumerate(files)]
            return GoalInterpretation(goal=f"Move {len(files)} file(s) from the previous result to the Recycle Bin",
                                      tasks=tasks)

        # rename it to X
        m = re.search(r"\brename\b.*?\b(?:to|as)\s+[\"']?([^\"']+?)[\"']?\s*$", text, re.IGNORECASE)
        if m:
            item = target_item or single
            if not item:
                raise need("item")
            new_name = m.group(1).strip().rstrip(".")
            if not Path(new_name).suffix and Path(item).suffix:
                new_name += Path(item).suffix
            return GoalInterpretation(goal=f"Rename {Path(item).name} to {new_name}", tasks=[
                TaskModel(id="task_1", action="rename_item", agent="FileAgent",
                          parameters={"source": item, "new_name": new_name}),
                TaskModel(id="task_2", action="verify", agent="FileAgent",
                          parameters={"path": str(Path(item).parent / new_name)}),
            ])

        # summarize it / what does it say about X
        if re.search(r"\bsummar(y|i[sz]e)\b|\bkey points\b|\btl;?dr\b", low):
            doc = (single if single and Path(single).suffix.lower() in DOC_SUFFIXES else None) or self.memory.last_document()
            if not doc:
                raise need("document")
            return GoalInterpretation(goal=f"Summarise {Path(doc).name}", tasks=[
                TaskModel(id="task_1", action="summarize_document", agent="DocumentAgent", parameters={"path": doc})])
        m = re.search(r"\b(?:what|how|why|when|who|which|does|do)\b.*?\b(?:say|says|mention|mentions|tell|about)\b\s*(?:about\s+)?(.+?)\??$",
                      text, re.IGNORECASE)
        if m:
            doc = self.memory.last_document()
            if not doc:
                raise need("document")
            question = m.group(1).strip() or text
            return GoalInterpretation(goal=f"Ask {Path(doc).name}: {question}", tasks=[
                TaskModel(id="task_1", action="ask_document", agent="DocumentAgent",
                          parameters={"path": doc, "question": question})])

        # organize that folder / find duplicates there / size of it
        if re.search(r"\b(organi[sz]e|sort|tidy)\b", low):
            if not folder:
                raise need("folder")
            return GoalInterpretation(goal=f"Organise {Path(folder).name}", tasks=[
                TaskModel(id="task_1", action="preview_organization", agent="OrganizerAgent",
                          parameters={"directory": folder}),
                TaskModel(id="task_2", action="organize_directory", agent="OrganizerAgent",
                          parameters={"directory": folder}, depends_on=["task_1"])])
        if "duplicate" in low:
            if not folder:
                raise need("folder")
            return GoalInterpretation(goal=f"Find duplicate files in {Path(folder).name}", tasks=[
                TaskModel(id="task_1", action="find_duplicates", agent="DuplicateAgent",
                          parameters={"directory": folder})])

        # open it / open that folder / show them
        if re.search(r"\b(open|show|reveal)\b", low):
            item = target_item or (folder if len(files) != 1 else files[0])
            if not item:
                raise need("item")
            return GoalInterpretation(goal=f"Open {Path(item).name} in File Explorer", tasks=[
                TaskModel(id="task_1", action="open_in_explorer", agent="FileAgent", parameters={"path": item})])

        return None
