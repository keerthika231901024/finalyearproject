from __future__ import annotations

import re
from uuid import uuid4

from pydantic import ValidationError

from backend.core.config import settings
from backend.models.schemas import GoalInterpretation, TaskModel
from backend.services.llm.base_provider import BaseLLMProvider
from backend.services.llm.openai_provider import OpenAIProvider


class GoalInterpreter:
    def __init__(self, provider: BaseLLMProvider | None = None, use_local_ai: bool = True) -> None:
        self.provider = provider
        self.use_local_ai = use_local_ai  # Ollama fallback for requests the rules don't understand
        if not self.provider and settings.openai_api_key:
            self.provider = OpenAIProvider(api_key=settings.openai_api_key)

    _RESEARCH_ACTIONS = r"(?:create|make|generate|save|write|produce|export|prepare|build|put|store|compile|give|send|open)"

    @staticmethod
    def _fallback_research_topic(goal: str) -> str:
        """Extract only the subject to research, tolerating typos such as "reasearch"."""
        import difflib

        text = " ".join(goal.strip().split())
        text = re.sub(r"^(?:please|kindly|can you|could you|would you|i want you to|i need you to)\s+", "",
                      text, flags=re.IGNORECASE)
        text = re.sub(
            r"^(?:write|create|make|prepare|generate|produce|compile|do)\s+(?:me\s+)?(?:a|an)?\s*"
            r"(?:detailed|short|full|complete|comprehensive|brief|good)?\s*(?:research\s+)?"
            r"(?:report|paper|document|pdf|review|summary|study)\s+(?:on|about|of|regarding|into)\s+",
            "", text, flags=re.IGNORECASE)
        words = text.split(" ")
        if words:
            first = words[0].lower().strip(",:;")
            if difflib.SequenceMatcher(None, first, "research").ratio() >= 0.75 or first in {
                "investigate", "explore", "study", "analyse", "analyze", "survey"}:
                words = words[1:]
            elif first == "look" and len(words) > 1 and words[1].lower() == "into":
                words = words[2:]
        text = " ".join(words)
        for _ in range(2):
            text = re.sub(r"^(?:in\s?to|on|about|regarding|the topic of|topic|of)\s+", "", text,
                          flags=re.IGNORECASE)
        text = re.split(
            rf"(?:,|;|\.\s|\s+and|\s+then)\s*(?:then\s+)?{GoalInterpreter._RESEARCH_ACTIONS}\b",
            text, maxsplit=1, flags=re.IGNORECASE)[0]
        text = re.sub(r"\s+(?:and\s+)?(?:save|put|export|store)\b.*$", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+(?:in|as|into)\s+(?:a\s+)?(?:pdf|docx|word)\b.*$", "", text, flags=re.IGNORECASE)
        return text.strip(" \t\r\n.,;:-") or goal.strip()

    @staticmethod
    def parse_comparison(topic: str) -> list[str] | None:
        """["electric cars", "petrol cars"] for "compare electric cars and petrol cars" / "X vs Y"."""
        text = re.sub(r"^(?:and\s+)?(?:compare|comparing|comparison (?:of|between)|difference between|"
                      r"differences between)\s+", "", topic.strip(), flags=re.IGNORECASE)
        explicit = text != topic.strip()
        pattern = r"^(.+?)\s+(?:vs\.?|versus|compared (?:to|with))\s+(.+)$"
        if explicit:
            pattern = r"^(.+?)\s+(?:and|with|to|vs\.?|versus|compared (?:to|with))\s+(.+)$"
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if not match:
            return None
        a, b = (part.strip(" .,;:") for part in match.groups())
        if not a or not b or a.lower() == b.lower():
            return None
        return [a[:120], b[:120]]

    @staticmethod
    def is_research_goal(goal: str) -> bool:
        """True for requests that belong to the research-and-document workflow."""
        import difflib

        text = goal.strip().lower()
        text = re.sub(r"^(?:please|kindly|can you|could you|i want you to|i need you to)\s+", "", text)
        first = text.split(" ", 1)[0].strip(",:;") if text else ""
        if first and difflib.SequenceMatcher(None, first, "research").ratio() >= 0.75:
            return True
        if re.match(r"^(?:write|create|make|prepare|generate|produce)\s+(?:me\s+)?(?:a|an)?\s*(?:\w+\s+)?"
                    r"(?:research\s+)?(?:paper|report|literature review|review article)\s+(?:on|about|of)\b", text):
            return True
        return bool(re.match(r"^(?:compare|comparison (?:of|between))\b", text)) and not re.search(
            r"\.(?:pdf|docx|txt|md)\b", text)

    @staticmethod
    def parse_research_destination(goal: str) -> dict[str, str | None]:
        """Where and in which format to save a research document (deterministic, never LLM)."""
        text = goal.lower()
        output_format = "docx" if re.search(r"\b(docx|word document|word file|ms word|in word)\b", text) else "pdf"
        location = "downloads"
        save_clause = re.search(r"\b(save|put|store|export|keep)\b.*$", text)
        scope = save_clause.group(0) if save_clause else text
        for name in ("desktop", "documents", "downloads"):
            if re.search(rf"\b{name}\b", scope):
                location = name
                break
        folder = None
        match = re.search(
            r"(?:new\s+)?folder\s+(?:called|named)\s+[\"']?([A-Za-z0-9][\w\- ]{0,60}?)[\"']?"
            r"(?=\s+(?:on|in|at|under|inside)\b|[.,;]|$)", goal, flags=re.IGNORECASE)
        if not match:
            match = re.search(r"\b(?:in|into|to)\s+(?:my|the)\s+([A-Za-z0-9][\w\-]{0,40})\s+folder\b",
                              goal, flags=re.IGNORECASE)
            if match and match.group(1).lower() in {"desktop", "documents", "downloads", "home"}:
                if match.group(1).lower() != "home":
                    location = match.group(1).lower()
                match = None
        if match:
            folder = match.group(1).strip()
        return {"format": output_format, "location": location, "folder": folder}

    def interpret_research_goal(self, goal: str) -> dict[str, str]:
        """Understand a research-and-document goal without changing normal workflows."""
        from backend.research.synthesis import headline_case

        destination = self.parse_research_destination(goal)
        fallback_topic = self._fallback_research_topic(goal)
        topic, title = fallback_topic, None
        if self.provider:
            try:
                data = self.provider.complete_json(
                    system_prompt=(
                        "Understand a user's research-and-document-generation goal. "
                        "Return strict JSON with non-empty string keys 'topic' and 'title'. "
                        "The topic must contain only the subject to research, not file actions. "
                        "Correct obvious spelling mistakes in the topic."
                    ),
                    user_prompt=goal,
                )
                if isinstance(data.get("topic"), str) and data["topic"].strip():
                    topic = data["topic"].strip()
                if isinstance(data.get("title"), str) and data["title"].strip():
                    title = data["title"].strip()
            except Exception:
                pass
        topic = topic[:300]
        comparison = self.parse_comparison(topic)
        if comparison:
            topic = f"{comparison[0]} vs {comparison[1]}"
            if not title:
                title = (f"{headline_case(comparison[0])} Versus {headline_case(comparison[1])}: "
                         "A Comparative Evidence-Based Review")
        return {
            "goal": goal.strip(),
            "topic": topic,
            "comparison": comparison,
            "title": (title or f"{headline_case(topic)}: An Evidence-Based Review")[:200],
            "format": destination["format"] or "pdf",
            "location": destination["location"] or "downloads",
            "folder": destination["folder"],
        }

    @staticmethod
    def _resolve_location(goal: str, default: str = "Downloads") -> str:
        text = goal.lower()
        home = __import__("pathlib").Path.home()

        if "downloads" in text:
            return str((home / "Downloads").resolve())
        if "desktop" in text:
            return str((home / "Desktop").resolve())
        if "documents" in text:
            return str((home / "Documents").resolve())
        if "home" in text:
            return str(home.resolve())

        for token in ["downloads", "documents", "desktop", "home"]:
            match = re.search(rf"(?:in|on|inside|my)\s+(?:the\s+)?{token}(?:\s+folder)?", goal, flags=re.IGNORECASE)
            if match:
                if token == "downloads":
                    return str((home / "Downloads").resolve())
                if token == "documents":
                    return str((home / "Documents").resolve())
                if token == "desktop":
                    return str((home / "Desktop").resolve())
                if token == "home":
                    return str(home.resolve())

        # If the goal describes a folder path like "inside AION_Project", prefer that folder if it exists.
        inside_match = re.search(r"(?:inside|in)\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
        if inside_match:
            candidate_name = inside_match.group(1)
            for base_name in ["Downloads", "Desktop", "Documents"]:
                candidate = (home / base_name / candidate_name).resolve()
                if candidate.exists() and candidate.is_dir():
                    return str(candidate)

        return str((home / default).resolve())

    def _heuristic_interpret(self, goal: str) -> GoalInterpretation:
        from backend.services.llm.skills import interpret_skill

        skill = interpret_skill(goal)
        if skill is not None:
            return skill

        # Keyword rules read the request without the text of any full path in it:
        # a folder named "create_reports" must not turn "delete <path>" into a create.
        from backend.services.llm.skills import absolute_paths

        text = goal
        for start, end, _ in reversed(absolute_paths(goal)):
            text = text[:start] + " <path> " + text[end:]
        text = text.lower()
        tasks: list[TaskModel] = []

        # Pattern 0: PDF organization (checked before the generic create-folder rule,
        # otherwise "create a folder ... and move all PDFs" loses the move step)
        if "pdf" in text and "download" in text and ("move" in text or "organize" in text):
            folder_match = re.search(r"called\s+([a-zA-Z0-9_\-]+)", goal)
            folder_name = folder_match.group(1) if folder_match else "AION_Demo"
            downloads = str((__import__("pathlib").Path.home() / "Downloads").resolve())

            tasks = [
                TaskModel(
                    id="task_1",
                    action="find_files",
                    agent="FileAgent",
                    parameters={"directory": downloads, "extension": ".pdf", "recursive": False},
                ),
                TaskModel(
                    id="task_2",
                    action="create_folder",
                    agent="FileAgent",
                    parameters={"parent": downloads, "name": folder_name},
                ),
                TaskModel(
                    id="task_3",
                    action="move_files",
                    agent="FileAgent",
                    parameters={
                        "files": "__from_task_1__",
                        "destination_directory": str(
                            (__import__("pathlib").Path(downloads) / folder_name).resolve()
                        ),
                    },
                ),
                TaskModel(
                    id="task_4",
                    action="verify",
                    agent="FileAgent",
                    parameters={"path": str((__import__("pathlib").Path(downloads) / folder_name).resolve())},
                ),
            ]
            return GoalInterpretation(goal="Organize PDF files in Downloads", tasks=tasks)

        # Pattern 1: Create folder
        if ("create" in text or "make" in text) and ("folder" in text or "directory" in text):
            folder_match = re.search(r"(?:called|named)\s+([a-zA-Z0-9_\-]+)", goal, flags=re.IGNORECASE)
            folder_name = folder_match.group(1) if folder_match else "NewFolder"
            parent_dir = self._resolve_location(goal, "Downloads")

            tasks = [
                TaskModel(
                    id="task_1",
                    action="create_folder",
                    agent="FileAgent",
                    parameters={"parent": parent_dir, "name": folder_name},
                ),
                TaskModel(
                    id="task_2",
                    action="verify",
                    agent="FileAgent",
                    parameters={"path": str((__import__("pathlib").Path(parent_dir) / folder_name).resolve())},
                ),
            ]
            return GoalInterpretation(goal=f"Create folder '{folder_name}' in {__import__('pathlib').Path(parent_dir).name}", tasks=tasks)

        # Pattern 1.25: Create file
        if ("create" in text or "make" in text) and ("file" in text):
            file_match = re.search(r"(?:called|named)\s+([a-zA-Z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            file_name = file_match.group(1) if file_match else "newfile.txt"

            home = __import__("pathlib").Path.home()
            parent_dir = self._resolve_location(goal, "Downloads")

            # If the user says "inside AION_Project", resolve the project folder as the parent directory.
            inside_match = re.search(r"(?:inside|in)\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            if inside_match:
                candidate_name = inside_match.group(1)
                for base in ["Downloads", "Desktop", "Documents"]:
                    candidate = (home / base / candidate_name).resolve()
                    if candidate.exists() and candidate.is_dir():
                        parent_dir = str(candidate)
                        break

            tasks = [
                TaskModel(
                    id="task_1",
                    action="create_file",
                    agent="FileAgent",
                    parameters={"parent": parent_dir, "name": file_name},
                ),
                TaskModel(
                    id="task_2",
                    action="verify",
                    agent="FileAgent",
                    parameters={"path": str((__import__("pathlib").Path(parent_dir) / file_name).resolve())},
                ),
            ]
            return GoalInterpretation(goal=f"Create file '{file_name}' in {__import__('pathlib').Path(parent_dir).name}", tasks=tasks)

        # Pattern 1.3: Combine files into output PDF
        if ("combine" in text or "merge" in text) and ("file" in text or "pdf" in text):
            parts = re.findall(r"(?:[A-Za-z0-9_\-\.]+\.(?:pdf|txt|docx|csv))", goal, flags=re.IGNORECASE)
            files = []
            for name in parts:
                if name.lower().endswith(".pdf"):
                    files.append(str((__import__("pathlib").Path.home() / "Downloads" / name).resolve()))
            if not files:
                files = [
                    str((__import__("pathlib").Path.home() / "Downloads" / "A.pdf").resolve()),
                    str((__import__("pathlib").Path.home() / "Downloads" / "B.pdf").resolve()),
                ]

            output_name = "combined.pdf"
            m = re.search(r"into\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            if m:
                output_name = m.group(1)
            if not output_name.lower().endswith(".pdf"):
                output_name = f"{output_name}.pdf"

            return GoalInterpretation(
                goal=f"Combine files into {output_name}",
                tasks=[
                    TaskModel(
                        id="task_1",
                        action="find_files",
                        agent="FileAgent",
                        parameters={"directory": str((__import__("pathlib").Path.home() / "Downloads").resolve()), "pattern": "*.pdf"},
                    ),
                    TaskModel(
                        id="task_2",
                        action="combine_files",
                        agent="FileAgent",
                        parameters={
                            "files": files,
                            "destination_directory": str((__import__("pathlib").Path.home() / "Downloads").resolve()),
                            "output_name": output_name,
                        },
                    ),
                    TaskModel(
                        id="task_3",
                        action="verify",
                        agent="FileAgent",
                        parameters={"path": str((__import__("pathlib").Path.home() / "Downloads" / output_name).resolve())},
                    ),
                ],
            )

        # Pattern 1.4: Move file from one place to another
        if ("move" in text or "transfer" in text) and ("file" in text or "pdf" in text or ".pdf" in text):
            file_match = re.search(r"([A-Za-z0-9_\-]+\.(?:pdf|txt|docx|csv))", goal, flags=re.IGNORECASE)
            file_name = file_match.group(1) if file_match else "A.pdf"
            source_dir = "Downloads"
            if "downloads" in text:
                source_dir = "Downloads"
            elif "desktop" in text:
                source_dir = "Desktop"
            elif "documents" in text:
                source_dir = "Documents"

            destination_dir = "Desktop"
            if "desktop" in text:
                destination_dir = "Desktop"
            elif "downloads" in text:
                destination_dir = "Downloads"
            elif "documents" in text:
                destination_dir = "Documents"

            source_path = str((__import__("pathlib").Path.home() / source_dir / file_name).resolve())
            destination_path = str((__import__("pathlib").Path.home() / destination_dir).resolve())
            if destination_dir.lower() == source_dir.lower():
                destination_path = source_path

            tasks = [
                TaskModel(
                    id="task_1",
                    action="move_file",
                    agent="FileAgent",
                    parameters={"source": source_path, "destination": destination_path},
                ),
                TaskModel(
                    id="task_2",
                    action="verify",
                    agent="FileAgent",
                    parameters={"path": str((__import__("pathlib").Path.home() / destination_dir / file_name).resolve())},
                ),
            ]
            return GoalInterpretation(goal=f"Move {file_name} from {source_dir} to {destination_dir}", tasks=tasks)

        # Pattern 1.5: Delete folder or file
        if re.search(r"\b(delete|remove|rm)\b", text):  # whole words: "platform" is not "rm"
            from backend.services.llm.skills import absolute_paths

            # A full path is taken as written; the security gate decides whether it may be touched.
            full = absolute_paths(goal)
            if full:
                item_path = full[0][2]
                return GoalInterpretation(goal=f"Delete {item_path}", tasks=[
                    TaskModel(id="task_1", action="delete_item", agent="FileAgent", parameters={"path": item_path}),
                    TaskModel(id="task_2", action="verify", agent="FileAgent", parameters={"path": item_path}),
                ])
            item_name = None
            item_match = re.search(r"(?:delete|remove|rm)\s+(?:the\s+)?([a-zA-Z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            if item_match:
                item_name = item_match.group(1)

            if item_name:
                location = self._resolve_location(goal, "Downloads")

                # If a project folder is mentioned, prefer that folder for deletion.
                project_match = re.search(r"(?:in|inside|from)\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
                if project_match:
                    project_name = project_match.group(1)
                    base_home = __import__("pathlib").Path.home()
                    candidate = (base_home / "Downloads" / project_name).resolve()
                    if candidate.exists() and candidate.is_dir():
                        location = str(candidate)

                item_path = str((__import__("pathlib").Path(location) / item_name).resolve())

                tasks = [
                    TaskModel(
                        id="task_1",
                        action="delete_item",
                        agent="FileAgent",
                        parameters={"path": item_path},
                    ),
                    TaskModel(
                        id="task_2",
                        action="verify",
                        agent="FileAgent",
                        parameters={"path": item_path},
                    ),
                ]
                return GoalInterpretation(goal=f"Delete {item_name} from {__import__('pathlib').Path(location).name}", tasks=tasks)

        # Pattern 1.6: Rename file or folder
        if "rename" in text:
            rename_match = re.search(r"rename\s+([A-Za-z0-9_\-\.]+)\s+(?:to|as)\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            if rename_match:
                source_name, new_name = rename_match.groups()
                location = self._resolve_location(goal, "Downloads")
                source_path = str((__import__("pathlib").Path(location) / source_name).resolve())

                tasks = [
                    TaskModel(
                        id="task_1",
                        action="rename_item",
                        agent="FileAgent",
                        parameters={"source": source_path, "new_name": new_name},
                    ),
                    TaskModel(
                        id="task_2",
                        action="verify",
                        agent="FileAgent",
                        parameters={"path": str((__import__("pathlib").Path(location) / new_name).resolve())},
                    ),
                ]
                return GoalInterpretation(goal=f"Rename {source_name} to {new_name}", tasks=tasks)

        # Pattern 1.7: Open in File Explorer
        if ("open" in text or "show" in text) and ("explorer" in text or "file explorer" in text):
            target_match = re.search(r"(?:open|show)\s+([A-Za-z0-9_\-\.]+)", goal, flags=re.IGNORECASE)
            target_name = target_match.group(1) if target_match else "Downloads"
            location = self._resolve_location(goal, "Downloads")
            target_path = str((__import__("pathlib").Path(location) / target_name).resolve())

            tasks = [
                TaskModel(
                    id="task_1",
                    action="open_in_explorer",
                    agent="FileAgent",
                    parameters={"path": target_path},
                )
            ]
            return GoalInterpretation(goal=f"Open {target_name} in File Explorer", tasks=tasks)

        # Pattern 3: Chrome web search
        if "open" in text and "chrome" in text and "search" in text:
            query = goal.split("search for")[-1].strip(" .") if "search for" in text else goal
            tasks = [
                TaskModel(
                    id="task_1",
                    action="search_web",
                    agent="BrowserAgent",
                    parameters={"query": query},
                )
            ]
            return GoalInterpretation(goal="Search web in Chrome", tasks=tasks)

        # Pattern 4: Open VS Code
        if "open" in text and "vs code" in text:
            tasks = [
                TaskModel(
                    id="task_1",
                    action="open_application",
                    agent="ApplicationAgent",
                    parameters={"name": "vs code"},
                )
            ]
            return GoalInterpretation(goal="Open VS Code", tasks=tasks)

        # Not understood by the rules: a local AI model (if the user turned it on) may
        # rephrase it as one known command, which the rules then interpret as usual.
        if self.use_local_ai and not getattr(self, "_in_local_ai", False):
            from backend.services.llm import local_ai

            if local_ai.enabled():
                command = local_ai.rewrite(goal)
                if command and command.lower() != goal.strip().lower():
                    self._in_local_ai = True
                    try:
                        again = self._heuristic_interpret(command)
                    finally:
                        self._in_local_ai = False
                    if not (len(again.tasks) == 1 and again.tasks[0].action == "list_directory"):
                        again.goal = f"{again.goal} (understood by local AI as \"{command}\")"
                        return again

        # Default: list home directory
        return GoalInterpretation(
            goal=goal,
            tasks=[
                TaskModel(
                    id=f"task_{uuid4().hex[:8]}",
                    action="list_directory",
                    agent="FileAgent",
                    parameters={"directory": str((__import__("pathlib").Path.home()).resolve())},
                )
            ],
        )

    def interpret(self, goal: str) -> GoalInterpretation:
        if not self.provider:
            return self._heuristic_interpret(goal)

        # Requests for the newer agents are understood deterministically first.
        from backend.services.llm.skills import interpret_skill

        skill = interpret_skill(goal)
        if skill is not None:
            return skill

        system_prompt = (
            "Convert user goal to strict JSON with keys goal and tasks. "
            "Each task requires id, action, agent, parameters. "
            "Use only allowlisted actions. Do not use research_web, generate_research_pdf, "
            "save_pdf, or verify_research_pdf; those are reserved for the dedicated "
            "Autonomous Research workflow."
        )

        try:
            data = self.provider.complete_json(system_prompt=system_prompt, user_prompt=goal)
            return GoalInterpretation.model_validate(data)
        except (ValidationError, Exception):
            return self._heuristic_interpret(goal)
