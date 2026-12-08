"""Comparison papers and the literature review matrix (offline, fixed sources)."""

from backend.agents.research_report_agent import ResearchReportAgent
from backend.services.llm.interpreter import GoalInterpreter

CATS = ("Cats are small carnivorous mammals that have lived alongside humans for thousands of years. "
        "Domestic cats are valued by people for companionship and their ability to hunt rodents. "
        "Cats sleep for twelve to sixteen hours a day and are most active at dawn and dusk.")
DOGS = ("Dogs are domesticated descendants of wolves and were the first species domesticated by humans. "
        "Dogs have been bred for herding, hunting, guarding and companionship over many centuries. "
        "Most dogs need daily exercise and regular training to remain healthy and well behaved.")
BOTH = ("Studies comparing cats and dogs show that dogs respond more strongly to their owners' voices. "
        "Owners of cats and dogs reported similar levels of attachment to their pets in a large survey. "
        "Cats and dogs differ in how much social contact they seek from the people they live with.")


def _sources():
    return [
        {"kind": "encyclopedia", "title": "Cat", "url": "https://en.wikipedia.org/wiki/Cat", "text": CATS},
        {"kind": "encyclopedia", "title": "Dog", "url": "https://en.wikipedia.org/wiki/Dog", "text": DOGS},
        {"kind": "scholarly", "title": "Cats and dogs as companions", "url": "https://doi.org/10.1/x",
         "authors": ["Jane Smith", "Raj Kumar"], "year": 2021, "venue": "Animals", "text": BOTH},
    ]


def test_comparison_goal_parsing():
    gi = GoalInterpreter()
    gi.provider = None
    intent = gi.interpret_research_goal("Compare cats and dogs and save it as a pdf on desktop")
    assert intent["comparison"] == ["cats", "dogs"]
    assert intent["topic"] == "cats vs dogs" and intent["location"] == "desktop"
    assert "Comparative" in intent["title"]
    assert GoalInterpreter.is_research_goal("compare cats and dogs")
    assert not GoalInterpreter.is_research_goal("compare a.pdf and b.pdf")
    assert GoalInterpreter.parse_comparison("the history of rock and roll") is None


def test_comparison_paper_has_comparative_section_and_matrix():
    paper = ResearchReportAgent.build_paper("cats vs dogs", _sources(), None, None, ["cats", "dogs"])
    sections = {s["heading"]: s for s in paper["sections"]}
    assert "Comparative Analysis" in sections
    subs = [s["heading"] for s in sections["Comparative Analysis"]["subsections"]]
    assert "Cats" in subs and "Dogs" in subs
    corpus = CATS + DOGS + BOTH
    assert len(paper["literature_matrix"]) == len(paper["references"])
    for row in paper["literature_matrix"]:
        assert row["statement"].rstrip(".") in corpus  # verbatim quotes only
    assert ResearchReportAgent().generate_research_pdf("cats vs dogs", _sources(), None, None,
                                                       ["cats", "dogs"]).startswith(b"%PDF-")
    assert ResearchReportAgent().generate_research_docx("cats vs dogs", _sources(), None, None,
                                                        ["cats", "dogs"]).startswith(b"PK")
