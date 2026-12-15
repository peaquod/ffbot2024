from types import SimpleNamespace as NS

import gamedaybot.espn.playoffs as playoffs
from gamedaybot.utils import util


class Team(NS):
    __hash__ = object.__hash__
    __eq__ = object.__eq__


def make_league(current_week, playoff_scores=None):
    # 8 teams; seed k averages 140 - 5k, so seed 1 is the strongest.
    teams = []
    for seed in range(1, 9):
        scores = [140 - 5 * seed + (w % 3) for w in range(14)] + [0, 0, 0]
        teams.append(Team(team_abbrev=f'S{seed}', owners=[{'firstName': f'Seed{seed}'}], standing=seed, scores=scores))
    for seed, week, pts in (playoff_scores or []):
        teams[seed - 1].scores[week - 1] = pts
    league = NS(teams=teams, year=2026, current_week=current_week,
                settings=NS(reg_season_count=14, playoff_team_count=6, playoff_matchup_period_length=1))
    util.set_owner_names(league)
    return league


def test_quarterfinals_layout_and_odds():
    text = playoffs.get_playoff_schedule(make_league(15))
    lines = text.splitlines()
    assert lines[:2] == ['🏆 Strength of Playoff Schedule', 'Quarterfinals this week']
    assert 'Seed1 (1): BYE 😴' in lines and 'Seed2 (2): BYE 😴' in lines
    assert any(l.startswith('Seed3 (3) vs Seed6 (6): ') for l in lines)
    assert any(l.startswith('Seed4 (4) vs Seed5 (5): ') for l in lines)
    assert '   Title odds' in text and 'Next: Seed4 or Seed5' in text      # seed 1 meets the 4/5 winner
    assert lines[3].startswith('Seed1 (1)')                                # strongest team has best odds
    assert len(text) < 1000


def test_semifinals_use_real_results():
    # Week 15: the 6 seed upsets the 3 seed; 4 beats 5.
    league = make_league(16, [(3, 15, 80), (6, 15, 150), (4, 15, 130), (5, 15, 90)])
    text = playoffs.get_playoff_schedule(league)
    assert 'Semifinals this week' in text
    assert any(l.startswith('Seed2 (2) vs Seed6 (6)') for l in text.splitlines())
    assert any(l.startswith('Seed1 (1) vs Seed4 (4)') for l in text.splitlines())
    assert 'Seed3' not in text and 'Seed5' not in text


def test_not_during_regular_season_or_after_final():
    assert playoffs.get_playoff_schedule(make_league(10)) == ''
    assert playoffs.get_playoff_schedule(make_league(18)) == ''
