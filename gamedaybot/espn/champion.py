"""
The Champion Report: the celebration after the championship game, in the style of the
Clownies. The champion gets the coronation (with a few honest jabs), the runner-up gets roasted,
and the champion's photo and season highlight video follow.
"""
import os
import sys

if os.environ.get("AWS_EXECUTION_ENV") is not None:
    import utils.util as util
    import espn.history as history
    import espn.lowlights as lowlights
    import espn.functionality as espn
    import espn.awards as awards
else:
    sys.path.insert(1, os.path.abspath('.'))
    import gamedaybot.utils.util as util
    import gamedaybot.espn.history as history
    import gamedaybot.espn.lowlights as lowlights
    import gamedaybot.espn.functionality as espn
    import gamedaybot.espn.awards as awards


VIDEO = 'media/champions/{year}/champion.mp4'
BLOWOUT = 10        # points: lose the final by more than this and it wasn't that close


def round_name(week, final_week):
    return {0: 'CHAMPIONSHIP', 1: 'SEMIFINALS', 2: 'QUARTERFINALS'}.get(final_week - week, 'PLAYOFFS')


def _players(lineup, bench=False):
    keep = [p for p in lineup if (p.slot_position == 'BE') == bench and p.slot_position != 'IR']
    return [{'name': p.name, 'pts': round(p.points, 2), 'pos': p.position} for p in
            sorted(keep, key=lambda p: -p.points)]


