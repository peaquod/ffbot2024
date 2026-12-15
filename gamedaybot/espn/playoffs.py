"""
Strength of Playoff Schedule: for every team still alive in the winners bracket, this
round's opponent (or bye), the chance of winning it, who comes next, and title odds from
simulating the rest of the bracket.

Assumes ESPN's standard fixed bracket (no reseeding): seeds are placed 1v8, 4v5, 2v7, 3v6
(missing seeds are byes), and winners meet in that order.
"""
import os
import random
import statistics
import sys

if os.environ.get("AWS_EXECUTION_ENV") is not None:
    import utils.util as util
else:
    sys.path.insert(1, os.path.abspath('.'))
    import gamedaybot.utils.util as util


def _bracket_order(size):
    """Standard seed order for a bracket of `size` slots (a power of two)."""
    order = [1]
    while len(order) < size:
        n = len(order) * 2
        order = [s for o in order for s in (o, n + 1 - o)]
    return order


def _strength(league, weeks):
    """Each team's scoring average (pulled slightly toward the league's) and the weekly spread."""
    scores = {t: [s for s in t.scores[:weeks] if s] for t in league.teams}
    allpts = [s for v in scores.values() for s in v]
    avg = statistics.mean(allpts)
    mean = {t: (sum(v) + 3 * avg) / (len(v) + 3) for t, v in scores.items()}
    resid = [s - statistics.mean(v) for v in scores.values() if len(v) > 1 for s in v]
    sd = max(statistics.pstdev(resid) if len(resid) > 1 else 0, 15.0)
    recent = {t: statistics.mean(v[-3:]) if v else 0 for t, v in scores.items()}
    season = {t: statistics.mean(v) if v else 0 for t, v in scores.items()}
    return mean, sd, season, recent


def _win_prob(a, b, mean, sd):
    # Difference of two normals: P(a > b)
    from math import erf, sqrt
    z = (mean[a] - mean[b]) / (sd * sqrt(2))
    return 0.5 * (1 + erf(z / sqrt(2)))


def playoff_paths(league, simulations=10000):
    """
    Returns (round_name, rows) where rows are
    (team, seed, opponent or None, win_chance or None, next_label, title_odds), best odds first;
    or None when there are no playoffs in progress.
    """
    s = league.settings
    reg = s.reg_season_count
    n = getattr(s, 'playoff_team_count', 0) or 0
    length = getattr(s, 'playoff_matchup_period_length', 1) or 1
    week = league.current_week
    if n < 2 or week <= reg:
        return None
    seeds = {t.standing: t for t in league.teams if 1 <= getattr(t, 'standing', 0) <= n}
    if len(seeds) < n:
        return None
    size = 1
    while size < n:
        size *= 2
    slots = [seeds.get(x) for x in _bracket_order(size)]          # None = bye
    rounds_total = size.bit_length() - 1
    current_round = (week - reg - 1) // length                  # 0-based
    if current_round >= rounds_total:
        return None

    completed_weeks = week - 1
    mean, sd, season, recent = _strength(league, completed_weeks)

    def round_scores(r, team):
        start = reg + r * length
        return sum((team.scores[w] or 0) for w in range(start, start + length) if w < len(team.scores))

    # Play the finished rounds with real results.
    alive = slots
    for r in range(current_round):
        nxt = []
        for a, b in zip(alive[::2], alive[1::2]):
            if a is None or b is None:
                nxt.append(a or b)
            else:
                nxt.append(a if round_scores(r, a) >= round_scores(r, b) else b)
        alive = nxt

    # This round's pairings, and who each winner meets next.
    pairs = list(zip(alive[::2], alive[1::2]))
    info = {}
    for i, (a, b) in enumerate(pairs):
        partner = pairs[i ^ 1] if len(pairs) > 1 else None
        if partner is None:
            nxt = 'the title'
        else:
            pa, pb = partner
            if pa is None or pb is None:
                nxt = util.owner_name(pa or pb)
            else:
                nxt = f'{util.owner_name(pa)} or {util.owner_name(pb)}'
        for me, opp in ((a, b), (b, a)):
            if me is not None:
                info[me] = (opp, nxt)

    # Simulate the remaining rounds.
    rng = random.Random(f'{league.year}-{week}')
    titles = {t: 0 for t in info}
    for _ in range(simulations):
        field = alive
        while len(field) > 1:
            nxt = []
            for a, b in zip(field[::2], field[1::2]):
                if a is None or b is None:
                    nxt.append(a or b)
                else:
                    sa = sum(rng.gauss(mean[a], sd) for _ in range(length))
                    sb = sum(rng.gauss(mean[b], sd) for _ in range(length))
                    nxt.append(a if sa >= sb else b)
            field = nxt
        if field[0] is not None:
            titles[field[0]] += 1

    rows = []
    for team, (opp, nxt) in info.items():
        win = _win_prob(team, opp, mean, sd) if opp is not None else None
        rows.append((team, team.standing, opp, win, nxt, titles[team] / simulations))
    rows.sort(key=lambda r: (-r[5], r[1]))
    names = {1: 'Championship', 2: 'Semifinals', 3: 'Quarterfinals', 4: 'Round of 16'}
    return names.get(rounds_total - current_round, f'Round {current_round + 1}'), rows, season, recent


def get_playoff_schedule(league):
    """The Strength of Playoff Schedule post, or '' when the playoffs aren't on."""
    result = playoff_paths(league)
    if not result:
        return ''
    round_name, rows, season, recent = result
    lines = ['🏆 Strength of Playoff Schedule', f'{round_name} this week']
    for team, seed, opp, win, nxt, title in rows:
        name = util.owner_name(team)
        odds = '<1%' if 0 < title < 0.005 else f'{title:.0%}'
        lines.append('')
        if opp is None:
            lines.append(f'▶️ {name} ({seed}): BYE 😴')
        else:
            lines.append(f'▶️ {name} ({seed}) vs {util.owner_name(opp)} ({opp.standing})')
            lines.append(f'  • {win:.0%} chance to win')
            lines.append(f'  • Opponent avg {season[opp]:.1f} (last 3 wks {recent[opp]:.1f})')
        lines.append(f'  • Title odds {odds}')
        if nxt != 'the title':
            lines.append(f'  • Next: {nxt}')
    return '\n'.join(lines)
