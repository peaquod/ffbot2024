"""
The Clownies: end-of-regular-season lowlight awards, ending with the crowning of the
season's clown (the worst regular-season record, fewest points breaking ties).

Uses only regular-season weeks. Several people can share an award, and one person can win
several.
"""
import os
import sys

if os.environ.get("AWS_EXECUTION_ENV") is not None:
    import utils.util as util
    import espn.history as history
else:
    sys.path.insert(1, os.path.abspath('.'))
    import gamedaybot.utils.util as util
    import gamedaybot.espn.history as history

CLOSE_LOSS = 5          # points: a loss by less than this is a heartbreaker
FINAL_STRETCH = 4       # weeks counted for the Ice Cold Finish


# ---------------------------------------------------------------- season data

def _starter_slots(box_scores):
    """The starting slots in use this week, from the fullest lineup in the league."""
    best = []
    for m in box_scores:
        for lineup in (m.home_lineup, getattr(m, 'away_lineup', None) or []):
            slots = [p.slot_position for p in lineup if p.slot_position not in ('BE', 'IR')]
            if len(slots) > len(best):
                best = slots
    return best


def best_possible_score(lineup, slots):
    """The highest score any legal lineup from this roster could have scored."""
    pool = [p for p in lineup if p.slot_position != 'IR']
    eligible = {i: set(getattr(p, 'eligibleSlots', []) or [p.position]) for i, p in enumerate(pool)}
    # Fill the most restrictive slots first so the search stays small.
    order = sorted(slots, key=lambda s: sum(1 for e in eligible.values() if s in e))
    best = [0.0]
    ranked = sorted(range(len(pool)), key=lambda i: -pool[i].points)

    def search(k, used, total):
        if k == len(order):
            best[0] = max(best[0], total)
            return
        # Upper bound: the best unused players for the remaining slots.
        rest = [pool[i].points for i in ranked if i not in used][:len(order) - k]
        if total + sum(max(0, r) for r in rest) <= best[0]:
            return
        placed = False
        for i in ranked:
            if i not in used and order[k] in eligible[i]:
                placed = True
                search(k + 1, used | {i}, total + pool[i].points)
        if not placed:
            search(k + 1, used, total)      # nobody eligible: slot stays empty
    search(0, frozenset(), 0.0)
    return round(best[0], 2)


def season_games(league, weeks=None):
    """
    Every regular-season team-game:
    [{'week', 'team', 'opp', 'score', 'opp_score', 'best', 'projected', 'zeros'}]
    """
    weeks = weeks or league.settings.reg_season_count
    games = []
    for week in range(1, weeks + 1):
        box = league.box_scores(week=week)
        slots = _starter_slots(box)
        for m in box:
            if not m.away_team:
                continue
            sides = ((m.home_team, m.home_score, m.home_lineup, m.away_team, m.away_score),
                     (m.away_team, m.away_score, m.away_lineup, m.home_team, m.home_score))
            for team, score, lineup, opp, opp_score in sides:
                starters = [p for p in lineup if p.slot_position not in ('BE', 'IR')]
                games.append({
                    'week': week, 'team': team, 'opp': opp,
                    'score': round(score, 2), 'opp_score': round(opp_score, 2),
                    'best': max(best_possible_score(lineup, slots), round(score, 2)),
                    'projected': round(sum(p.projected_points for p in starters), 2),
                    'zeros': sum(1 for p in starters if p.points <= 0 and p.position != 'D/ST')
                             + (len(slots) - len(starters)),
                })
    return games


# ---------------------------------------------------------------- the awards

def _names(teams):
    names = [util.owner_name(t) for t in teams]
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' & ' + names[-1]


def _winners(values, lowest=False):
    """The team(s) with the best value (highest, or lowest), and that value."""
    if not values:
        return [], None
    target = min(values.values()) if lowest else max(values.values())
    return [t for t, v in values.items() if round(v, 2) == round(target, 2)], target


