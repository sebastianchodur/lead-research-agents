"""Who works after whom in the graph, with scripted agents instead of Claude."""

import pytest

import agents
from test_rules import facts, ratings


@pytest.fixture
def play(monkeypatch):
    """play(decisions) runs the graph; the Reviewer returns the decisions one after another."""
    def run(*decisions):
        left, prompts = list(decisions), []

        def ask(system, user, schema):
            prompts.append((schema.__name__, user))
            answer = {"Facts": facts, "Ratings": ratings}.get(schema.__name__)
            return (answer() if answer else agents.Review(note="oprav sídlo", decision=left.pop(0))), 10, 1

        monkeypatch.setattr(agents, "ask", ask)
        result = agents.app.invoke(agents.initial_state("X", "profil"))
        return result, [name for name, _ in prompts], prompts
    return run


def test_approved_at_once(play):
    result, order, _ = play("approve")
    assert order == ["Facts", "Ratings", "Review"]
    assert result["rounds"] == 1 and result["tokens_in"] == 30 and len(result["log"]) == 3


def test_wrong_facts_go_back_to_the_researcher_with_the_note(play):
    _, order, prompts = play("redo_research", "approve")
    assert order == ["Facts", "Ratings", "Review"] * 2
    assert "oprav sídlo" not in prompts[0][1] and "oprav sídlo" in prompts[3][1]


def test_wrong_rating_goes_back_to_the_analyst_only(play):
    _, order, _ = play("redo_analysis", "approve")
    assert order == ["Facts", "Ratings", "Review", "Ratings", "Review"]


def test_review_stops_after_the_limit(play):
    result, order, _ = play("redo_analysis", "redo_analysis", "approve")
    assert result["rounds"] == agents.MAX_ROUNDS == order.count("Review")
    assert result["review"].decision == "redo_analysis"          # the app shows this as not approved
