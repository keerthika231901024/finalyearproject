"""Deterministic understanding of the requests handled by AION's newer agents.

Checked before the original rules (and before the optional LLM), so these
requests are always understood the same way, with or without an API key:

* Organizer    "organize my Downloads", "sort Desktop by date", "preview organizing Documents"
* Duplicates   "find duplicate files in Downloads", "remove duplicates in Pictures"
* Documents    "summarize report.pdf", "what does notes.docx say about budget",
               "compare a.pdf and b.pdf"
* System       "how is my PC doing", "system health", "what is taking space in Downloads"
* Smart search "find PDFs in Downloads from last week bigger than 5 MB [and move them to Desktop]"
"""

from __future__ import annotations

import re
from pathlib import Path

from backend.models.schemas import GoalInterpretation, TaskModel

LOCATIONS = {"downloads": "Downloads", "desktop": "Desktop", "documents": "Documents", "pictures": "Pictures",
             "photos": "Pictures", "music": "Music", "videos": "Videos", "home": ""}

TYPE_WORDS = [
    (r"\bpdfs?\b", [".pdf"]),
    (r"\b(word (?:files?|documents?|docs?)|docx)\b", [".doc", ".docx"]),
    (r"\b(excel|spreadsheets?|xlsx|csv)\b", [".xls", ".xlsx", ".csv"]),
    (r"\b(presentations?|slides|powerpoints?|pptx?)\b", [".ppt", ".pptx"]),
    (r"\b(images?|photos?|pictures?|screenshots?|jpe?gs?|pngs?)\b", [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic"]),
    (r"\b(videos?|movies?|mp4s?)\b", [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"]),
    (r"\b(music|songs?|audio|mp3s?)\b", [".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"]),
    (r"\b(zips?|archives?|compressed files?)\b", [".zip", ".rar", ".7z", ".tar", ".gz"]),
    (r"\b(installers?|setups?|setup files?|exe files?)\b", [".exe", ".msi"]),
    (r"\b(code files?|source files?|python files?|scripts?)\b", [".py", ".js", ".ts", ".java", ".c", ".cpp", ".cs", ".ipynb"]),
    (r"\b(text files?|txt files?|notes)\b", [".txt", ".md"]),
    (r"\b(documents|docs)\b", [".pdf", ".doc", ".docx", ".txt", ".odt", ".rtf", ".pptx", ".xlsx"]),
]
_DOC_NAME = r"[\"']?([\w\-. ()]+?\.(?:pdf|docx|txt|md|csv|log|html?))[\"']?"


def _home() -> Path:
    return Path.home()


# A full Windows path, quoted or not. Unquoted paths may contain spaces, so the
# match is trimmed afterwards (see _trim_path).
_ABS_PATH = re.compile(r"[\"']([A-Za-z]:[\\/][^\"'\n]*)[\"']|(?<![\w])([A-Za-z]:[\\/][^\"'\n<>|?*]*)")
_PATH_STOP = re.compile(r"\s+(?:and|then|by|from|into|to|bigger|larger|smaller|older|newer|modified|changed|"
                        r"last|this|that|with|without|named|called|for|about|please)\b.*$", re.I)
_NAMED_FOLDER = re.compile(r"\b(?:the\s+|my\s+)?([\w\-.]+(?:\s[\w\-.]+)?)\s+folder\b|"
                           r"\bfolder\s+(?:called|named)\s+[\"']?([\w\-. ]+?)[\"']?(?=$|\s+(?:and|on|in|to|by)\b|[,.?!])",
                           re.I)
_NOT_FOLDER_NAMES = {"this", "that", "the", "my", "a", "new", "same", "each", "every", "your", "home",
                     *LOCATIONS.keys()}


def _trim_path(raw: str) -> str:
    """The longest leading part of `raw` that exists; otherwise cut at the first filler word."""
    raw = raw.rstrip(" .,;!?")
    words = raw.split(" ")
    for n in range(len(words), 0, -1):
        candidate = " ".join(words[:n]).rstrip(" .,;!?")
        if Path(candidate).exists():
            return candidate
    return _PATH_STOP.sub("", raw).rstrip(" .,;!?")


def _as_folder(path: str) -> str:
    p = Path(path)
    return str(p.parent) if p.is_file() else str(p)


def absolute_paths(goal: str) -> list[tuple[int, int, str]]:
    """(start, end, path) of every full Windows path written in the goal."""
    found = []
    for m in _ABS_PATH.finditer(goal):
        if m.group(1):
            found.append((m.start(), m.end(), m.group(1).strip()))
        else:
            path = _trim_path(m.group(2))
            found.append((m.start(), m.start() + len(path), path))
    return found


def location_mentions(goal: str) -> list[tuple[int, str]]:
    """Folders named in the goal, in order: full paths, existing named folders, and the usual places."""
    found = []
    spans = []
    for start, end, path in absolute_paths(goal):
        found.append((start, _as_folder(path)))
        spans.append((start, end))

    def inside_path(pos: int) -> bool:
        return any(s <= pos < e for s, e in spans)

    for m in _NAMED_FOLDER.finditer(goal):
        name = (m.group(1) or m.group(2) or "").strip()
        if inside_path(m.start()) or not name or name.lower() in _NOT_FOLDER_NAMES \
                or name.lower().split()[-1] in _NOT_FOLDER_NAMES:
            continue
        for base in (_home(), _home() / "Desktop", _home() / "Documents", _home() / "Downloads"):
            if (base / name).is_dir():
                found.append((m.start(), str(base / name)))
                spans.append((m.start(), m.end()))
                break

    for word, folder in LOCATIONS.items():
        for m in re.finditer(rf"\b{word}\b", goal, re.IGNORECASE):
            if not inside_path(m.start()):
                found.append((m.start(), str(_home() / folder) if folder else str(_home())))
    return sorted(found)


def first_location(goal: str, default: str = "Downloads") -> str:
    found = location_mentions(goal)
    return found[0][1] if found else str(_home() / default)


def find_document(name: str, goal: str) -> str:
    """Resolve a document name to a path: the mentioned location first, then the usual folders."""
    name = name.strip().strip("\"'")
    if re.match(r"^[A-Za-z]:[\\/]", name):
        return name
    candidates = [Path(p) for _, p in location_mentions(goal)] + [
        _home() / "Downloads", _home() / "Documents", _home() / "Desktop"]
    # Names may contain spaces, so the match can carry words of the request in front
    # ("summarize Budget Report.pdf"). Try the longest existing tail first.
    words = name.split(" ")
    tails = [" ".join(words[i:]) for i in range(len(words))]
    for tail in tails:
        for folder in candidates:
            if (folder / tail).is_file():
                return str(folder / tail)
    lead = re.compile(r"^(?:(?:please|summari[sz]e|summary of|the|file|document|does|do|did|what|how|why|"
                      r"when|who|which|ask|search|look in|check|in|of|for|about|compare|and|with|to|my|key points|"
                      r"main points)\s+)+", re.I)
    return str(candidates[0] / (lead.sub("", name) or name))


def _number(text: str) -> float:
    return float(text)


def parse_search_filters(goal: str) -> dict:
    # A full path names a place: its folder names are not file types or filters.
    for start, end, _ in reversed(absolute_paths(goal)):
        goal = goal[:start] + " " + goal[end:]
    low = goal.lower()
    # "in Documents" / "from Pictures" name a place, not a file type.
    type_text = re.sub(r"\b(in|from|on|to|into|inside|under)\s+(?:my\s+|the\s+)?"
                       r"(downloads|desktop|documents|pictures|photos|music|videos)\b(?:\s+folder)?", " ", low)
    filters: dict = {}
    exts: list[str] = []
    for pattern, values in TYPE_WORDS:
        if re.search(pattern, type_text):
            exts += [v for v in values if v not in exts]
    exts += [e.lower() for e in re.findall(r"(?<![\w])\.(?:[a-z0-9]{2,5})\b", low) if e not in exts]
    if exts:
        filters["extensions"] = exts

    days = None
    if re.search(r"\btoday\b", low):
        days = 1
    elif re.search(r"\byesterday\b", low):
        days = 2
    elif m := re.search(r"\b(?:last|past|previous)\s+(\d+)\s+(day|week|month)s?\b", low):
        days = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
    elif re.search(r"\b(this|last|past) week\b", low):
        days = 7
    elif re.search(r"\b(this|last|past) month\b", low):
        days = 30
    elif re.search(r"\b(this|last|past) year\b", low):
        days = 365
    elif re.search(r"\brecent(ly)?\b", low):
        days = 7
    if days:
        filters["modified_within_days"] = days
    if m := re.search(r"\bolder than\s+(\d+)\s+(day|week|month|year)s?\b", low):
        filters["older_than_days"] = int(m.group(1)) * {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)]
    elif re.search(r"\bold files\b", low):
        filters["older_than_days"] = 180

    unit = {"kb": 1 / 1024, "mb": 1, "gb": 1024}
    if m := re.search(r"\b(?:bigger|larger|more|greater|over|above|at least)\s+(?:than\s+)?(\d+(?:\.\d+)?)\s*(kb|mb|gb)\b", low):
        filters["min_size_mb"] = round(_number(m.group(1)) * unit[m.group(2)], 4)
    elif re.search(r"\b(big|large|huge) files\b", low):
        filters["min_size_mb"] = 100
    if m := re.search(r"\b(?:smaller|less|under|below|at most)\s+(?:than\s+)?(\d+(?:\.\d+)?)\s*(kb|mb|gb)\b", low):
        filters["max_size_mb"] = round(_number(m.group(1)) * unit[m.group(2)], 4)

    if m := re.search(r"\b(?:named|called|containing|with)\s+[\"']?([\w\-. ]+?)[\"']?\s+in (?:the|their) name\b", goal, re.I):
        filters["name_contains"] = m.group(1).strip()
    elif m := re.search(r"\b(?:named|called)\s+[\"']([^\"']+)[\"']", goal, re.I):
        filters["name_contains"] = m.group(1).strip()
    elif m := re.search(r"\bwith\s+[\"']([^\"']+)[\"']\s*in\b", goal, re.I):
        filters["name_contains"] = m.group(1).strip()
    return filters


def interpret_skill(goal: str) -> GoalInterpretation | None:
    from backend.services.llm.everyday import interpret_everyday, translate_command

    everyday = interpret_everyday(goal)
    if everyday is not None:
        return everyday
    text = " ".join(translate_command(goal).strip().split())
    low = text.lower()

    # ---------------------------------------------------------------- system
    if re.search(r"\b(system|pc|computer|laptop|machine)\s+(health|status|check|performance)\b", low) or \
            re.search(r"\bhow (is|'s) my (pc|computer|laptop|system|machine)\b", low) or \
            re.search(r"\b(about|details of|info on|information about) (my|this) (pc|computer|laptop|system|machine)\b", low) or \
            re.search(r"\b(pc|computer|laptop|system) (info|information|details|specs)\b", low) or \
            re.search(r"\b(health check|why is my (pc|computer|laptop) slow|cpu usage|ram usage|memory usage|battery (level|status))\b", low) or \
            re.search(r"\b(how much|what'?s? (?:my|the)) battery\b|\bbattery (left|percentage|charge)\b", low) or \
            re.search(r"\b(pc|computer|laptop|system|machine) (is )?(running |very |so |too )*slow\b", low):
        return GoalInterpretation(goal="Check PC health", tasks=[
            TaskModel(id="task_1", action="system_health", agent="SystemAgent", parameters={})])

    if re.search(r"\b(taking|using|eating|wasting|filling)\b.*\b(space|storage|disk)\b", low) or \
            re.search(r"\b(folder size|disk usage|storage usage|biggest files|largest files|size of (my )?\w+ folder)\b", low):
        directory = first_location(text, "Downloads")
        return GoalInterpretation(goal=f"Analyse storage use in {Path(directory).name or 'home'}", tasks=[
            TaskModel(id="task_1", action="folder_size_report", agent="SystemAgent",
                      parameters={"directory": directory})])

    # ------------------------------------------------------------ duplicates
    if re.search(r"\bduplicat(e|es|ed)\b|\bidentical files\b|\bsame files\b", low):
        directory = first_location(text, "Downloads")
        tasks = [TaskModel(id="task_1", action="find_duplicates", agent="DuplicateAgent",
                           parameters={"directory": directory})]
        if re.search(r"\b(remove|delete|clean|clear|get rid of|trash)\b", low):
            tasks.append(TaskModel(id="task_2", action="remove_duplicates", agent="DuplicateAgent",
                                   parameters={"files": "__from_task_1__", "directory": directory},
                                   depends_on=["task_1"]))
            return GoalInterpretation(goal=f"Remove duplicate files in {Path(directory).name}", tasks=tasks)
        return GoalInterpretation(goal=f"Find duplicate files in {Path(directory).name}", tasks=tasks)

    # ------------------------------------------------------------- documents
    m = re.search(rf"\bcompare\s+{_DOC_NAME}\s+(?:and|with|to|vs\.?|versus)\s+{_DOC_NAME}", text, re.I)
    if m:
        a, b = find_document(m.group(1), text), find_document(m.group(2), text)
        return GoalInterpretation(goal=f"Compare {Path(a).name} and {Path(b).name}", tasks=[
            TaskModel(id="task_1", action="compare_documents", agent="DocumentAgent",
                      parameters={"path_a": a, "path_b": b})])

    m = re.search(rf"\b(?:what|how|why|when|who|which|does|do)\b.*?{_DOC_NAME}\s+(?:say|says|mention|tell us)\s+about\s+(.+?)\??$",
                  text, re.I) or re.search(rf"\b(?:ask|search|look in|check)\s+{_DOC_NAME}\s+(?:about|for)\s+(.+?)\??$", text, re.I) \
        or re.search(rf"\bin\s+{_DOC_NAME}\s*,\s*(.+?)\??$", text, re.I)
    if m:
        path = find_document(m.group(1), text)
        return GoalInterpretation(goal=f"Ask {Path(path).name}: {m.group(2)}", tasks=[
            TaskModel(id="task_1", action="ask_document", agent="DocumentAgent",
                      parameters={"path": path, "question": m.group(2).strip()})])

    if re.search(r"\b(summar(y|i[sz]e|ise)|key points|tl;?dr|main points)\b", low):
        m = re.search(_DOC_NAME, text, re.I)
        if m:
            path = find_document(m.group(1), text)
            return GoalInterpretation(goal=f"Summarise {Path(path).name}", tasks=[
                TaskModel(id="task_1", action="summarize_document", agent="DocumentAgent",
                          parameters={"path": path})])

    # ------------------------------------------------------------- organizer
    if re.search(r"\b(organi[sz](e|ing)|sort(ing)?|tidy(ing)?( up)?|clean(ing)? up|arrang(e|ing)|declutter(ing)?)\b", low) \
            and not re.search(r"\bpdfs?\b", low):
        directory = first_location(text, "Downloads")
        mode = "date" if re.search(r"\b(by|per)\s+(date|month|year)\b", low) else "type"
        preview = TaskModel(id="task_1", action="preview_organization", agent="OrganizerAgent",
                            parameters={"directory": directory, "mode": mode})
        name = Path(directory).name
        if re.search(r"\b(preview|what would|show me how|dry run|without moving)\b", low):
            return GoalInterpretation(goal=f"Preview organising {name}", tasks=[preview])
        return GoalInterpretation(goal=f"Organise {name} by {'month' if mode == 'date' else 'file type'}", tasks=[
            preview,
            TaskModel(id="task_2", action="organize_directory", agent="OrganizerAgent",
                      parameters={"directory": directory, "mode": mode}, depends_on=["task_1"]),
        ])

    # ---------------------------------------------------------- smart search
    if re.match(r"^(?:please\s+)?(find|search(?: for)?|show(?: me)?|list|look for|locate|get)\b", low):
        filters = parse_search_filters(text)
        has_filter = any(k in filters for k in ("modified_within_days", "older_than_days", "min_size_mb",
                                                "max_size_mb", "name_contains", "extensions"))
        if has_filter and "chrome" not in low and "web" not in low and "online" not in low:
            mentions = location_mentions(text)
            chain = re.search(r"\b(?:and|then)\s+(move|copy)\s+(?:them|those|these|all of them|it)\s+(?:to|into)\s+(.+)$",
                              text, re.I)
            search_part = text[:chain.start()] if chain else text
            src_mentions = [p for pos, p in mentions if pos < len(search_part)]
            directory = src_mentions[0] if src_mentions else str(_home() / "Downloads")
            tasks = [TaskModel(id="task_1", action="smart_search", agent="SearchAgent",
                               parameters={"directory": directory, **filters})]
            if chain:
                dest_mentions = [p for pos, p in mentions if pos >= chain.start()]
                if not dest_mentions:
                    return None
                destination = dest_mentions[0]
                if chain.group(1).lower() == "move":
                    tasks.append(TaskModel(id="task_2", action="move_files", agent="FileAgent",
                                           parameters={"files": "__from_task_1__",
                                                       "destination_directory": destination},
                                           depends_on=["task_1"]))
                    return GoalInterpretation(goal=f"Find files in {Path(directory).name} and move them to "
                                                   f"{Path(destination).name}", tasks=tasks)
                return None  # copying a search result set is not supported as one step
            return GoalInterpretation(goal=f"Search {Path(directory).name or 'home'} for matching files", tasks=tasks)

    return None
