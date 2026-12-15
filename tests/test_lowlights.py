from types import SimpleNamespace as NS

import gamedaybot.espn.lowlights as lowlights
from gamedaybot.utils import util

SLOTS = ['QB', 'RB', 'WR', 'RB/WR/TE']
ELIG = {'QB': ['QB', 'OP'], 'RB': ['RB', 'RB/WR/TE'], 'WR': ['WR', 'RB/WR/TE']}


class Team(NS):
    __hash__ = object.__hash__
    __eq__ = object.__eq__


def player(name, pos, slot, pts, proj=10):
    return NS(name=name, position=pos, slot_position=slot, points=pts, projected_points=proj,
              eligibleSlots=ELIG[pos])


def lineup(qb, rb, wr, flex_pos, flex, bench_pos, bench):
    """A 4-starter lineup plus one bench player."""
    return [player('Q', 'QB', 'QB', qb), player('R', 'RB', 'RB', rb), player('W', 'WR', 'WR', wr),
            player('F', flex_pos, 'RB/WR/TE', flex), player('B', bench_pos, 'BE', bench)]


def score(lu):
    return round(sum(p.points for p in lu if p.slot_position not in ('BE', 'IR')), 2)


def make_league():
    teams = [Team(team_id=i, team_abbrev=f'T{i}', owners=[{'firstName': n}]) for i, n in
             enumerate(['Ann', 'Bob', 'Cal', 'Dee'], start=1)]
    a, b, c, d = teams
    # week -> list of (home, home lineup, away, away lineup)
    weeks = {
        1: [(a, lineup(20, 15, 15, 'RB', 10, 'WR', 5), b, lineup(10, 10, 10, 'WR', 10, 'RB', 30)),
            (c, lineup(18, 12, 12, 'WR', 9, 'RB', 2), d, lineup(5, 5, 5, 'RB', 0, 'WR', 1))],
        2: [(a, lineup(25, 15, 15, 'WR', 10, 'RB', 3), c, lineup(25, 15, 15, 'RB', 8, 'WR', 4)),
            (b, lineup(10, 12, 10, 'RB', 9, 'WR', 25), d, lineup(12, 10, 10, 'WR', 10, 'RB', 1))],
        3: [(a, lineup(20, 20, 20, 'RB', 20, 'WR', 0), d, lineup(10, 10, 10, 'RB', 9, 'WR', 0)),
            (b, lineup(12, 12, 12, 'WR', 12, 'RB', 20), c, lineup(11, 11, 11, 'RB', 15, 'WR', 0))],
    }
    box = {w: [NS(home_team=h, away_team=aw, home_lineup=hl, away_lineup=al,
                  home_score=score(hl), away_score=score(al)) for h, hl, aw, al in ms]
           for w, ms in weeks.items()}
    league = NS(teams=teams, year=2026, current_week=4, settings=NS(reg_season_count=3),
                box_scores=lambda week=None: box[week], previousSeasons=[])
    util.set_owner_names(league)
    return league


def test_best_possible_score_uses_flex_and_bench():
    lu = lineup(10, 10, 10, 'WR', 10, 'RB', 30)          # 30-point RB benched
    assert lowlights.best_possible_score(lu, SLOTS) == 60.0  # RB 30 + flex RB/WR 10 ...
    lu = lineup(20, 15, 15, 'RB', 10, 'WR', 5)
    assert lowlights.best_possible_score(lu, SLOTS) == 60.0  # already optimal


def test_awards_and_clown():
    # Values checked by hand against make_league()'s box scores.
    league = make_league()
    games = lowlights.season_games(league)
    got = dict(lowlights.awards(league, games))
    assert got == {
        '💩 ROCK BOTTOM': 'Dee: 15.00 in Week 1, the lowest score by any team this season',
        '🪑 BENCH WARMER': 'Bob: left 44.00 points on the bench',            # 20 + 16 + 8
        '🙈 WORST MANAGER': 'Bob: set 74.8% of their best possible lineup',  # (40/60 + 41/57 + 48/56) / 3
        '📉 BIGGEST DISAPPOINTMENT': 'Dee: 24.00 points below projections',  # 96 scored vs 120 projected
        '😱 PUNCHING BAG': 'Dee: lost to Ann by 41.00 in Week 3',
        '💔 HEARTBREAK KID': 'Bob & Cal: 1 loss by less than 5 points',     # 41-42 and 63-65
        '😡 CURSED SCHEDULE': 'Dee: 172.00 points scored against them',
        '🎭 FRAUD OF THE YEAR': 'Dee: +0.7 more wins than they earned',      # 1 win vs 0.33 expected
        '🧊 ICE COLD FINISH': 'Dee: 32.0 points a week over the last 3 weeks',
        '🚑 DEAD SPOT': 'Dee: started 1 player who scored 0 or less',
        '💀 LOSING STREAK': 'Bob: lost 2 straight (Wk 1-2)',
    }
    team, w, l, t, pts = lowlights.clown(league, games)
    assert (util.owner_name(team), w, l, t) == ('Bob', 0, 2, 1)   # Dee is 1-2: beat Bob 42-41


