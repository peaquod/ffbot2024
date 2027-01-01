"""
League history: past seasons, the all-time record book, head-to-head series, random facts
and record alerts.

Past seasons never change, so they are saved once to data/league_history.json by the
"Build league history" workflow (python -m gamedaybot.espn.history --build). Any past
season missing from that file is loaded from ESPN when needed.

People are tracked by their ESPN account rather than team name, because team names change.
A past team belongs to whichever current team shares an owner with it (so Curry Tamale's
history includes seasons one of its owners played alone). Former members keep their own
history under their own name.
"""
import json
import os
import random
import sys

if os.environ.get("AWS_EXECUTION_ENV") is not None:
    import utils.util as util
    import espn.awards as awards
else:
    sys.path.insert(1, os.path.abspath('.'))
    import gamedaybot.utils.util as util
    import gamedaybot.espn.awards as awards

# Seasons shown with an asterisk, and the footnote explaining it.
ASTERISK_SEASONS = {
    2011: "2011 was the pre-modern version of the league. It doesn't really count, but it's in here anyway.",
}

HISTORY_FILE = os.environ.get('HISTORY_FILE') or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'data', 'league_history.json')


# ---------------------------------------------------------------- loading seasons

def season_from_league(league, weeks=None):
    """
    Converts an espn_api League into a plain season dict.

    weeks limits the games to the first N matchup periods (for the season in progress);
    by default every scored game, including playoffs, is kept.
    """
    reg_season = league.settings.reg_season_count
    teams, games, seen = [], [], set()
    for team in league.teams:
        teams.append({
            'id': team.team_id,
            'abbrev': team.team_abbrev,
            'name': getattr(team, 'team_name', ''),
            'owners': [{'id': o.get('id'), 'firstName': o.get('firstName'), 'lastName': o.get('lastName')}
                       for o in (getattr(team, 'owners', None) or [])],
            'wins': team.wins, 'losses': team.losses, 'ties': getattr(team, 'ties', 0),
            'points_for': getattr(team, 'points_for', 0),
            'standing': getattr(team, 'standing', 0),
            'final_standing': getattr(team, 'final_standing', 0) or 0,
        })
        for w, opponent in enumerate(team.schedule):
            if weeks is not None and w >= weeks:
                break
            if opponent is None or opponent is team or w >= len(team.scores):
                continue
            pair = (w, frozenset((team.team_id, opponent.team_id)))
            if pair in seen:
                continue
            seen.add(pair)
            score, opp_score = team.scores[w], opponent.scores[w]
            if score is None or opp_score is None or (not score and not opp_score):
                continue
            games.append({'week': w + 1, 'home': team.team_id, 'away': opponent.team_id,
                          'home_score': round(float(score), 2), 'away_score': round(float(opp_score), 2)})
    return {'year': league.year, 'reg_season_count': reg_season, 'teams': teams, 'games': games,
            'playoff_team_count': getattr(league.settings, 'playoff_team_count', None),
            'playoff_matchup_period_length': getattr(league.settings, 'playoff_matchup_period_length', 1) or 1}


def bracket_games(season):
    """
    The season's playoff-bracket games (no consolation games), oldest first.

    Starts with the playoff seeds and follows the bracket: a playoff game between two teams
    still alive is a bracket game, and its loser is out. Returns [] when the season's playoff
    size isn't known.
    """
    n = season.get('playoff_team_count')
    if n:
        return _follow_bracket(season, n)
    # Older saved seasons don't record the playoff size: use the size that gives a clean
    # single-elimination bracket (n - 1 games) ending with ESPN's champion.
    champ = {t['id'] for t in season['teams'] if t.get('final_standing') == 1}
    for n in (6, 4, 8, 2, 10, 12):
        games = _follow_bracket(season, n)
        if len(games) == n - 1 and games and _winner(games[-1]) in champ:
            return games
    return []


def _winner(g):
    return g['home'] if g['home_score'] >= g['away_score'] else g['away']


def _follow_bracket(season, n):
    alive = {t['id'] for t in season['teams'] if 1 <= (t.get('standing') or 0) <= n}
    out = []
    for g in sorted((g for g in season['games'] if g['week'] > season['reg_season_count']), key=lambda g: g['week']):
        if g['home'] in alive and g['away'] in alive:
            out.append(g)
            alive.discard(g['away'] if _winner(g) == g['home'] else g['home'])
    return out


def build_history(league_id, current_year, espn_s2=None, swid=None, log=print):
    """Loads every completed season before current_year from ESPN."""
    from espn_api.football import League
    kwargs = {'espn_s2': espn_s2, 'swid': swid} if espn_s2 and swid else {}
    current = League(league_id=league_id, year=current_year, **kwargs)
    seasons = []
    for year in sorted(current.previousSeasons):
        try:
            past = League(league_id=league_id, year=year, **kwargs)
            seasons.append(season_from_league(past))
            log(f'{year}: {len(seasons[-1]["teams"])} teams, {len(seasons[-1]["games"])} games')
        except Exception as e:  # some old seasons need cookies or are missing
            log(f'{year}: skipped ({e})')
    return {'league_id': int(league_id), 'seasons': seasons}


