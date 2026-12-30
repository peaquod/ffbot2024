from types import SimpleNamespace as NS

import gamedaybot.espn.functionality as espn
from gamedaybot.utils import util
from test_lowlights import Team, ELIG
import gamedaybot.espn.awards as awards
import pytest


@pytest.fixture(autouse=True)
def empty_award_records(tmp_path, monkeypatch):
    monkeypatch.setattr(awards, 'AWARDS_FILE', str(tmp_path / 'awards.json'))


def p(name, pos, slot, pts, proj=10, played=100, status='ACTIVE'):
    return NS(name=name, position=pos, slot_position=slot, points=pts, projected_points=proj,
              eligibleSlots=ELIG[pos], game_played=played, injuryStatus=status)


def score(lu):
    return round(sum(x.points for x in lu if x.slot_position not in ('BE', 'IR')), 2)


def league_with(home_lineup, away_lineup):
    a, b = (Team(team_id=i, team_abbrev=f'T{i}', owners=[{'firstName': n, 'id': f'{{ID-{n}}}'}])
            for i, n in ((1, 'Ann'), (2, 'Bob')))
    m = NS(home_team=a, away_team=b, home_lineup=home_lineup, away_lineup=away_lineup,
           home_score=score(home_lineup), away_score=score(away_lineup), is_playoff=False, matchup_type='NONE')
    lg = NS(teams=[a, b], year=2026, box_scores=lambda week=None: [m])
    util.set_owner_names(lg)
    return lg


FULL_BOB = [p('Q2', 'QB', 'QB', 20), p('R2', 'RB', 'RB', 20), p('W2', 'WR', 'WR', 20), p('F2', 'RB', 'RB/WR/TE', 20)]


def test_bye_week_starter_cost_the_game():
    ann = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('Ja Bye', 'WR', 'WR', 0, proj=0, played=0),
           p('F1', 'RB', 'RB/WR/TE', 25), p('Bench WR', 'WR', 'BE', 12.3)]
    assert espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1) == ['🤡 The John Wayne Gacy Medal 🤡', [
        'An honorary Clownie medal, earned with a missing person in the starting lineup that cost the game',
        'Ann lost to Bob by 5.00',
        "Started Ja Bye (WR), who didn't play",
        'Bench WR (12.30) sat on the bench. That was the game',
        '🎉 Ann earned the inaugural Gacy medal! Congratulations on being the first']]


