import json
from dataclasses import replace

import pytest

from binding_constraint.cli import main
from binding_constraint.io import DEFAULT_PLAN, DEFAULT_WEIGHTS, load_json
from binding_constraint.model import FACTOR_IDS, Plan, load_factor_scores
from binding_constraint.render import describe_sensitivity
from binding_constraint.scoring import _rank_scores, rank_sensitivity


def scores_with(weights):
    plan = Plan.from_dict(load_json(DEFAULT_PLAN), "plan")
    scores = load_factor_scores(load_json(DEFAULT_WEIGHTS), plan=plan, context="weights")
    return [replace(score, raw_weight=weights.get(score.factor_id, 0)) for score in scores]


def test_fixture_cli_boundary_reproduces_the_actual_change(capsys):
    assert main(["sensitivity", "--json"]) == 0
    entry, = json.loads(capsys.readouterr().out)
    assert (entry["leader"], entry["rival"]) == ("skilled-trades-labor", "water-rights")
    assert entry["leader_reduction_to_tie_fraction"] == pytest.approx(0.09 / 0.33)
    assert main(["sensitivity"]) == 0
    assert "27.27%" in capsys.readouterr().out
    weights = {entry["rival"]: 0.24, entry["leader"]: 0.24}
    assert _rank_scores(scores_with(weights))[0][0].factor_id == entry["tie_winner"] == entry["rival"]


def test_raw_weight_sensitivity_keeps_ties_and_rounded_near_ties_distinct():
    first, second = FACTOR_IDS[:2]
    near = rank_sensitivity(scores_with({first: 0.5, second: 0.49999999}))
    assert near["tie_winner"] == first
    assert "less than 0.01%" in describe_sensitivity(near)
    tie = rank_sensitivity(scores_with({first: 0.5, second: 0.5}))
    assert tie["leader_reduction_to_tie_fraction"] == 0
    assert "Any decrease" in describe_sensitivity(tie)


def test_single_positive_weight_requires_raising_a_competitor():
    first, second = FACTOR_IDS[:2]
    for leader, rival, boundary in ((first, second, "above"), (second, first, "to")):
        result = rank_sensitivity(scores_with({leader: 0.5}))
        assert result["rival"] == rival and result["leader_reduction_to_tie_fraction"] is None
        assert f"from zero {boundary} 0.5" in describe_sensitivity(result)