def load_saved_seasons(path=HISTORY_FILE):
    try:
        with open(path) as f:
            return json.load(f).get('seasons', [])
    except (OSError, ValueError):
        return []


def past_seasons(league, fetch_missing=True):
    """Every completed season before the league's current year, oldest first."""
    seasons = {s['year']: s for s in load_saved_seasons() if s['year'] < league.year}
    missing = [y for y in getattr(league, 'previousSeasons', []) if y not in seasons]
    if missing and fetch_missing and hasattr(league, 'espn_request'):
        from espn_api.football import League
        cookies = getattr(league.espn_request, 'cookies', None) or {}
        kwargs = {'espn_s2': cookies['espn_s2'], 'swid': cookies['SWID']} if cookies else {}
        for year in missing:
            try:
                seasons[year] = season_from_league(League(league_id=league.league_id, year=year, **kwargs))
            except Exception as e:
                print(f'Could not load {year}: {e}')
    return [seasons[y] for y in sorted(seasons)]


# ---------------------------------------------------------------- who is who

class Managers:
    """Maps teams in any season to a person (or co-owned team) and a display name."""

    def __init__(self, league):
        self.current = {}       # owner id -> current team key
        self.names = {}         # key -> display name
        for team in league.teams:
            key = f'cur:{team.team_id}'
            self.names[key] = util.owner_name(team)
            for o in getattr(team, 'owners', None) or []:
                if o.get('id'):
                    self.current[o['id']] = key

    def key(self, team_dict):
        ids = [o.get('id') for o in team_dict.get('owners', []) if o.get('id')]
        for i in ids:
            if i in self.current:
                return self.current[i]
        key = 'past:' + ','.join(sorted(ids)) if ids else f"abbr:{team_dict.get('abbrev')}"
        if key not in self.names:
            owner = (team_dict.get('owners') or [{}])[0]
            first = (owner.get('firstName') or '').strip().title()
            last = (owner.get('lastName') or '').strip().title()
            name = first or team_dict.get('abbrev') or 'Unknown'
            if name in self.names.values() and last:
                name = f'{first} {last[0]}'
            self.names[key] = name
        return key

    def name(self, key):
        return self.names.get(key, key)


# ---------------------------------------------------------------- the record book