def test_clownies_messages():
    import gamedaybot.espn.history as history
    league = make_league()
    past = history.History(league, seasons=[], current_weeks=0)
    msgs = lowlights.get_clownies(league, past=past)
    assert len(msgs) == 3 and all(len(m) < 1000 for m in msgs)
    assert msgs[0].startswith('🤡🏆 THE 2026 CLOWNIES 🏆🤡\nEnd of Regular Season Lowlight Awards')
    assert '💩 ROCK BOTTOM\n  • Dee\n  • 15.00 in Week 1, the lowest score by any team this season' in msgs[0]
    assert '💀 LOSING STREAK' in msgs[1]
    assert '🤡 BOB 🤡\n  • Record: 0-2-1\n  • Points for: 129.00 (' in msgs[2]
    assert '  • Points against: 150.00 (' in msgs[2]


def test_not_before_season_ends():
    league = make_league()
    league.current_week = 3
    assert lowlights.get_clownies(league) == []


def _media_root(tmp_path, monkeypatch, name='bob'):
    (tmp_path / 'media' / 'photos').mkdir(parents=True)
    (tmp_path / 'media' / 'photos' / f'{name}.jpg').write_bytes(b'jpg')
    (tmp_path / 'media' / 'clownies' / '2026').mkdir(parents=True)
    (tmp_path / 'media' / 'clownies' / '2026' / 'clown_of_the_year.mp4').write_bytes(b'mp4')
    monkeypatch.setattr(lowlights, 'REPO_ROOT', str(tmp_path))
    monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/repo')
    monkeypatch.delenv('MEDIA_BASE_URL', raising=False)
    monkeypatch.delenv('GITHUB_SHA', raising=False)


def test_clown_photo_and_video_follow_the_coronation(tmp_path, monkeypatch):
    _media_root(tmp_path, monkeypatch)
    import gamedaybot.espn.history as history
    league = make_league()
    msgs = lowlights.get_clownies(league, past=history.History(league, seasons=[], current_weeks=0))
    assert len(msgs) == 5
    photo, video = msgs[3], msgs[4]
    assert photo['text'] == '📸 Your 2026 Clown of the Year: Bob 🤡'
    assert photo['image'].endswith('media/photos/bob.jpg')
    assert photo['link'] == 'https://cdn.jsdelivr.net/gh/owner/repo@master/media/photos/bob.jpg'
    assert video == {'text': "🎬 Bob's 2026 season, one loss at a time:",
                     'link': 'https://cdn.jsdelivr.net/gh/owner/repo@master/media/clownies/2026/clown_of_the_year.mp4'}


def test_no_media_files_means_no_media_posts(tmp_path, monkeypatch):
    _media_root(tmp_path, monkeypatch, name='someone_else')
    (tmp_path / 'media' / 'clownies' / '2026' / 'clown_of_the_year.mp4').unlink()
    league = make_league()
    import gamedaybot.espn.history as history
    assert len(lowlights.get_clownies(league, past=history.History(league, seasons=[], current_weeks=0))) == 3


def test_send_media_with_and_without_token(monkeypatch):
    import gamedaybot.espn.espn_bot as bot
    calls = []
    gm = NS(send_message=lambda t: calls.append(('text', t)),
            upload_picture=lambda path, token: calls.append(('upload', path, token)) or 'https://i.groupme.com/x.jpg',
            send_picture=lambda t, url: calls.append(('picture', t, url)))
    quiet = NS(send_message=lambda t: None)
    post = {'text': 'Clown!', 'image': '/p/bob.jpg', 'link': 'https://cdn/bob.jpg'}
    monkeypatch.delenv('GROUPME_ACCESS_TOKEN', raising=False)
    bot._send_media(post, gm, quiet, quiet)
    assert calls == [('text', 'Clown!\nhttps://cdn/bob.jpg')]
    calls.clear()
    monkeypatch.setenv('GROUPME_ACCESS_TOKEN', 'tok')
    bot._send_media(post, gm, quiet, quiet)
    assert calls == [('upload', '/p/bob.jpg', 'tok'), ('picture', 'Clown!', 'https://i.groupme.com/x.jpg')]


def test_media_links_pin_the_commit(tmp_path, monkeypatch):
    _media_root(tmp_path, monkeypatch)
    monkeypatch.setenv('GITHUB_SHA', 'abc123')
    assert lowlights.media_url('media/photos/bob.jpg') == 'https://cdn.jsdelivr.net/gh/owner/repo@abc123/media/photos/bob.jpg'


def test_points_vs_league_average():
    league = make_league()
    games = lowlights.season_games(league)
    bob = league.teams[1]
    # Points for: Ann 205, Bob 129, Cal 162, Dee 96 -> avg 148.00. Points against: Ann 142, Bob 150, Cal 128, Dee 172.
    # (Points for and against both total 592 over the league, so both averages are 148.00.)
    assert lowlights._points_vs_average(league, games, bob) == [
        '  • Points for: 129.00 (19.00 below the league avg of 148.00)',
        '  • Points against: 150.00 (2.00 above the league avg of 148.00)']


def test_coronation_sign_off():
    import gamedaybot.espn.history as history
    league = make_league()
    msg = lowlights.get_clownies(league, past=history.History(league, seasons=[], current_weeks=0))[2]
    assert msg.endswith('People never forget.\nWear the paint with pride. 🎈')
