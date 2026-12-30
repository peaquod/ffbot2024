"""The Champion Report, on the real 2026 season (dumped after Week 16, Brian as a stand-in champion)."""
import json
import os
from types import SimpleNamespace as NS

import pytest

import gamedaybot.espn.awards as awards
import gamedaybot.espn.champion as champion
from gamedaybot.utils import util

DUMP = os.path.join(os.path.dirname(__file__), 'data', 'season_2026_wk16.json')


class Team(NS):
    __hash__ = object.__hash__
    __eq__ = object.__eq__


@pytest.fixture(autouse=True)
def empty_award_records(tmp_path, monkeypatch):
    monkeypatch.setattr(awards, 'AWARDS_FILE', str(tmp_path / 'awards.json'))


def load(scoring_period=None):
    d = json.load(open(DUMP))
    teams = {t['team_id']: Team(**t) for t in d['teams']}
    weeks = {}
    for w, games in d['weeks'].items():
        weeks[int(w)] = [NS(home_team=teams[g['home']], away_team=teams[g['away']] if g['away'] else None,
                            home_score=g['home_score'], away_score=g['away_score'],
                            is_playoff=g['is_playoff'], matchup_type=g['matchup_type'],
                            home_lineup=[NS(**p) for p in g['home_lineup']],
                            away_lineup=[NS(**p) for p in g['away_lineup']]) for g in games]
    # Pretend Week 16 was the final: Brian vs Sean is the only bracket game left.
    weeks[16] = [m for m in weeks[16] if m.matchup_type != 'WINNERS_BRACKET' or m.home_team.team_id == 8]
    settings = NS(reg_season_count=d['reg_season_count'], matchup_periods={str(i): [i] for i in range(1, 17)})
    lg = NS(year=2026, current_week=17, scoringPeriodId=scoring_period or 17, teams=list(teams.values()),
            settings=settings, previousSeasons=[], box_scores=lambda week=None: weeks[week])
    util.set_owner_names(lg)
    return lg, teams


def test_report_posts():
    lg, teams = load()
    posts = champion.get_champion_report(lg)
    assert len(posts) == 4
    crown, honest, roast, photo = posts
    assert photo['text'] == '📸 Your 2026 champion: Brian 🏆' and photo['image'].endswith('media/photos/brian.jpg')
    assert crown.startswith('🏆🎊 THE CORONATION 🎊🏆\nAll hail your 2026 champion...\n\n👑 BRIAN 👑')
    assert '  • Regular season: 12-2, 1st seed' in crown
    assert '  • Championship: def. Sean 124.98 - 118.48 (by 6.50)' in crown
    assert '  • Semifinals: BYE 😴' in crown
    assert '  • ⭐ MVP: Jaxon Smith-Njigba, 312.46 points as a starter' in crown
    assert crown.endswith('The fetti is yours. Bow down. 🍾')
    assert "🫣 BUT LET'S BE HONEST..." in honest
    assert '  • 🥶 Worst week: 66.62 in a Week 4 loss to Phillip' in honest
    assert roast.startswith('🥈 SO CLOSE 🥈\nSomebody had to lose. Sean, come on down.')
    assert '  • Lost the championship to Brian by 6.50' in roast
    assert 'Samaje Perine (30.10) watched from the bench' in roast


def test_only_due_after_the_final_and_only_once():
    lg, _ = load(scoring_period=16)
    assert not champion.report_due(lg)              # the final is still being played
    lg, _ = load(scoring_period=17)
    assert champion.report_due(lg)
    champion.record_posted(lg, champion.champion_season(lg))
    assert not champion.report_due(lg)              # already posted this year


def test_video_data_and_frames():
    pytest.importorskip('PIL')
    import gamedaybot.espn.champion_video as cv
    lg, _ = load()
    data = cv.video_data(lg, champion.champion_season(lg))
    assert data['name'] == 'Brian' and len(data['weeks']) == 16 and data['weeks'][14]['bye']
    assert data['stats'][0][0] == '🔥'
    frame = cv.week_frame(cv.week_layers(data['weeks'][-1], 'Brian', 16, 'PLAYOFFS 0-0', 'PLAYOFFS 1-0'), 30)
    assert frame.size == (1080, 1920)


def test_due_check_only_for_tuesday_evening():
    import gamedaybot.espn.champion_video as cv
    assert cv.is_due('get_champion_report')
    assert not cv.is_due('fetti_report')
    assert not cv.is_due('thursday_matchups')


def test_tuesday_evening_slot_posts_it_once(monkeypatch):
    import gamedaybot.espn.espn_bot as bot
    lg, _ = load(scoring_period=17)
    sent = []
    monkeypatch.setattr(bot, 'League', lambda **k: lg)
    monkeypatch.setattr(bot.GroupMe, 'send_message', lambda self, t: sent.append(t))
    monkeypatch.setenv('BOT_ID', 'abc123')
    monkeypatch.setenv('LEAGUE_ID', '1')
    monkeypatch.delenv('GITHUB_REPOSITORY', raising=False)
    for f in ('get_power_rankings', 'get_strength_of_schedule', 'get_clown_watch'):
        bot.espn_bot(f)                     # the season is over: these post nothing
    assert sent == []
    bot.espn_bot('champion_report_if_due')
    assert sent[0].startswith('🏆🎊 THE CORONATION') and len(sent) == 4
    bot.espn_bot('champion_report_if_due')  # a second run that week posts nothing more
    assert len(sent) == 4


def test_so_close_but_not_really_for_a_blowout(monkeypatch):
    lg, _ = load()
    assert champion.runner_up_roast(lg, champion.champion_season(lg)).startswith('🥈 SO CLOSE 🥈')   # by 6.50
    monkeypatch.setattr(champion, 'BLOWOUT', 5)
    roast = champion.runner_up_roast(lg, champion.champion_season(lg))
    assert roast.startswith('🥈 SO CLOSE... BUT NOT REALLY 🥈')
    assert roast.endswith('Not even close. Second place is just the first loser. 🥈')