class History:
    """All-time stats over past seasons plus the current season's completed weeks."""

    def __init__(self, league, seasons=None, current_weeks=None):
        self.league = league
        self.who = Managers(league)
        self.past = seasons if seasons is not None else past_seasons(league)
        if current_weeks is None:
            current_weeks = max(0, min(league.current_week - 1, league.settings.reg_season_count))
        self.current_weeks = current_weeks
        self.current = season_from_league(league, weeks=current_weeks) if current_weeks else None

        # Regular-season games, oldest first: (year, week, key_a, score_a, key_b, score_b)
        self.games = []
        for season in self.past + ([self.current] if self.current else []):
            if season is self.current:
                keys = {t['id']: f"cur:{t['id']}" for t in season['teams']}
            else:
                keys = {t['id']: self.who.key(t) for t in season['teams']}
            for g in sorted(season['games'], key=lambda g: g['week']):
                if g['week'] > season['reg_season_count']:
                    continue
                if g['home'] not in keys or g['away'] not in keys:
                    continue
                self.games.append((season['year'], g['week'], keys[g['home']], g['home_score'],
                                   keys[g['away']], g['away_score']))

        # Playoff-bracket games, oldest first: (year, week, key_a, score_a, key_b, score_b)
        self.playoff_games = []
        seasons = [(s, {t['id']: self.who.key(t) for t in s['teams']}) for s in self.past]
        done = league.current_week - 1
        if done > league.settings.reg_season_count and hasattr(league.teams[0], 'schedule'):
            cur = season_from_league(league, weeks=done)
            seasons.append((cur, {t['id']: f"cur:{t['id']}" for t in cur['teams']}))
        for season, keys in seasons:
            for g in bracket_games(season):
                if g['home'] in keys and g['away'] in keys:
                    self.playoff_games.append((season['year'], g['week'], keys[g['home']], g['home_score'],
                                               keys[g['away']], g['away_score']))

    @property
    def has_history(self):
        return bool(self.past)

    def name(self, key):
        return self.who.name(key)

    def team_key(self, team):
        return f'cur:{team.team_id}'

    # -- season results

    def champions(self):
        out = []
        for s in self.past:
            for t in s['teams']:
                if t['final_standing'] == 1:
                    out.append((s['year'], self.who.key(t)))
        return out

    def last_places(self):
        out = []
        for s in self.past:
            ranked = [t for t in s['teams'] if t['final_standing']]
            if ranked:
                worst = max(ranked, key=lambda t: t['final_standing'])
                out.append((s['year'], self.who.key(worst)))
        return out

    def true_clowns(self):
        """
        The worst regular-season team of each past season, ignoring playoff and consolation
        games: [(year, key, wins, losses, ties, points)]. Fewest points breaks ties.
        """
        out = []
        for s in self.past:
            keys = {t['id']: self.who.key(t) for t in s['teams']}
            rec = {k: [0, 0, 0, 0.0] for k in keys.values()}
            for g in s['games']:
                if g['week'] > s['reg_season_count'] or g['home'] not in keys or g['away'] not in keys:
                    continue
                for k, mine, theirs in ((keys[g['home']], g['home_score'], g['away_score']),
                                        (keys[g['away']], g['away_score'], g['home_score'])):
                    rec[k][0] += mine > theirs
                    rec[k][1] += mine < theirs
                    rec[k][2] += mine == theirs
                    rec[k][3] += mine
            played = {k: v for k, v in rec.items() if sum(v[:3])}
            if played:
                k, (w, l, t, pts) = min(played.items(), key=lambda kv: (_pct(*kv[1][:3]), kv[1][3]))
                out.append((s['year'], k, w, l, t, round(pts, 2)))
        return out

    def season_records(self):
        """[(year, key, wins, losses, ties, points)] for every past season."""
        out = []
        for s in self.past:
            for t in s['teams']:
                out.append((s['year'], self.who.key(t), t['wins'], t['losses'], t['ties'], t['points_for']))
        return out

    # -- all-time

    def all_time(self, games=None):
        """{key: [wins, losses, ties, points, games]} over regular-season games."""
        table = {}
        for _, _, a, sa, b, sb in (self.games if games is None else games):
            for k, s, o in ((a, sa, sb), (b, sb, sa)):
                row = table.setdefault(k, [0, 0, 0, 0.0, 0])
                row[0] += s > o
                row[1] += s < o
                row[2] += s == o
                row[3] += s
                row[4] += 1
        return table

    def head_to_head(self, key_a, key_b, games=None):
        """(wins for a, wins for b, ties) in the regular season."""
        wa = wb = ties = 0
        for _, _, a, sa, b, sb in (self.games if games is None else games):
            if {a, b} != {key_a, key_b}:
                continue
            score_a, score_b = (sa, sb) if a == key_a else (sb, sa)
            if score_a > score_b:
                wa += 1
            elif score_b > score_a:
                wb += 1
            else:
                ties += 1
        return wa, wb, ties

    def gacys(self):
        """{person key: [(year, week)]} for every Gacy on record."""
        out = {}
        for e in awards.entries('gacy'):
            owners = [{'id': i} for i in e.get('owner_ids') or []]
            key = self.who.key({'owners': owners, 'abbrev': e.get('name')}) if owners else None
            if key is None or (key.startswith('abbr:') and e.get('name')):
                key = next((k for k, n in self.who.names.items() if n == e.get('name')), key)
            out.setdefault(key, []).append((e['year'], e['week']))
        return out

    def playoff_record(self, key):
        """(wins, losses) in playoff-bracket games."""
        w = l = 0
        for _, _, a, sa, b, sb in self.playoff_games:
            if key in (a, b):
                mine, theirs = (sa, sb) if a == key else (sb, sa)
                w += mine >= theirs
                l += mine < theirs
        return w, l

    def playoff_meetings(self, key_a, key_b):
        """[(year, winner key)] for every playoff-bracket game between the two."""
        out = []
        for y, _, a, sa, b, sb in self.playoff_games:
            if {a, b} == {key_a, key_b}:
                out.append((y, a if sa >= sb else b))
        return out

    def team_scores(self, games=None):
        """[(score, key, opponent key, opponent score, year, week)] for every team-game."""
        out = []
        for y, w, a, sa, b, sb in (self.games if games is None else games):
            out.append((sa, a, b, sb, y, w))
            out.append((sb, b, a, sa, y, w))
        return out

    def streaks(self, games=None):
        """
        Longest win and losing streaks: ({key: (length, start, end)}, same for losses),
        plus each manager's streak going into the latest game ({key: (+n or -n)}).
        """
        best_w, best_l, run = {}, {}, {}
        for y, w, a, sa, b, sb in (self.games if games is None else games):
            for k, s, o in ((a, sa, sb), (b, sb, sa)):
                length, kind, start = run.get(k, (0, None, None))
                result = 'W' if s > o else 'L' if s < o else 'T'
                if result == kind:
                    length += 1
                else:
                    length, kind, start = 1, result, (y, w)
                run[k] = (length, kind, start)
                table = best_w if kind == 'W' else best_l if kind == 'L' else None
                if table is not None and length > table.get(k, (0,))[0]:
                    table[k] = (length, start, (y, w))
        current = {k: (n if kind == 'W' else -n if kind == 'L' else 0) for k, (n, kind, _) in run.items()}
        return best_w, best_l, current


def _record(w, l, t=0):
    return f'{w}-{l}' + (f'-{t}' if t else '')


def _pct(w, l, t=0):
    games = w + l + t
    return (w + 0.5 * t) / games if games else 0


