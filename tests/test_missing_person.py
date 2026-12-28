from types import SimpleNamespace as NS

import gamedaybot.espn.functionality as espn
from gamedaybot.utils import util
from test_lowlights import Team, ELIG


def p(name, pos, slot, pts, proj=10, played=100, status='ACTIVE'):
    return NS(name=name, position=pos, slot_position=slot, points=pts, projected_points=proj,
              eligibleSlots=ELIG[pos], game_played=played, injuryStatus=status)


def score(lu):
    return round(sum(x.points for x in lu if x.slot_position not in ('BE', 'IR')), 2)


def league_with(home_lineup, away_lineup):
    a, b = (Team(team_id=i, team_abbrev=f'T{i}', owners=[{'firstName': n}]) for i, n in ((1, 'Ann'), (2, 'Bob')))
    m = NS(home_team=a, away_team=b, home_lineup=home_lineup, away_lineup=away_lineup,
           home_score=score(home_lineup), away_score=score(away_lineup), is_playoff=False, matchup_type='NONE')
    lg = NS(teams=[a, b], box_scores=lambda week=None: [m])
    util.set_owner_names(lg)
    return lg


FULL_BOB = [p('Q2', 'QB', 'QB', 20), p('R2', 'RB', 'RB', 20), p('W2', 'WR', 'WR', 20), p('F2', 'RB', 'RB/WR/TE', 20)]


def test_bye_week_starter_cost_the_game():
    ann = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('Ja Bye', 'WR', 'WR', 0, proj=0, played=0),
           p('F1', 'RB', 'RB/WR/TE', 25), p('Bench WR', 'WR', 'BE', 12.3)]
    assert espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1) == ['🤡 The John Wayne Gacy Award 🤡', [
        'An honorary Clownie for a missing person in the starting lineup that cost the game',
        'Ann lost to Bob by 5.00',
        "Started Ja Bye (WR), who didn't play",
        'Bench WR (12.30) sat on the bench. That was the game']]


def test_empty_slot_cost_the_game():
    ann = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('W1', 'WR', 'WR', 25),     # nobody at FLEX
           p('Bench RB', 'RB', 'BE', 9)]
    award = espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1)
    assert award[1][1:] == ['Ann lost to Bob by 5.00', 'Left the FLEX spot empty',
                        'Bench RB (9.00) sat on the bench. That was the game']


def test_no_award_when_the_bench_could_not_have_won_it():
    ann = [p('Q1', 'QB', 'QB', 20), p('R1', 'RB', 'RB', 20), p('Out WR', 'WR', 'WR', 0, status='OUT'),
           p('F1', 'RB', 'RB/WR/TE', 20), p('Bench WR', 'WR', 'BE', 15)]        # 60 + 15 = 75 < 80
    assert espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1) == []


def test_no_award_for_a_winner_or_a_real_zero():
    ann = [p('Q1', 'QB', 'QB', 30), p('R1', 'RB', 'RB', 30), p('Bye WR', 'WR', 'WR', 0, proj=0, played=0),
           p('F1', 'RB', 'RB/WR/TE', 30), p('Bench WR', 'WR', 'BE', 12)]       # 90 beats 80
    assert espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1) == []
    ann = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('Dud WR', 'WR', 'WR', 0, proj=11),   # played, scored 0
           p('F1', 'RB', 'RB/WR/TE', 25), p('Bench WR', 'WR', 'BE', 12)]
    assert espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1) == []


def test_trophy_post_layout():
    text = espn.format_trophies(['🏆 TROPHIES OF THE WEEK', '🤡 The John Wayne Gacy Award 🤡',
                                 ['Ann lost to Bob by 5.00', "Started A.J. Bye (WR), who didn't play",
                                  'Bench WR (12.30) sat on the bench. That was the game']])
    assert text == ("🏆 TROPHIES OF THE WEEK\n\n🤡 THE JOHN WAYNE GACY AWARD\n  • Ann lost to Bob by 5.00\n"
                    "  • Started A.J. Bye (WR), who didn't play\n  • Bench WR (12.30) sat on the bench. That was the game")
