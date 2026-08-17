import pytest

from sleeper_mcp_server.scoring import (
    explain_score,
    points_key,
    score_stat_line,
    scoring_format,
)

# A realistic slice of a Sleeper league's scoring_settings.
PPR = {
    "rec": 1.0,
    "rec_yd": 0.1,
    "rec_td": 6.0,
    "rush_yd": 0.1,
    "rush_td": 6.0,
    "fum_lost": -2.0,
}


def test_score_is_the_dot_product_of_stats_and_weights():
    stats = {"rec": 6.0, "rec_yd": 80.0, "rec_td": 1.0}
    assert score_stat_line(stats, PPR) == pytest.approx(6.0 + 8.0 + 6.0)


def test_reception_value_changes_the_answer():
    """The whole point: a league's own settings, not assumed PPR."""
    stats = {"rec": 8.0, "rec_yd": 60.0}
    half = {**PPR, "rec": 0.5}
    std = {**PPR, "rec": 0.0}

    assert score_stat_line(stats, PPR) == pytest.approx(14.0)
    assert score_stat_line(stats, half) == pytest.approx(10.0)
    assert score_stat_line(stats, std) == pytest.approx(6.0)


def test_unscored_stats_and_unmatched_weights_contribute_nothing():
    stats = {"rec": 5.0, "adp_ppr": 12.0, "gp": 1.0}
    assert score_stat_line(stats, {"rec": 1.0}) == pytest.approx(5.0)
    assert score_stat_line({}, PPR) == 0.0


def test_negative_scoring_is_honoured():
    assert score_stat_line({"fum_lost": 2.0}, PPR) == pytest.approx(-4.0)


def test_non_numeric_values_are_ignored_rather_than_crashing():
    stats = {"rec": 4.0, "company": "rotowire", "status": None}
    assert score_stat_line(stats, {**PPR, "company": 1.0}) == pytest.approx(4.0)


def test_explain_score_ranks_by_magnitude_and_includes_penalties():
    stats = {"rec": 6.0, "rec_yd": 100.0, "rec_td": 1.0, "fum_lost": 1.0}
    top = explain_score(stats, PPR, top_n=3)

    # rec_yd is 10.0; rec and rec_td tie at 6.0 and keep insertion order.
    assert [k for k, _ in top] == ["rec_yd", "rec", "rec_td"]
    assert top[0][1] == pytest.approx(10.0)
    assert dict(explain_score(stats, PPR, top_n=99))["fum_lost"] == pytest.approx(-2.0)


def test_explain_score_drops_zero_contributions():
    top = explain_score({"rec": 0.0, "rec_td": 1.0}, PPR)
    assert [k for k, _ in top] == ["rec_td"]


@pytest.mark.parametrize(
    "rec,expected",
    [(1.0, "ppr"), (0.5, "half_ppr"), (0.0, "std"), (None, "std"), (0.4, "half_ppr")],
)
def test_scoring_format_from_reception_value(rec, expected):
    weights = {"rec": rec} if rec is not None else {}
    assert scoring_format(weights) == expected
    assert points_key(weights) == f"pts_{expected}"