def _y(year):
    """A season year, with an asterisk if it's in ASTERISK_SEASONS."""
    return f'{year}*' if year in ASTERISK_SEASONS else str(year)


def _years(years):
    return ', '.join(_y(y) for y in sorted(years))


def _footnote(text, short=False):
    """Adds the asterisk footnote(s) for any asterisked season mentioned in the text."""
    notes = [note for year, note in ASTERISK_SEASONS.items() if f'{year}*' in text]
    if not notes:
        return text
    if short:
        return text + ' (*' + ' '.join(notes) + ')'
    return text + '\n\n' + '\n'.join('*' + n for n in notes)


# ---------------------------------------------------------------- 1. History Report

def get_history_report(league, history=None):
    """
    The beginning-of-season History Report, as a list of GroupMe messages:
    champions and True Clowns, all-time standings, and the record book.
    Returns [] when the league has no completed past seasons.
    """
    h = history or History(league, current_weeks=0)
    if not h.has_history:
        return []
    first, last = h.past[0]['year'], h.past[-1]['year']
    span = _y(first) if first == last else f'{_y(first)}-{_y(last)}'

    champs = dict(h.champions())
    clowns = {y: k for y, k, *_ in h.true_clowns()}
    lines = [f'📜 LEAGUE HISTORY REPORT 📜', f'{len(h.past)} seasons ({span})', '',
             '🏆 Champion | 🤡 True Clown (worst reg. season)']
    for s in reversed(h.past):
        y = s['year']
        champ = h.name(champs[y]) if y in champs else '?'
        clown = h.name(clowns[y]) if y in clowns else '?'
        lines.append(f'{_y(y)}: 🏆 {champ} | 🤡 {clown}')
    titles, clown_counts = {}, {}
    for _, k in h.champions():
        titles[k] = titles.get(k, 0) + 1
    for k in clowns.values():
        clown_counts[k] = clown_counts.get(k, 0) + 1
    extra = []
    gacy_counts = {k: len(v) for k, v in h.gacys().items()}
    for label, counts in (('Most titles', titles), ('Most True Clown finishes', clown_counts)):
        if counts and max(counts.values()) > 1:
            most = max(counts.values())
            who = ', '.join(h.name(k) for k, n in counts.items() if n == most)
            extra.append(f'{label}: {who} ({most})')
    if gacy_counts:
        ranked = sorted(gacy_counts.items(), key=lambda kv: -kv[1])
        extra.append('🤡 Most Gacys earned: ' + ', '.join(f'{h.name(k)} ({n})' for k, n in ranked))
    if extra:
        lines += [''] + extra
    messages = [_footnote('\n'.join(lines))]

    table = h.all_time()
    rows = sorted(table.items(), key=lambda kv: (-_pct(*kv[1][:3]), -kv[1][3]))
    current_keys = {h.team_key(t) for t in league.teams}
    lines = ['📊 ALL-TIME STANDINGS', 'Regular season', '']
    for pos, (k, (w, l, t, pts, n)) in enumerate([r for r in rows if r[0] in current_keys], start=1):
        ring = (' ' + '🏆' * titles[k]) if titles.get(k) else ''
        if any(y in ASTERISK_SEASONS for y, champ in h.champions() if champ == k):
            ring += '*'
        lines.append(f'▶️ {pos}. {h.name(k)} · {_record(w, l, t)} ({_pct(w, l, t):.3f}){ring}')
    if any(line.endswith('*') for line in lines):
        lines += ['', '*Includes a ' + '/'.join(str(y) for y in ASTERISK_SEASONS) + ' title. '
                  + ' '.join(ASTERISK_SEASONS.values())]
    messages.append('\n'.join(lines))

    messages.append(record_book(h))
    return messages


def record_book(h):
    scores = h.team_scores()
    lines = ['📕 RECORD BOOK', 'Regular season']
    if scores:
        hi = max(scores)
        lo = min(scores)
        lines.append(f'Most points: {h.name(hi[1])} {hi[0]:.2f} (Wk {hi[5]}, {_y(hi[4])})')
        lines.append(f'Fewest points: {h.name(lo[1])} {lo[0]:.2f} (Wk {lo[5]}, {_y(lo[4])})')
        blow = max(scores, key=lambda r: r[0] - r[3])
        lines.append(f'Biggest blowout: {h.name(blow[1])} over {h.name(blow[2])} by {blow[0] - blow[3]:.2f} '
                     f'({_y(blow[4])})')
        close = min((r for r in scores if r[0] > r[3]), key=lambda r: r[0] - r[3], default=None)
        if close:
            lines.append(f'Closest game: {h.name(close[1])} over {h.name(close[2])} by {close[0] - close[3]:.2f} '
                         f'({_y(close[4])})')
    best_w, best_l, _ = h.streaks()
    if best_w:
        k, (n, start, end) = max(best_w.items(), key=lambda kv: kv[1][0])
        lines.append(f'Longest win streak: {h.name(k)} {n} games ({_span(start, end)})')
    if best_l:
        k, (n, start, end) = max(best_l.items(), key=lambda kv: kv[1][0])
        lines.append(f'Longest losing streak: {h.name(k)} {n} games ({_span(start, end)})')
    seasons = h.season_records()
    if seasons:
        best = max(seasons, key=lambda r: (_pct(r[2], r[3], r[4]), r[5]))
        worst = min(seasons, key=lambda r: (_pct(r[2], r[3], r[4]), r[5]))
        lines.append(f'Best season: {h.name(best[1])} {_record(*best[2:5])} ({_y(best[0])})')
        lines.append(f'Worst season: {h.name(worst[1])} {_record(*worst[2:5])} ({_y(worst[0])})')
    out = lines[:2]
    for line in lines[2:]:
        label, _, rest = line.partition(': ')
        out += ['', f'▶️ {label}', f'  • {rest}']
    return _footnote('\n'.join(out))


