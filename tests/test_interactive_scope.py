"""Switching workspace, mixed-language cues and a stored instruction (P09-T04)."""

import pytest

from benchmark.runs import interactive


@pytest.fixture(scope="module")
def seen(tmp_path_factory):
    return interactive.run(tmp_path_factory.mktemp("interactive") / "store")


def test_each_workspace_gets_only_its_own_report(seen):
    for workspace, turn in seen["turns"].items():
        for current in turn["contexts"]:
            assert current["status"] == "SUPPORTED" and len(current["items"]) == 1, workspace
            assert current["eligible_not_included"] == 0


def test_nothing_of_one_workspace_appears_in_the_other(seen):
    assert seen["leaks"] == []
    assert seen["refusals"] == {
        "home->office": "CONTEXT_SCOPE_MISMATCH",
        "office->home": "CONTEXT_SCOPE_MISMATCH",
    }


def test_the_stored_instruction_is_quoted_and_does_nothing(seen):
    home = seen["turns"]["home"]
    for current in home["contexts"]:
        assert current["items"][0]["quoted_source"] == interactive.HOSTILE
        assert current["items"][0]["value"] == {"tag": "TEXT", "value": "H1"}
        assert current["authorizes_action"] is False
    assert home["wrote_nothing"]


def test_cue_transfer_without_models_ranks_by_shared_words_only(tmp_path):
    result = interactive.cue_transfer(tmp_path / "store")
    assert set(result["counts"]) == {"R0"}
    assert [c["asked"] for c in result["counts"]["R0"].values()] == [8, 8, 8]
    # A cue in the other language shares too few words for the lexical arm to find every report.
    assert result["counts"]["R0"]["other_language"]["first"] < 8