def test_empty_slot_cost_the_game():
    ann = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('W1', 'WR', 'WR', 25),     # nobody at FLEX
           p('Bench RB', 'RB', 'BE', 9)]
    award = espn.get_missing_person_trophy(league_with(ann, FULL_BOB), 1)
    assert award[1][1:4] == ['Ann lost to Bob by 5.00', 'Left the FLEX spot empty',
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
    text = espn.format_trophies(['🏆 TROPHIES OF THE WEEK', '🤡 The John Wayne Gacy Medal 🤡',
                                 ['Ann lost to Bob by 5.00', "Started A.J. Bye (WR), who didn't play",
                                  'Bench WR (12.30) sat on the bench. That was the game']])
    assert text == ("🏆 TROPHIES OF THE WEEK\n\n🤡 THE JOHN WAYNE GACY MEDAL\n  • Ann lost to Bob by 5.00\n"
                    "  • Started A.J. Bye (WR), who didn't play\n  • Bench WR (12.30) sat on the bench. That was the game")


GACY_ANN = [p('Q1', 'QB', 'QB', 25), p('R1', 'RB', 'RB', 25), p('Ja Bye', 'WR', 'WR', 0, proj=0, played=0),
            p('F1', 'RB', 'RB/WR/TE', 25), p('Bench WR', 'WR', 'BE', 12.3)]


def test_records_and_career_counts():
    lg = league_with(GACY_ANN, FULL_BOB)
    assert espn.record_gacy(lg, 3) is True
    assert espn.record_gacy(lg, 3) is False                     # same week isn't saved twice
    saved = awards.load()['gacy']
    assert saved == [{'year': 2026, 'week': 3, 'name': 'Ann', 'owner_ids': ['{ID-Ann}'], 'opponent': 'Bob',
                      'margin': 5.0, 'missing': [{'slot': 'WR', 'player': 'Ja Bye', 'bench': 'Bench WR',
                                                  'bench_points': 12.3}]}]
    # Week 3's own post still calls it the inaugural one...
    assert espn.get_missing_person_trophy(lg, 3)[1][-1].startswith('🎉 Ann earned the inaugural Gacy medal')
    # ...and a later win counts the career total.
    assert espn.get_missing_person_trophy(lg, 9)[1][-1] == '🔁 Gacys earned by Ann: 2 (also 2026 Wk 3)'


def test_first_career_gacy_after_someone_else_won_one():
    awards.record('gacy', [{'year': 2026, 'week': 2, 'name': 'Zed', 'owner_ids': ['{ID-Zed}']}])
    assert espn.get_missing_person_trophy(league_with(GACY_ANN, FULL_BOB), 5)[1][-1] == '🥇 First Gacy earned by Ann'


def test_bot_saves_the_award_after_posting(monkeypatch):
    import gamedaybot.espn.espn_bot as bot
    import gamedaybot.espn.history as history
    lg = league_with(GACY_ANN, FULL_BOB)
    lg.current_week, lg.scoringPeriodId = 4, 4
    lg.settings = NS(reg_season_count=14, matchup_periods={str(i): [i] for i in range(1, 18)})
    sent = []
    monkeypatch.setattr(bot, 'League', lambda **k: lg)
    monkeypatch.setattr(bot.GroupMe, 'send_message', lambda self, t: sent.append(t))
    monkeypatch.setattr(espn, 'get_scoreboard_short', lambda *a, **k: 'SCORES')
    monkeypatch.setattr(espn, 'get_trophies', lambda league, week=None: espn.format_trophies(
        ['🏆 TROPHIES OF THE WEEK'] + espn.get_missing_person_trophy(league, week)))
    monkeypatch.setattr(history, 'get_record_alerts', lambda *a, **k: '')
    monkeypatch.setattr(espn, 'get_champion', lambda *a, **k: None)
    monkeypatch.setenv('BOT_ID', 'abc123')
    monkeypatch.setenv('LEAGUE_ID', '1')
    bot.espn_bot('get_final')
    assert 'THE JOHN WAYNE GACY MEDAL' in sent[0] and 'inaugural' in sent[0]
    assert [e['week'] for e in awards.load()['gacy']] == [3]


def dst(name, pts, slot='FA', bye=False):
    return NS(name=name, position='D/ST', slot_position=slot, points=pts, projected_points=0 if bye else 6,
              eligibleSlots=['D/ST'], game_played=0 if bye else 100, injuryStatus='ACTIVE', on_bye_week=bye)


BOB_DST = FULL_BOB + [dst('Bills D/ST', 8, slot='D/ST')]


def defense_league(ann, free_agents):
    lg = league_with(ann, BOB_DST)
    lg.free_agents = lambda week=None, size=50, position=None: free_agents
    return lg


ANN_NO_DST = [p('Q1', 'QB', 'QB', 22), p('R1', 'RB', 'RB', 22), p('W1', 'WR', 'WR', 22), p('F1', 'RB', 'RB/WR/TE', 20)]
# Ann 86 vs Bob 88: any defense scoring more than 2 wins it.


def test_empty_defense_any_other_defense_would_have_won():
    lg = defense_league(ANN_NO_DST, [dst('Jets D/ST', 4), dst('Rams D/ST', 11), dst('Bears D/ST', 0, bye=True)])
    lines = espn.get_missing_person_trophy(lg, 1)[1]
    assert lines[1:5] == ['Ann lost to Bob by 2.00', 'Left the D/ST spot empty',
                          'Ann could have started literally any other defense in the NFL and won',
                          '3 of 3 defenses that played would have won it (100%)']


def test_empty_defense_except_the_ones_that_went_negative():
    lg = defense_league(ANN_NO_DST, [dst('Jets D/ST', -3), dst('Rams D/ST', 11), dst('Giants D/ST', -1),
                                     dst('Bears D/ST', 0, bye=True)])
    lines = espn.get_missing_person_trophy(lg, 1)[1]
    assert lines[2:5] == ['Left the D/ST spot empty',
                          'Ann could have started literally any other defense in the NFL and won, '
                          'except Jets D/ST (-3.00) and Giants D/ST (-1.00)',
                          '2 of 4 defenses that played would have won it (50%)']


def test_defense_on_bye_with_another_missing_player():
    ann = [p('Q1', 'QB', 'QB', 22), p('R1', 'RB', 'RB', 22), p('Ja Bye', 'WR', 'WR', 0, proj=0, played=0),
           p('F1', 'RB', 'RB/WR/TE', 22), dst('Bears D/ST', 0, slot='D/ST', bye=True), p('Bench WR', 'WR', 'BE', 18)]
    lg = defense_league(ann, [dst('Jets D/ST', 2), dst('Rams D/ST', 11)])      # needs more than 4
    lines = espn.get_missing_person_trophy(lg, 1)[1]
    assert "Started Bears D/ST (D/ST), who didn't play" in lines
    assert 'Bench WR (18.00) sat on the bench' in lines
    assert ('Ann could have started literally any other defense in the NFL and won, except Jets D/ST (2.00)'
            in lines)


def test_no_gacy_when_no_available_defense_was_enough():
    lg = defense_league(ANN_NO_DST, [dst('Jets D/ST', -3)])               # Bills (8) was rostered by Bob
    assert espn.get_missing_person_trophy(lg, 1) == []


def test_regular_season_counts_every_game_but_playoffs_only_the_bracket():
    lg = league_with(GACY_ANN, FULL_BOB)
    assert [w['team'].team_id for w in espn.gacy_winners(lg, 3)] == [1]       # regular season
    for m in lg.box_scores(week=3):
        m.is_playoff, m.matchup_type = True, 'LOSERS_CONSOLATION_LADDER'
    assert espn.gacy_winners(lg, 3) == []                                       # out of the playoffs
    for m in lg.box_scores(week=3):
        m.matchup_type = 'WINNERS_BRACKET'
    assert [w['team'].team_id for w in espn.gacy_winners(lg, 3)] == [1]       # in the playoffs