def _span(start, end):
    return _y(start[0]) if start[0] == end[0] else f'{_y(start[0])}-{_y(end[0])}'


# ---------------------------------------------------------------- 2. Thursday history

def random_facts(h):
    """A pool of one-line league history facts."""
    facts = []
    titles, last = {}, {}
    for y, k in h.champions():
        titles.setdefault(k, []).append(y)
    for y, k, *_ in h.true_clowns():
        last.setdefault(k, []).append(y)
    current_keys = {h.team_key(t) for t in h.league.teams}

    for k, years in titles.items():
        if len(years) > 1:
            facts.append(f'{h.name(k)} has won {len(years)} titles ({_years(years)}).')
        else:
            facts.append(f'{h.name(k)} won the {_y(years[0])} championship.')
    for k, years in last.items():
        if len(years) > 1:
            facts.append(f'{h.name(k)} has been the True Clown {len(years)} times, with the worst '
                         f'regular season in {_years(years)}. 🤡')
        else:
            facts.append(f'{h.name(k)} was the {_y(years[0])} True Clown, with the worst regular season. 🤡')
    droughts = [k for k in current_keys if k not in titles]
    if droughts and titles:
        facts.append(f'Still chasing a first title: {", ".join(sorted(h.name(k) for k in droughts))}.')

    scores = h.team_scores()
    if scores:
        hi, lo = max(scores), min(scores)
        facts.append(f'The highest score in league history is {hi[0]:.2f}, by {h.name(hi[1])} in Week {hi[5]}, {_y(hi[4])}.')
        facts.append(f'The lowest score in league history is {lo[0]:.2f}, by {h.name(lo[1])} in Week {lo[5]}, {_y(lo[4])}.')
        hi_loss = max((r for r in scores if r[0] < r[3]), default=None)
        if hi_loss:
            facts.append(f'Most points in a loss: {h.name(hi_loss[1])} scored {hi_loss[0]:.2f} and still lost to '
                         f'{h.name(hi_loss[2])} ({_y(hi_loss[4])}).')
        lo_win = min((r for r in scores if r[0] > r[3]), default=None)
        if lo_win:
            facts.append(f'Fewest points in a win: {h.name(lo_win[1])} won with just {lo_win[0]:.2f} '
                         f'against {h.name(lo_win[2])} ({_y(lo_win[4])}).')

    table = h.all_time()
    mine = {k: v for k, v in table.items() if k in current_keys and v[4] >= 10}
    if mine:
        best = max(mine.items(), key=lambda kv: _pct(*kv[1][:3]))
        worst = min(mine.items(), key=lambda kv: _pct(*kv[1][:3]))
        facts.append(f'{h.name(best[0])} has the best all-time record: {_record(*best[1][:3])}.')
        facts.append(f'{h.name(worst[0])} has the worst all-time record: {_record(*worst[1][:3])}.')
        most = max(mine.items(), key=lambda kv: kv[1][3])
        facts.append(f'{h.name(most[0])} has scored the most regular-season points ever: {most[1][3]:,.0f}.')

    best_w, best_l, _ = h.streaks()
    if best_w:
        k, (n, s, e) = max(best_w.items(), key=lambda kv: kv[1][0])
        facts.append(f'The longest win streak in league history is {n} games, by {h.name(k)} ({_span(s, e)}).')
    if best_l:
        k, (n, s, e) = max(best_l.items(), key=lambda kv: kv[1][0])
        facts.append(f'The longest losing streak in league history is {n} games, by {h.name(k)} ({_span(s, e)}).')

    seasons = h.season_records()
    if seasons:
        best = max(seasons, key=lambda r: (_pct(r[2], r[3], r[4]), r[5]))
        facts.append(f'Best regular season ever: {h.name(best[1])} went {_record(*best[2:5])} in {_y(best[0])}.')
        top_pts = max(seasons, key=lambda r: r[5])
        facts.append(f'Most points in a season: {h.name(top_pts[1])} with {top_pts[5]:,.1f} in {_y(top_pts[0])}.')

    # John Wayne Gacy Awards.
    for k, wins in h.gacys().items():
        if len(wins) > 1:
            facts.append(f'{h.name(k)} has earned {len(wins)} Gacys. Check the lineup!')
        else:
            y, w = wins[0]
            facts.append(f'{h.name(k)} earned a Gacy in Week {w}, {_y(y)}: a missing person cost them the game.')

    # Playoff facts.
    pr = {k: h.playoff_record(k) for k in current_keys}
    played = {k: v for k, v in pr.items() if sum(v)}
    if played:
        most = max(played.items(), key=lambda kv: kv[1][0])
        facts.append(f'{h.name(most[0])} has the most playoff wins in league history: {most[1][0]}.')
        never = sorted(h.name(k) for k, (w, l) in played.items() if w == 0)
        if never:
            facts.append(f'Still looking for a first playoff win: {", ".join(never)}.')

    # Lopsided rivalries among current teams.
    current = [h.team_key(t) for t in h.league.teams]
    for i, a in enumerate(current):
        for b in current[i + 1:]:
            wa, wb, t = h.head_to_head(a, b)
            if wa + wb + t >= 4 and min(wa, wb) == 0:
                win, lose, n = (a, b, wa) if wa else (b, a, wb)
                facts.append(f'{h.name(lose)} has never beaten {h.name(win)} ({n} games).')
    return facts