def awards(league, games):
    """[(emoji title, line)] for the 11 lowlight awards."""
    teams = [t for t in league.teams if any(g['team'] is t for g in games)]
    by_team = {t: [g for g in games if g['team'] is t] for t in teams}
    out = []

    # 1. Rock Bottom: lowest single-week score
    low = min(games, key=lambda g: g['score'])
    lows = [g for g in games if g['score'] == low['score']]
    out.append(('💩 ROCK BOTTOM', ' & '.join(f"{util.owner_name(g['team'])}: {g['score']:.2f} in Week {g['week']}"
                                            for g in lows) + ', the lowest score by any team this season'))

    # 2. Bench Warmer: most points left on the bench
    bench = {t: sum(g['best'] - g['score'] for g in gs) for t, gs in by_team.items()}
    who, value = _winners(bench)
    out.append(('🪑 BENCH WARMER', f'{_names(who)}: left {value:.2f} points on the bench'))

    # 3. Worst Manager: lowest average share of the best possible lineup
    pct = {t: sum(g['score'] / g['best'] for g in gs if g['best']) / len(gs) * 100 for t, gs in by_team.items()}
    who, value = _winners(pct, lowest=True)
    out.append(('🙈 WORST MANAGER', f'{_names(who)}: set {value:.1f}% of their best possible lineup'))

    # 4. Biggest Disappointment: furthest below projections
    under = {t: sum(g['score'] - g['projected'] for g in gs) for t, gs in by_team.items()}
    who, value = _winners(under, lowest=True)
    if value < 0:
        out.append(('📉 BIGGEST DISAPPOINTMENT', f'{_names(who)}: {-value:.2f} points below projections'))
    else:
        out.append(('📉 BIGGEST DISAPPOINTMENT', f'{_names(who)}: closest to falling short of projections'))

    # 5. Punching Bag: worst single beatdown
    beat = max(games, key=lambda g: g['opp_score'] - g['score'])
    margin = beat['opp_score'] - beat['score']
    out.append(('😱 PUNCHING BAG', f"{util.owner_name(beat['team'])}: lost to {util.owner_name(beat['opp'])} "
                                  f"by {margin:.2f} in Week {beat['week']}"))

    # 6. Heartbreak Kid: most losses by under CLOSE_LOSS points
    close = {t: sum(1 for g in gs if 0 < g['opp_score'] - g['score'] < CLOSE_LOSS) for t, gs in by_team.items()}
    who, value = _winners(close)
    if value:
        out.append(('💔 HEARTBREAK KID', f'{_names(who)}: {value} loss{"es" if value != 1 else ""} '
                                        f'by less than {CLOSE_LOSS} points'))
    else:
        out.append(('💔 HEARTBREAK KID', f'Nobody! No one lost by less than {CLOSE_LOSS} points all season'))

    # 7. Cursed Schedule: most points scored against them
    against = {t: sum(g['opp_score'] for g in gs) for t, gs in by_team.items()}
    who, value = _winners(against)
    out.append(('😡 CURSED SCHEDULE', f'{_names(who)}: {value:,.2f} points scored against them'))

    # 8. Fraud of the Year: most wins beyond expected wins
    expected = {t: 0.0 for t in teams}
    for week in sorted({g['week'] for g in games}):
        wk = [g for g in games if g['week'] == week]
        for g in wk:
            others = [o for o in wk if o['team'] is not g['team']]
            beat_n = sum(1 for o in others if o['score'] < g['score'])
            tied = sum(1 for o in others if o['score'] == g['score'])
            expected[g['team']] += (beat_n + 0.5 * tied) / len(others)
    wins = {t: sum(1 for g in gs if g['score'] > g['opp_score']) + 0.5 * sum(1 for g in gs if g['score'] == g['opp_score'])
            for t, gs in by_team.items()}
    luck = {t: wins[t] - expected[t] for t in teams}
    who, value = _winners(luck)
    out.append(('🎭 FRAUD OF THE YEAR', f'{_names(who)}: {value:+.1f} more wins than they earned'))

    # 9. Ice Cold Finish: worst average over the final weeks
    last_weeks = sorted({g['week'] for g in games})[-FINAL_STRETCH:]
    finish = {t: sum(g['score'] for g in gs if g['week'] in last_weeks) / max(1, sum(1 for g in gs if g['week'] in last_weeks))
              for t, gs in by_team.items()}
    who, value = _winners(finish, lowest=True)
    out.append(('🧊 ICE COLD FINISH', f'{_names(who)}: {value:.1f} points a week over the last {len(last_weeks)} weeks'))

    # 10. Dead Spot: most starters who put up a zero (or worse)
    zeros = {t: sum(g['zeros'] for g in gs) for t, gs in by_team.items()}
    who, value = _winners(zeros)
    if value:
        out.append(('🚑 DEAD SPOT', f'{_names(who)}: started {value} player{"s" if value != 1 else ""} who scored 0 or less'))
    else:
        out.append(('🚑 DEAD SPOT', 'Nobody! Every starter scored all season'))

    # 11. Longest losing streak
    streaks = {}
    for t, gs in by_team.items():
        run = best = 0
        start = best_span = None
        for g in sorted(gs, key=lambda g: g['week']):
            if g['score'] < g['opp_score']:
                run += 1
                start = g['week'] if run == 1 else start
                if run > best:
                    best, best_span = run, (start, g['week'])
            else:
                run = 0
        streaks[t] = (best, best_span)
    top = max(v[0] for v in streaks.values())
    if top:
        who = [t for t, v in streaks.items() if v[0] == top]
        spans = '; '.join(f'Wk {streaks[t][1][0]}-{streaks[t][1][1]}' for t in who)
        out.append(('💀 LOSING STREAK', f'{_names(who)}: lost {top} straight ({spans})'))
    return out


