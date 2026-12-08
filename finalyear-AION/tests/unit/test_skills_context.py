"""Natural-language rules for the new agents and context (reference) resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.context.conversation import ClarificationNeeded, ConversationMemory, ReferenceResolver
from backend.evaluation.benchmark import INTERPRETATION_CASES
from backend.services.llm.interpreter import GoalInterpreter
from backend.services.llm.skills import parse_search_filters


@pytest.mark.parametrize("goal,expected", INTERPRETATION_CASES)
def test_interpretation_suite(goal, expected, fake_home):
    interpreter = GoalInterpreter()
    interpreter.provider = None
    assert [t.action for t in interpreter.interpret(goal).tasks] == expected


def test_search_filters(fake_home):
    f = parse_search_filters("find pdfs in documents from the last 3 days bigger than 2.5 mb")
    assert f["extensions"] == [".pdf"]  # "documents" here is a place, not a file type
    assert f["modified_within_days"] == 3 and f["min_size_mb"] == 2.5
    g = parse_search_filters("show videos smaller than 1 gb older than 2 months")
    assert g["max_size_mb"] == 1024 and g["older_than_days"] == 60


def test_smart_search_chain_uses_correct_source_and_destination(fake_home):
    interpreter = GoalInterpreter()
    interpreter.provider = None
    plan = interpreter.interpret("find images on desktop from this month and move them to documents")
    assert plan.tasks[0].parameters["directory"] == str(fake_home / "Desktop")
    assert plan.tasks[1].parameters["destination_directory"] == str(fake_home / "Documents")
    assert plan.tasks[1].parameters["files"] == "__from_task_1__"


def _memory_with(tmp: Path) -> ConversationMemory:
    memory = ConversationMemory()
    memory.clear()
    return memory


def test_references_resolve_to_previous_results(fake_home):
    downloads = fake_home / "Downloads"
    a = downloads / "a.pdf"
    b = downloads / "b.pdf"
    a.write_text("x")
    b.write_text("y")
    memory = _memory_with(fake_home)
    memory.record("find pdfs in downloads", "wf-1", "found 2", [str(a), str(b)], [str(downloads)])
    resolver = ReferenceResolver(memory)

    moved = resolver.resolve("move them to desktop")
    assert moved.tasks[0].action == "move_files"
    assert moved.tasks[0].parameters["files"] == [str(a), str(b)]
    assert moved.tasks[0].parameters["destination_directory"] == str(fake_home / "Desktop")

    into_new = resolver.resolve("move those files into a new folder called Papers on the desktop")
    assert [t.action for t in into_new.tasks] == ["create_folder", "move_files", "verify"]
    assert into_new.tasks[0].parameters == {"parent": str(fake_home / "Desktop"), "name": "Papers"}

    assert [t.action for t in resolver.resolve("delete them").tasks] == ["delete_item", "delete_item"]
    assert resolver.resolve("open that folder").tasks[0].parameters["path"] == str(downloads)
    assert resolver.resolve("summarize it").tasks[0].action == "summarize_document"
    assert resolver.resolve("organize that folder").tasks[1].action == "organize_directory"


def test_reference_without_history_asks_instead_of_guessing(fake_home):
    memory = _memory_with(fake_home)
    with pytest.raises(ClarificationNeeded):
        ReferenceResolver(memory).resolve("move them to desktop")


def test_goals_that_name_their_own_items_are_not_references(fake_home):
    memory = _memory_with(fake_home)
    resolver = ReferenceResolver(memory)
    assert resolver.resolve("find pdfs in downloads and move them to desktop") is None
    assert resolver.resolve("delete the file old.txt") is None
    assert resolver.resolve("create a folder called it") is None


def test_rename_it_keeps_extension(fake_home):
    f = fake_home / "Desktop" / "draft.docx"
    f.write_text("x")
    memory = _memory_with(fake_home)
    memory.record("create draft", "wf-2", "", [str(f)], [str(f.parent)])
    plan = ReferenceResolver(memory).resolve("rename it to final")
    assert plan.tasks[0].parameters == {"source": str(f), "new_name": "final.docx"}


def test_full_paths_and_named_folders_are_used_not_downloads(fake_home):
    from backend.services.llm.skills import interpret_skill

    demo = fake_home / "AION Demo"  # a space in the name, like many real folders
    demo.mkdir()
    (demo / "Budget Report Q3.pdf").write_bytes(b"%PDF-1.4")

    organize = interpret_skill(f"Organize {demo}")
    assert organize.tasks[0].parameters["directory"] == str(demo)

    dupes = interpret_skill(f"Find duplicate files in {demo} and remove them")
    assert dupes.tasks[0].parameters["directory"] == str(demo)

    quoted = interpret_skill(f'What is taking space in "{demo}"?')
    assert quoted.tasks[0].parameters["directory"] == str(demo)

    summary = interpret_skill(f"Summarize {demo / 'Budget Report Q3.pdf'}")
    assert summary.tasks[0].parameters["path"] == str(demo / "Budget Report Q3.pdf")

    search = interpret_skill(f"Find pdf files in {demo} bigger than 1 MB")
    assert search.tasks[0].parameters["directory"] == str(demo)
    assert search.tasks[0].parameters["extensions"] == [".pdf"]
    assert search.tasks[0].parameters["min_size_mb"] == 1

    named = interpret_skill("Organize the AION Demo folder by date")
    assert named.tasks[0].parameters["directory"] == str(demo)
    assert named.tasks[0].parameters["mode"] == "date"

    # Known places still work, and "the downloads folder" is not a custom folder.
    assert interpret_skill("Organize the downloads folder").tasks[0].parameters["directory"] == str(fake_home / "Downloads")


def test_document_names_with_spaces_drop_request_words(fake_home):
    from backend.services.llm.skills import interpret_skill

    demo = fake_home / "AION-Demo"
    demo.mkdir()
    (demo / "Budget Report Q3.pdf").write_bytes(b"%PDF-1.4")
    plan = interpret_skill("Summarize Budget Report Q3.pdf in the AION-Demo folder")
    assert plan.tasks[0].parameters["path"] == str(demo / "Budget Report Q3.pdf")
    # A file that does not exist anywhere keeps its own name, without the request words.
    missing = interpret_skill("Summarize notes.pdf")
    assert missing.tasks[0].parameters["path"].endswith("notes.pdf")
    assert "Summarize" not in missing.tasks[0].parameters["path"]


def test_delete_with_full_path_targets_that_path(fake_home):
    plan = GoalInterpreter()._heuristic_interpret(r"Delete C:\Windows\System32")
    assert plan.tasks[0].action == "delete_item"
    assert plan.tasks[0].parameters["path"] == r"C:\Windows\System32"