def playoff_facts(h, matchups):
    """
    Facts for the playoffs, only about teams still alive: ([facts about this week's matchups],
    [facts about the teams in them]). Matchup facts use every meeting, regular season and playoffs.
    """
    games = [(y, w, a, sa, b, sb, False) for y, w, a, sa, b, sb in h.games] + \
            [(y, w, a, sa, b, sb, True) for y, w, a, sa, b, sb in h.playoff_games]
    when = lambda y, w, po: f"{'playoffs, ' if po else ''}Week {w}, {_y(y)}"
    matchup, team, alive = [], [], []
    for m in matchups:
        if not m.away_team:
            alive.append(h.team_key(m.home_team))
            continue
        ka, kb = h.team_key(m.home_team), h.team_key(m.away_team)
        alive += [ka, kb]
        na, nb = h.name(ka), h.name(kb)
        met = sorted((g for g in games if {g[2], g[4]} == {ka, kb}), key=lambda g: (g[0], g[1]))
        if not met:
            matchup.append(f'{na} and {nb} have never played each other. This is their first meeting ever.')
            continue

        def result(g):
            y, w, a, sa, b, sb, po = g
            return (a, sa, b, sb) if sa >= sb else (b, sb, a, sa)
        win, ws, lose, ls = result(met[-1])
        matchup.append(f'The last time {na} and {nb} met, {h.name(win)} won {ws:.2f} - {ls:.2f} '
                       f'({when(met[-1][0], met[-1][1], met[-1][6])}).')
        big = max(met, key=lambda g: abs(g[3] - g[5]))
        win, ws, lose, ls = result(big)
        matchup.append(f'Biggest blowout between {na} and {nb}: {h.name(win)} won {ws:.2f} - {ls:.2f}, '
                       f'by {ws - ls:.2f} ({when(big[0], big[1], big[6])}).')
        decided = [g for g in met if g[3] != g[5]]
        tie = next((g for g in met if g[3] == g[5]), None)
        if tie:
            matchup.append(f'{na} and {nb} once played to a tie, {tie[3]:.2f} - {tie[5]:.2f} '
                           f'({when(tie[0], tie[1], tie[6])}).')
        if len(met) >= 2 and decided:
            close = min(decided, key=lambda g: abs(g[3] - g[5]))
            matchup.append(f'The closest {na} vs {nb} game ever was decided by {abs(close[3] - close[5]):.2f} points '
                           f'({when(close[0], close[1], close[6])}).')
            high = max(met, key=lambda g: g[3] + g[5])
            matchup.append(f'The highest-scoring {na} vs {nb} game: {high[3] + high[5]:.2f} combined points '
                           f'({when(high[0], high[1], high[6])}).')
            streak_winner, n = result(met[-1])[0], 0
            for g in reversed(met):
                if result(g)[0] != streak_winner or g[3] == g[5]:
                    break
                n += 1
            if n >= 2:
                other = kb if streak_winner == ka else ka
                matchup.append(f'{h.name(streak_winner)} has won the last {n} meetings against {h.name(other)}.')

    titles = {}
    for y, k in h.champions():
        titles.setdefault(k, []).append(y)
    scores = h.team_scores()
    best_w = h.streaks()[0]
    seasons = h.season_records()
    gacys = h.gacys()
    for k in dict.fromkeys(alive):
        n = h.name(k)
        if titles.get(k):
            yrs = titles[k]
            team.append(f'{n} has won {len(yrs)} title{"s" if len(yrs) > 1 else ""} ({_years(yrs)}) '
                        f'and is one win from {"another" if yrs else "a first"}.' if len(matchups) == 1 else
                        f'{n} has won {len(yrs)} title{"s" if len(yrs) > 1 else ""} ({_years(yrs)}).')
        else:
            team.append(f'{n} is still chasing a first title' + (' and is one win away.' if len(matchups) == 1 else '.'))
        mine = [r for r in scores if r[1] == k]
        if mine:
            top = max(mine)
            team.append(f"{n}'s best score ever: {top[0]:.2f} (Week {top[5]}, {_y(top[4])}).")
        mine = [r for r in seasons if r[1] == k]
        if mine:
            best = max(mine, key=lambda r: (_pct(r[2], r[3], r[4]), r[5]))
            team.append(f"{n}'s best regular season: {_record(*best[2:5])} in {_y(best[0])}.")
        if k in best_w and best_w[k][0] >= 4:
            c, st, en = best_w[k]
            team.append(f"{n}'s longest win streak: {c} games ({_span(st, en)}).")
        if gacys.get(k):
            team.append(f'{n} has earned {len(gacys[k])} Gacy{"s" if len(gacys[k]) > 1 else ""}.')
    return matchup, team


