from types import SimpleNamespace as NS

import gamedaybot.espn.functionality as espn
from gamedaybot.utils import util
from test_lowlights import Team, lineup, score


def make_league(week=15, scoring_period=15):
    names = ['Ann', 'Bob', 'Cal', 'Dee', 'Eve', 'Fay']
    teams = [Team(team_id=i, team_abbrev=f'T{i}', owners=[{'firstName': n}], standing=i, wins=10 - i, losses=3 + i,
                  scores=[100] * 17) for i, n in enumerate(names, start=1)]
    a, b, c, d, e, f = teams

    def game(home, hl, away, al, kind):
        return NS(home_team=home, away_team=away, home_lineup=hl, away_lineup=al or [],
                  home_score=score(hl), away_score=score(al) if al else 0,
                  home_projected=40, away_projected=40 if al else -1,
                  is_playoff=True, matchup_type=kind)
    box = {
        15: [game(a, lineup(30, 30, 30, 'RB', 30, 'WR', 0), None, None, 'WINNERS_BRACKET'),     # Ann: bye, huge score
             game(c, lineup(20, 15, 15, 'RB', 10, 'WR', 5), d, lineup(10, 10, 10, 'WR', 10, 'RB', 30), 'WINNERS_BRACKET'),
             game(e, lineup(18, 12, 12, 'WR', 9, 'RB', 2), f, lineup(5, 5, 5, 'RB', 0, 'WR', 1), 'LOSERS_CONSOLATION_LADDER')],
        17: [game(a, lineup(25, 15, 15, 'WR', 10, 'RB', 3), c, lineup(20, 15, 15, 'RB', 8, 'WR', 4), 'WINNERS_BRACKET'),
             game(e, lineup(10, 10, 10, 'RB', 9, 'WR', 0), f, lineup(9, 9, 9, 'RB', 9, 'WR', 0), 'LOSERS_CONSOLATION_LADDER')],
    }
    league = NS(teams=teams, year=2026, current_week=week, scoringPeriodId=scoring_period,
                settings=NS(reg_season_count=14, playoff_team_count=4, playoff_matchup_period_length=1,
                            matchup_periods={str(i): [i] for i in range(1, 18)}),
                box_scores=lambda week=None: box.get(week, box[15]), previousSeasons=[])
    util.set_owner_names(league)
    return league


def test_scoreboard_shows_only_the_playoff_bracket():
    text = espn.get_scoreboard_short(make_league(), week=15)
    assert text == 'Score Update\n🏆 Playoffs\nCal 60.00 - 40.00 Dee'      # consolation games aren't tracked
    final = espn.get_scoreboard_short(make_league(), week=15, final=True)
    assert final == '🏁 FINAL SCORES\nWeek 15\n\n🏆 Playoffs\n▶️ Cal def. Dee\n  • 60.00 - 40.00'


def test_matchups_show_byes_and_seeds():
    text = espn.get_matchups(make_league(), week=15)
    assert '🏈 MATCHUPS · 🏆 Playoffs\n\n▶️ Cal (3) vs Dee (4)\n  • Projected: Cal 60.00 - 40.00 Dee\n\n▶️ Ann (1): BYE 😴' in text
    assert text.startswith('SET YOUR WEEKLY PICKEMS BEFORE THE START OF THE THURSDAY NIGHT GAME')
    assert 'Eve' not in text and 'Fay' not in text and 'Consolation' not in text
    assert 'None' not in text


def test_trophies_ignore_byes():
    text = espn.get_trophies(make_league(), week=15)
    assert 'Ann' not in text            # 120 points on a bye isn't a real game
    assert 'Eve' not in text and 'Fay' not in text     # consolation games aren't tracked
    assert 'None' not in text
    assert 'Cal with 60.00 points' in text


def test_champion_only_in_final_week():
    league = make_league()
    assert espn.get_champion(league, 15) is None
    assert util.owner_name(espn.get_champion(league, 17)) == 'Ann'      # 65 - 58


def _run(monkeypatch, function, league):
    import gamedaybot.espn.espn_bot as bot
    sent = []
    monkeypatch.setattr(bot, 'League', lambda **k: league)
    monkeypatch.setattr(bot.GroupMe, 'send_message', lambda self, t: sent.append(t))
    monkeypatch.setenv('BOT_ID', 'abc123')
    monkeypatch.setenv('LEAGUE_ID', '1')
    bot.espn_bot(function)
    return sent


def test_regular_season_reports_get_one_final_edition(monkeypatch):
    monkeypatch.setattr(espn, 'get_standings', lambda league, top_half=False: 'STANDINGS')
    monkeypatch.setattr(espn, 'get_luck_report', lambda league: 'LUCK')
    assert _run(monkeypatch, 'get_standings', make_league(week=15)) == ['STANDINGS']   # day after Week 14
    assert _run(monkeypatch, 'get_standings', make_league(week=16, scoring_period=16)) == []
    assert _run(monkeypatch, 'get_luck_report', make_league(week=16, scoring_period=16)) == []


def test_fetti_report_after_the_championship(monkeypatch):
    import gamedaybot.espn.history as history
    monkeypatch.setattr(history, 'get_record_alerts', lambda *a, **k: '')
    # ESPN has moved past the last period (17): only the Fetti Report still runs.
    league = make_league(week=17, scoring_period=18)
    sent = _run(monkeypatch, 'get_final', league)
    assert sent[0].startswith('🎊The Fetti Report🎊\n\n🏆 YOUR 2026 CHAMPION: ANN 🏆\n\n🏁 FINAL SCORES\nWeek 17\n\n🏆 Playoffs\n▶️ Ann def. Cal\n  • 65.00 - 58.00')
    assert _run(monkeypatch, 'get_matchups', league) == []


def test_playoff_history_only_for_the_playoff_bracket():
    import gamedaybot.espn.history as history
    league = make_league()
    h = history.History(league, seasons=[{'year': 2025, 'reg_season_count': 1, 'teams': [], 'games': []}],
                        current_weeks=0)
    text = history.get_matchup_history(league, week=15, history=h)
    assert text.startswith('📜 PLAYOFF HISTORY\n\n▶️ Cal (3) vs Dee (4)\n  • Playoffs: first playoff meeting')
    assert '▶️ Ann (1): BYE 😴 · no playoff games yet' in text
    assert 'Eve' not in text and 'Fay' not in text