def clown(league, games):
    """The season's clown: worst record, then fewest points. (team, wins, losses, ties, points)"""
    rows = []
    for t in league.teams:
        gs = [g for g in games if g['team'] is t]
        if not gs:
            continue
        w = sum(1 for g in gs if g['score'] > g['opp_score'])
        l = sum(1 for g in gs if g['score'] < g['opp_score'])
        ti = len(gs) - w - l
        rows.append((t, w, l, ti, sum(g['score'] for g in gs)))
    return min(rows, key=lambda r: ((r[1] + 0.5 * r[3]) / (r[1] + r[2] + r[3]), r[4]))


def clown_history(h, team, games, w, l, t):
    """Embarrassing lines putting the clown's season in league-history context (no past glory)."""
    key = h.team_key(team)
    name = util.owner_name(team)
    mine = sorted((g for g in games if g['team'] is team), key=lambda g: g['week'])
    lines = []

    clowns = h.true_clowns()
    own = [y for y, k, *_ in clowns if k == key]
    if own:
        lines.append(f'🤡 Career clown titles: {len(own) + 1} ({history._years(own + [h.league.year])})')
    elif clowns:
        lines.append('🤡 First career clown title')

    # Where this record ranks among every regular season in league history.
    pct = (w + 0.5 * t) / max(1, w + l + t)
    past = [(history._pct(r[2], r[3], r[4]), r[0], r[1], r[2:5]) for r in h.season_records()]
    worse = [r for r in past if r[0] < pct]
    if not worse:
        lines.append(f'📉 Worst record in league history')
    elif len(worse) <= 4:
        worst = min(past)
        rank = len(worse) + 1
        suffix = {2: 'nd', 3: 'rd'}.get(rank, 'th')
        lines.append(f'📉 {rank}{suffix}-worst record in league history '
                     f'(worst: {h.name(worst[2])} {history._record(*worst[3])}, {history._y(worst[1])})')

    # Longest losing streak this season vs the league record.
    run = best = 0
    for g in mine:
        run = run + 1 if g['score'] < g['opp_score'] else 0
        best = max(best, run)
    _, best_l, _ = h.streaks()
    if best >= 3 and best_l:
        rec_key, (rec_n, rec_s, rec_e) = max(best_l.items(), key=lambda kv: kv[1][0])
        if best > rec_n:
            lines.append(f'💀 {best}-game losing streak: a NEW league record')
        elif best == rec_n:
            lines.append(f'💀 {best}-game losing streak: ties the league record')
        else:
            lines.append(f'💀 {best}-game losing streak (record: {h.name(rec_key)}, {rec_n})')

    # Losses the bench could have won.
    winnable = [g['week'] for g in mine if g['score'] < g['opp_score'] < g['best']]
    if winnable:
        lines.append(f'🪑 {len(winnable)} loss{"es" if len(winnable) != 1 else ""} their own bench would have won '
                     f'(Wk {", ".join(str(x) for x in winnable)})')

    # All-time record, only if it's a losing one: nothing but embarrassing stats here.
    table = h.all_time()
    aw, al, at = (table.get(key) or [0, 0, 0])[:3]
    aw, al, at = aw + w, al + l, at + t
    if al > aw:
        lines.append(f'📜 All-time: {history._record(aw, al, at)}')
    return lines


def _points_vs_average(league, games, team):
    """Bullets comparing the team's points for and against with the league average."""
    totals = {}
    for g in games:
        row = totals.setdefault(g['team'], [0.0, 0.0])
        row[0] += g['score']
        row[1] += g['opp_score']
    if team not in totals or not totals:
        return []
    avg_for = sum(r[0] for r in totals.values()) / len(totals)
    avg_against = sum(r[1] for r in totals.values()) / len(totals)
    pf, pa = totals[team]

    def vs(value, avg):
        diff = value - avg
        if abs(diff) < 0.005:
            return 'right at the league avg'
        return f"{abs(diff):,.2f} {'above' if diff > 0 else 'below'} the league avg of {avg:,.2f}"
    return [f'  • Points for: {pf:,.2f} ({vs(pf, avg_for)})',
            f'  • Points against: {pa:,.2f} ({vs(pa, avg_against)})']