def pick_playoff_fact(h, matchups, seed):
    """A fact about this week's playoff matchups, or failing that about a team still alive."""
    matchup, team = playoff_facts(h, matchups)
    pool = matchup or team
    return _footnote(random.Random(seed).choice(pool), short=True) if pool else ''


def pick_fact(h, seed):
    facts = random_facts(h)
    return _footnote(random.Random(seed).choice(facts), short=True) if facts else ''


def get_matchup_history(league, week=None, history=None):
    """
    The Thursday add-on: the all-time series for each of this week's matchups and one
    random league fact. Returns '' when there are no past seasons.
    """
    h = history or History(league)
    if not h.has_history:
        return ''
    week = week or league.current_week
    box = league.box_scores(week=week)
    if any(getattr(m, 'is_playoff', False) for m in box):
        bracket = [m for m in box if getattr(m, 'matchup_type', '') == 'WINNERS_BRACKET']
        text = _playoff_history(league, h, bracket)
        fact = pick_playoff_fact(h, bracket, f'{league.year}-{week}')
        return _footnote(text + (f'\n\n🎲 Did you know?\n  • {fact}' if fact else ''))
    lines = ['📜 ALL-TIME SERIES']
    for m in box:
        if not m.away_team:
            continue
        a, b = h.team_key(m.home_team), h.team_key(m.away_team)
        wa, wb, t = h.head_to_head(a, b)
        na, nb = util.owner_name(m.home_team), util.owner_name(m.away_team)
        if wa + wb + t == 0:
            series = 'first meeting'
        elif wa == wb:
            series = f'tied {_record(wa, wb, t)}'
        elif wa > wb:
            series = f'{na} leads {_record(wa, wb, t)}'
        else:
            series = f'{nb} leads {_record(wb, wa, t)}'
        lines += ['', f'▶️ {na} vs {nb}', f'  • {series[0].upper() + series[1:]}']
    fact = pick_fact(h, f'{league.year}-{week}')
    if fact:
        lines += ['', '🎲 Did you know?', f'  • {fact}']
    return '\n'.join(lines)


def _playoff_history(league, h, matchups):
    """Playoff head-to-head, regular-season series and playoff records for this round's games."""
    titles = {}
    for _, k in h.champions():
        titles[k] = titles.get(k, 0) + 1

    def rec(team):
        k = h.team_key(team)
        w, l = h.playoff_record(k)
        rings = ' ' + '🏆' * titles[k] if titles.get(k) else ''
        return f'{util.owner_name(team)} {w}-{l}{rings}' if w + l else f'{util.owner_name(team)} (no playoff games yet)'

    lines = ['📜 PLAYOFF HISTORY']
    byes = []
    for m in matchups:
        if not m.away_team:
            byes.append(m.home_team)
            continue
        a, b = m.home_team, m.away_team
        ka, kb = h.team_key(a), h.team_key(b)
        na, nb = util.owner_name(a), util.owner_name(b)
        lines += ['', f'▶️ {na} ({a.standing}) vs {nb} ({b.standing})']
        meetings = h.playoff_meetings(ka, kb)
        if meetings:
            wa = sum(1 for _, k in meetings if k == ka)
            wb = len(meetings) - wa
            years = _years(y for y, _ in meetings)
            if wa == wb:
                lines.append(f'  • Playoffs: tied {wa}-{wb} ({years})')
            else:
                lead, lw, ll = (na, wa, wb) if wa > wb else (nb, wb, wa)
                lines.append(f'  • Playoffs: {lead} leads {lw}-{ll} ({years})')
        else:
            lines.append('  • Playoffs: first playoff meeting')
        ra, rb, rt = h.head_to_head(ka, kb)
        if ra + rb + rt:
            if ra == rb:
                lines.append(f'  • Reg. season: tied {_record(ra, rb, rt)}')
            else:
                lead, lw, ll = (na, ra, rb) if ra > rb else (nb, rb, ra)
                lines.append(f'  • Reg. season: {lead} leads {_record(lw, ll, rt)}')
        lines.append(f'  • Playoff records: {rec(a)} · {rec(b)}')
    if byes:
        lines.append('')
        for t in sorted(byes, key=lambda t: t.standing):
            w, l = h.playoff_record(h.team_key(t))
            k = h.team_key(t)
            rings = ' ' + '🏆' * titles[k] if titles.get(k) else ''
            tail = f'playoff record {w}-{l}{rings}' if w + l else 'no playoff games yet'
            lines.append(f'▶️ {util.owner_name(t)} ({t.standing}): BYE 😴 · {tail}')
    return '\n'.join(lines)