def champion_season(league, final_week=None, champ=None):
    """
    Everything the report and the video need, or None before the championship is decided:
    {'champ', 'runner_up', 'final_week', 'weeks': [...], 'games': regular-season games}.
    Each week: {'week', 'label', 'playoff', 'bye', 'opp', 'score', 'opp_score', 'best',
                'starters', 'bench', 'opp_starters', 'median'}.
    """
    final_week = final_week or len(league.settings.matchup_periods)
    reg = league.settings.reg_season_count
    champ = champ or espn.get_champion(league, final_week)
    if not champ:
        return None
    games = lowlights.season_games(league, reg)
    weeks, runner_up = [], None
    for week in range(1, final_week + 1):
        box = league.box_scores(week=week)
        playoff = week > reg
        slots = lowlights._starter_slots(box)
        scores = [s for m in espn._real_games(box) for s in (m.home_score, m.away_score)]
        median = sorted(scores)[len(scores) // 2] if scores else 0
        label = round_name(week, final_week) if playoff else f'WEEK {week}'
        found = False
        for m in (espn._tracked(box) if playoff else box):
            if m.home_team is not champ and m.away_team is not champ:
                continue
            found = True
            if not m.away_team:
                weeks.append({'week': week, 'label': label, 'playoff': playoff, 'bye': True})
                break
            mine = m.home_team is champ
            lineup, opp_lineup = (m.home_lineup, m.away_lineup) if mine else (m.away_lineup, m.home_lineup)
            score, opp_score = (m.home_score, m.away_score) if mine else (m.away_score, m.home_score)
            opp = m.away_team if mine else m.home_team
            if week == final_week:
                runner_up = opp
            weeks.append({'week': week, 'label': label, 'playoff': playoff, 'bye': False,
                          'opp': util.owner_name(opp), 'opp_team': opp,
                          'score': round(score, 2), 'opp_score': round(opp_score, 2),
                          'best': max(lowlights.best_possible_score(lineup, slots), round(score, 2)),
                          'starters': _players(lineup), 'bench': _players(lineup, bench=True),
                          'opp_starters': _players(opp_lineup), 'median': median,
                          'opp_lineup': opp_lineup, 'slots': slots})
            break
        if playoff and not found:
            weeks.append({'week': week, 'label': label, 'playoff': True, 'bye': True})
    return {'champ': champ, 'runner_up': runner_up, 'final_week': final_week, 'weeks': weeks, 'games': games}


def _record(weeks):
    w = sum(1 for x in weeks if not x['bye'] and x['score'] > x['opp_score'])
    l = sum(1 for x in weeks if not x['bye'] and x['score'] < x['opp_score'])
    t = sum(1 for x in weeks if not x['bye'] and x['score'] == x['opp_score'])
    return w, l, t


def _rank(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _list(items):
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


# ---------------------------------------------------------------- 1. the coronation

def coronation(league, s, h=None):
    champ = s['champ']
    name = util.owner_name(champ)
    reg_weeks = [x for x in s['weeks'] if not x['playoff']]
    po_weeks = [x for x in s['weeks'] if x['playoff']]
    w, l, t = _record(reg_weeks)
    lines = ['🏆🎊 THE CORONATION 🎊🏆', f'All hail your {league.year} champion...', '', f'👑 {name.upper()} 👑',
             f'  • Regular season: {history._record(w, l, t)}, {_rank(champ.standing)} seed']
    lines += lowlights._points_vs_average(league, s['games'], champ)

    lines += ['', '🛣️ The road to the title']
    for x in po_weeks:
        nice = x['label'].title()
        if x['bye']:
            lines.append(f'  • {nice}: BYE 😴')
        else:
            margin = x['score'] - x['opp_score']
            lines.append(f"  • {nice}: def. {x['opp']} {x['score']:.2f} - {x['opp_score']:.2f}"
                         + (f' (by {margin:.2f})' if x is po_weeks[-1] else ''))

    stats = []
    played = [x for x in s['weeks'] if not x['bye']]
    best = max(played, key=lambda x: x['score'])
    stats.append(f"🔥 Best week: {best['score']:.2f} ({best['label'].title()} vs {best['opp']})")
    totals = {}
    for x in played:
        for p in x['starters']:
            totals[p['name']] = totals.get(p['name'], 0) + p['pts']
    if totals:
        mvp, pts = max(totals.items(), key=lambda kv: kv[1])
        stats.append(f'⭐ MVP: {mvp}, {pts:,.2f} points as a starter')
    run = top = 0
    for x in played:
        run = run + 1 if x['score'] > x['opp_score'] else 0
        top = max(top, run)
    if top >= 3:
        stats.append(f'📈 Longest win streak: {top} straight')
    closing = []
    try:
        h = h or history.History(league, current_weeks=0)
        if h.has_history:
            key = h.team_key(champ)
            mine = [y for y, k in h.champions() if k == key]
            years = history._years(mine + [league.year])
            if mine and max(mine) == league.year - 1:
                stats.append(f'🔁 BACK-TO-BACK champion! Career titles: {len(mine) + 1} ({years})')
            elif mine:
                stats.append(f'🏆 Career titles: {len(mine) + 1} ({years})')
            else:
                stats.append('🏆 First career title!')
            pw, pl = h.playoff_record(key)
            tw, tl, _ = _record([x for x in po_weeks])
            stats.append(f'📜 All-time playoff record: {pw + tw}-{pl + tl}')
            recent = [f'{h.name(k)} ({history._y(y)})' for y, k in reversed(h.champions()) if k != key][:3]
            if recent:
                closing.append(f'Joins former champions {_list(recent)}.')
    except Exception:
        pass
    lines += ['', '📊 By the numbers'] + [f'  • {x}' for x in stats] + [''] + closing
    lines += ['The fetti is yours. Bow down. 🍾']
    return history._footnote('\n'.join(lines))


# ---------------------------------------------------------------- 2. the honest jabs

def jabs(league, s):
    """A few embarrassing moments from the champion's own season."""
    champ = s['champ']
    name = util.owner_name(champ)
    played = [x for x in s['weeks'] if not x['bye']]
    out = []
    clown = None
    try:
        clown = lowlights.clown(league, s['games'])[0]
    except Exception:
        pass
    losses = [x for x in played if x['score'] < x['opp_score']]
    to_clown = [x for x in losses if clown is not None and x.get('opp_team') is clown]
    if to_clown:
        x = to_clown[0]
        out.append(f"🤡 Lost to the Clown of the Year ({x['opp']}) in {x['label'].title()}, "
                   f"{x['score']:.2f} - {x['opp_score']:.2f}")
    worst = min(played, key=lambda x: x['score'])
    if worst not in to_clown:
        result = 'loss to' if worst['score'] < worst['opp_score'] else 'win over'
        out.append(f"🥶 Worst week: {worst['score']:.2f} in a {worst['label'].title()} {result} {worst['opp']}")
    lucky = [x for x in played if not x['playoff'] and x['opp_score'] < x['score'] < x['median']]
    if lucky:
        out.append(f"🍀 {len(lucky)} win{'s' if len(lucky) != 1 else ''} with a below-median score "
                   f"({', '.join('Wk ' + str(x['week']) for x in lucky)})")
    # Points left on the bench this regular season, ranked against the league.
    left = {}
    for g in s['games']:
        left[g['team']] = left.get(g['team'], 0) + (g['best'] - g['score'])
    if champ in left and left[champ] > 0:
        rank = sorted(left.values(), reverse=True).index(left[champ]) + 1
        tail = ', the most in the league' if rank == 1 else f', {_rank(rank)}-most in the league' if rank <= 4 else ''
        out.append(f'🪑 Left {left[champ]:,.2f} points on the bench this regular season{tail}')
    bench_losses = [x for x in losses if x['best'] > x['opp_score']]
    if bench_losses:
        out.append(f"🙈 {len(bench_losses)} loss{'es' if len(bench_losses) != 1 else ''} his own bench would have won "
                   f"({', '.join('Wk ' + str(x['week']) for x in bench_losses)})")
    try:
        mine = [e for e in awards.entries(espn.GACY) if e['year'] == league.year
                and awards.same_person(e, champ, name)]
        if mine:
            out.append(f"🤡 Earned a Gacy this season ({', '.join('Wk ' + str(e['week']) for e in mine)})")
    except Exception:
        pass
    if not out:
        return ''
    return '\n'.join(['🫣 BUT LET\'S BE HONEST...', f'Even {name} had some moments:', ''] +
                     [f'  • {x}' for x in out[:4]] + ['', 'A champion is still a champion. Barely. 😏'])


# ---------------------------------------------------------------- 3. the runner-up roast

def runner_up_roast(league, s, h=None):
    loser = s['runner_up']
    final = next((x for x in s['weeks'] if x['week'] == s['final_week'] and not x['bye']), None)
    if loser is None or final is None:
        return ''
    name = util.owner_name(loser)
    margin = final['score'] - final['opp_score']
    blowout = margin > BLOWOUT
    lines = ['🥈 SO CLOSE... BUT NOT REALLY 🥈' if blowout else '🥈 SO CLOSE 🥈', f'Somebody had to lose. {name}, come on down.', '',
             f"  • Lost the championship to {util.owner_name(s['champ'])} by {margin:.2f}"]
    mine = [g['score'] for g in s['games'] if g['team'] is loser]
    if mine:
        avg = sum(mine) / len(mine)
        diff = final['opp_score'] - avg
        if diff < 0:
            lines.append(f"  • Scored {final['opp_score']:.2f} in the biggest game of the year, "
                         f'{-diff:.2f} below his season average')
        else:
            lines.append(f"  • Scored {final['opp_score']:.2f}, above his season average, and STILL lost")
    opp_lineup = final.get('opp_lineup') or []
    best = lowlights.best_possible_score(opp_lineup, final.get('slots') or []) if opp_lineup else 0
    bench = _players(opp_lineup, bench=True)
    if best > final['score'] and bench and bench[0]['pts'] > 0:
        lines.append(f"  • 🪑 His own bench would have won him the title. {bench[0]['name']} "
                     f"({bench[0]['pts']:.2f}) watched from the bench")
    starters = _players(opp_lineup)
    if starters:
        dud = starters[-1]
        lines.append(f"  • 🤡 {dud['name']} put up {dud['pts']:.2f} in the championship")
    try:
        h = h or history.History(league, current_weeks=0)
        if h.has_history:
            key = h.team_key(loser)
            finals = {}
            for y, w, a, sa, b, sb in h.playoff_games:
                finals.setdefault(y, (w, a, sa, b, sb))
                if w > finals[y][0]:
                    finals[y] = (w, a, sa, b, sb)
            lost = [y for y, (_, a, sa, b, sb) in finals.items()
                    if (a == key and sa < sb) or (b == key and sb < sa)]
            titles = [y for y, k in h.champions() if k == key]
            if lost:
                lines.append(f'  • 🥈 Career runner-up finishes: {len(lost) + 1} '
                             f'({history._years(lost + [league.year])})')
            if not titles:
                lines.append('  • 🏆 Career titles: still 0')
    except Exception:
        pass
    lines += ['', ('Not even close. ' if blowout else 'So close. Not close enough. ')
              + 'Second place is just the first loser. 🥈']
    return history._footnote('\n'.join(lines))


# ---------------------------------------------------------------- 4. media

def champion_media(league, champ):
    """The champion's photo (media/photos/<name>.jpg) and season video (media/champions/<year>/)."""
    name = util.owner_name(champ)
    posts = []
    photo = f'media/photos/{lowlights._slug(name)}.jpg'
    if os.path.exists(os.path.join(lowlights.REPO_ROOT, photo)):
        posts.append({'text': f'📸 Your {league.year} champion: {name} 🏆',
                      'image': os.path.join(lowlights.REPO_ROOT, photo), 'link': lowlights.media_url(photo)})
    video = VIDEO.format(year=league.year)
    if os.path.exists(os.path.join(lowlights.REPO_ROOT, video)) and lowlights.media_url(video):
        posts.append({'text': f"🎬 {name}'s {league.year} championship season, one win at a time:",
                      'link': lowlights.media_url(video)})
    return posts


POSTED = 'champion_report'


def report_due(league):
    """True the week after the championship (final scored, champion known) until the report is posted."""
    final_week = len(league.settings.matchup_periods)
    if league.scoringPeriodId <= final_week:
        return False
    if any(e['year'] == league.year for e in awards.entries(POSTED)):
        return False
    return espn.get_champion(league, final_week) is not None


def record_posted(league, season):
    return awards.record(POSTED, [{'year': league.year, 'week': season['final_week'],
                                   'name': util.owner_name(season['champ']),
                                   'owner_ids': awards.owner_ids(season['champ'])}])


def get_champion_report(league, final_week=None, champ=None, season=None):
    """The Champion Report as a list of GroupMe posts, or [] before the championship is decided."""
    s = season or champion_season(league, final_week, champ)
    if not s:
        return []
    h = None
    try:
        h = history.History(league, current_weeks=0)
    except Exception:
        pass
    posts = [coronation(league, s, h), jabs(league, s), runner_up_roast(league, s, h)]
    try:
        posts += champion_media(league, s['champ'])
    except Exception:
        pass
    return [p for p in posts if p]