def coronation(league, games, past=None):
    team, w, l, t, pts = clown(league, games)
    name = util.owner_name(team)
    record = f'{w}-{l}' + (f'-{t}' if t else '')
    lines = ['👑🤡 AND NOW... 🤡👑', f'Your {league.year} Clown of the Year is...', '', f'🤡 {name.upper()} 🤡',
             f'  • Record: {record}'] + _points_vs_average(league, games, team) + ['']
    try:
        h = past or history.History(league, current_weeks=0)
        if h.has_history:
            stats = clown_history(h, team, games, w, l, t)
            if stats:
                lines += ['📊 By the numbers'] + [f'  • {x}' for x in stats] + ['']
            recent = [(y, k) for y, k, *_ in reversed(h.true_clowns())][:3]
            if recent:
                past = [f'{h.name(k)} ({history._y(y)})' for y, k in recent]
                listed = past[0] if len(past) == 1 else ', '.join(past[:-1]) + ' and ' + past[-1]
                lines.append(f'Joins former Clown of the Year winners {listed}.')
    except Exception:
        pass
    lines.append('People never forget.')
    lines.append('Wear the paint with pride. 🎈')
    return history._footnote('\n'.join(lines))


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _slug(name):
    return ''.join(c if c.isalnum() else '_' for c in name.strip().lower()).strip('_')


def media_url(rel_path):
    """
    A public link to a file in this repo. jsDelivr serves GitHub files with proper types,
    so videos play in the browser. Set MEDIA_BASE_URL to use another host.
    """
    base = os.environ.get('MEDIA_BASE_URL')
    if not base:
        repo = os.environ.get('GITHUB_REPOSITORY')
        if not repo:
            return None
        # Pin to the exact commit being run (GITHUB_SHA), so a cached old copy is never served.
        # MEDIA_SHA is the commit that added a freshly rendered video during this run.
        sha = os.environ.get('MEDIA_SHA') or os.environ.get('GITHUB_SHA') or 'master'
        base = f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/"
    return base.rstrip('/') + '/' + rel_path


def clown_media(league, team):
    """
    Media posts for the coronation, from files in the repo:
      media/photos/<owner name>.jpg               (e.g. media/photos/paul.jpg)
      media/clownies/<year>/clown_of_the_year.mp4 (the clown's season replay video)
    """
    name = util.owner_name(team)
    posts = []
    photo = f'media/photos/{_slug(name)}.jpg'
    if os.path.exists(os.path.join(REPO_ROOT, photo)):
        posts.append({'text': f'📸 Your {league.year} Clown of the Year: {name} 🤡',
                      'image': os.path.join(REPO_ROOT, photo), 'link': media_url(photo)})
    video = f'media/clownies/{league.year}/clown_of_the_year.mp4'
    if os.path.exists(os.path.join(REPO_ROOT, video)) and media_url(video):
        posts.append({'text': f"🎬 {name}'s {league.year} season, one loss at a time:", 'link': media_url(video)})
    return posts


def _award_block(title, line):
    """An award as a header and bullets: who won it, then what they did."""
    who, _, what = line.partition(': ')
    if not what:
        return f'{title}\n  • {line}\n'
    return f'{title}\n  • {who}\n  • {what[0].upper() + what[1:]}\n'


def get_clownies(league, games=None, past=None):
    """
    The Clownies, as a list of GroupMe messages: the awards (in two posts) and the coronation.
    Returns [] until the regular season is over.
    """
    reg = league.settings.reg_season_count
    if league.current_week - 1 < reg:
        return []
    games = games if games is not None else season_games(league, reg)
    if not games:
        return []
    items = awards(league, games)
    header = [f'🤡🏆 THE {league.year} CLOWNIES 🏆🤡', 'End of Regular Season Lowlight Awards', '']
    half = (len(items) + 1) // 2
    first = header + [_award_block(title, line) for title, line in items[:half]]
    second = [_award_block(title, line) for title, line in items[half:]]
    messages = ['\n'.join(first).strip(), '\n'.join(second).strip(), coronation(league, games, past)]
    try:
        messages += clown_media(league, clown(league, games)[0])
    except Exception:
        pass
    return messages