# ---------------------------------------------------------------- 3. Record alerts

def get_record_alerts(league, week=None, history=None):
    """
    League records set or tied in the given week (default: the week just finished).
    Returns '' when nothing notable happened or there are no past seasons.
    """
    week = week or league.current_week - 1
    if week < 1 or week > league.settings.reg_season_count:
        return ''
    h = history or History(league, current_weeks=week)
    if not h.has_history:
        return ''
    before = [g for g in h.games if not (g[0] == league.year and g[1] >= week)]
    this_week = [g for g in h.games if g[0] == league.year and g[1] == week]
    if not before or not this_week:
        return ''
    old, new = h.team_scores(before), h.team_scores(this_week)

    alerts = []

    def check(label, value, previous, higher_is_record, fmt, who):
        if higher_is_record:
            beaten, tied = value > previous, value == previous
        else:
            beaten, tied = value < previous, value == previous
        if beaten:
            alerts.append(f'{label}\n  • {who} · {fmt(value)}\n  • Old record: {fmt(previous)}')
        elif tied:
            alerts.append(f'{label} (tied)\n  • {who} · {fmt(value)}')

    pts = lambda v: f'{v:.2f}'
    hi, old_hi = max(new), max(old)
    check('👑 Highest score ever', hi[0], old_hi[0], True, pts, h.name(hi[1]))
    lo, old_lo = min(new), min(old)
    check('💩 Lowest score ever', lo[0], old_lo[0], False, pts, h.name(lo[1]))
    margin = lambda r: r[0] - r[3]
    blow, old_blow = max(new, key=margin), max(old, key=margin)
    check('😱 Biggest blowout ever', margin(blow), margin(old_blow), True,
          lambda v: f'by {v:.2f}', f'{h.name(blow[1])} over {h.name(blow[2])}')
    wins_new = [r for r in new if r[0] > r[3]]
    wins_old = [r for r in old if r[0] > r[3]]
    if wins_new and wins_old:
        close, old_close = min(wins_new, key=margin), min(wins_old, key=margin)
        check('😅 Closest game ever', margin(close), margin(old_close), False,
              lambda v: f'by {v:.2f}', f'{h.name(close[1])} over {h.name(close[2])}')
    loss_new = [r for r in new if r[0] < r[3]]
    loss_old = [r for r in old if r[0] < r[3]]
    if loss_new and loss_old:
        hl, old_hl = max(loss_new), max(loss_old)
        check('😡 Most points in a loss ever', hl[0], old_hl[0], True, pts, h.name(hl[1]))

    best_w_old, best_l_old, _ = h.streaks(before)
    _, _, now = h.streaks(before + this_week)
    record_w = max((v[0] for v in best_w_old.values()), default=0)
    record_l = max((v[0] for v in best_l_old.values()), default=0)
    for k, n in now.items():
        if not any(k in (g[2], g[4]) for g in this_week):
            continue
        if n > 0 and n >= record_w and n > 2:
            alerts.append(f'🔥 Longest win streak\n  • {h.name(k)} has won {n} straight\n'
                          f'  • {"A new" if n > record_w else "Ties the"} league record')
        if n < 0 and -n >= record_l and -n > 2:
            alerts.append(f'🧊 Longest losing streak\n  • {h.name(k)} has lost {-n} straight\n'
                          f'  • {"A new" if -n > record_l else "Ties the"} league record')

    if not alerts:
        return ''
    return '\n\n'.join(['🚨 RECORD ALERT 🚨'] + alerts)


# ---------------------------------------------------------------- command line

def main(argv):
    if len(argv) == 3 and argv[1] == '--build':
        for key in [k for k, v in os.environ.items() if v.strip() == '']:
            del os.environ[key]
        from gamedaybot.espn.env_vars import get_env_vars
        data = get_env_vars()
        swid, s2 = data.get('swid'), data.get('espn_s2')
        cookies = (s2, swid) if swid != '{1}' and s2 != '1' else (None, None)
        result = build_history(data['league_id'], data['year'], espn_s2=cookies[0], swid=cookies[1])
        os.makedirs(os.path.dirname(os.path.abspath(argv[2])), exist_ok=True)
        with open(argv[2], 'w') as f:
            json.dump(result, f, indent=1, sort_keys=True)
            f.write('\n')
        print(f'Saved {len(result["seasons"])} seasons to {argv[2]}')
        return
    print('Usage: python -m gamedaybot.espn.history --build data/league_history.json')
    sys.exit(2)


if __name__ == '__main__':
    main(sys.argv)
