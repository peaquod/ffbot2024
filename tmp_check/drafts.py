"""Dumps 2022-2026 drafts, ESPN preseason ranks/ADP, season points and weekly lineups. Posts nothing."""
import json, os, traceback
from espn_api.football import League

LID = int(os.environ['LEAGUE_ID'])
out = {}
for year in range(2022, 2027):
    try:
        s2, swid = os.environ.get('ESPN_S2', '').strip(), os.environ.get('SWID', '').strip()
        lg = League(league_id=LID, year=year, espn_s2=s2, swid=swid) if s2 and swid else League(league_id=LID, year=year)
        print(year, 'league ok; cookies', bool(s2 and swid))
        y = {'teams': {}, 'draft': [], 'players': {}, 'weeks': {}, 'settings': {}}
        y['settings'] = {'reg_season_count': lg.settings.reg_season_count, 'team_count': len(lg.teams),
                         'scoring': [(s.get('statId'), s.get('points')) for s in
                                     (getattr(lg.settings, 'scoring_format', None) or [])][:60]}
        counters = {}
        try:
            raw_teams = lg.espn_request.league_get(params={'view': 'mTeam'})
            counters = {t['id']: t.get('transactionCounter', {}) for t in raw_teams.get('teams', [])}
            raw_set = lg.espn_request.league_get(params={'view': 'mSettings'})
            y['settings']['raw_scoring'] = raw_set.get('settings', {}).get('scoringSettings', {}).get('scoringItems', [])
        except Exception as e:
            print(year, 'team/settings views failed:', e)
        for t in lg.teams:
            y['teams'][t.team_id] = {'owners': t.owners, 'wins': t.wins, 'losses': t.losses, 'ties': t.ties,
                                     'points_for': t.points_for, 'standing': t.standing,
                                     'final_standing': getattr(t, 'final_standing', 0),
                                     'counter': counters.get(t.team_id, {}),
                                     'roster': [(p.name, p.playerId, p.position, getattr(p, 'acquisitionType', None))
                                                for p in t.roster]}
        n = len(lg.teams)
        for p in lg.draft:
            y['draft'].append({'team': p.team.team_id if p.team else None, 'playerId': p.playerId, 'name': p.playerName,
                               'round': p.round_num, 'pick': p.round_pick, 'overall': (p.round_num - 1) * n + p.round_pick,
                               'keeper': p.keeper_status})
        ids = [p['playerId'] for p in y['draft']]
        filt = {'players': {'filterIds': {'value': ids}, 'limit': len(ids) + 10}}
        data = {'players': []}
        for chunk in range(0, len(ids), 40):
            try:
                part = lg.espn_request.get_player_card(ids[chunk:chunk + 40], lg.finalScoringPeriod)
                data['players'].extend(part.get('players', []))
            except Exception as e:
                print(year, 'player card failed', e)
        if data['players']:
            first = data['players'][0]
            y['sample_keys'] = {'top': list(first), 'player': list(first.get('player', {}))}
            print(year, 'player cards', len(data['players']), y['sample_keys'])
        for pp in data.get('players', []):
            pl = pp.get('player', pp)
            pid = pl.get('id')
            total = None
            for st in pl.get('stats', []):
                if st.get('seasonId') == year and st.get('statSourceId') == 0 and st.get('statSplitTypeId') == 0:
                    total = st.get('appliedTotal')
            proj = None
            for st in pl.get('stats', []):
                if st.get('seasonId') == year and st.get('statSourceId') == 1 and st.get('statSplitTypeId') == 0:
                    proj = st.get('appliedTotal')
            y['players'][pid] = {'name': pl.get('fullName'), 'pos': pl.get('defaultPositionId'),
                                 'ranks': pl.get('draftRanksByRankType') or pp.get('draftRanksByRankType'),
                                 'adp': (pl.get('ownership') or pp.get('ownership') or {}).get('averageDraftPosition'),
                                 'rating': pp.get('ratings'),
                                 'total': total, 'proj': proj}
        print(year, 'weeks...')
        for w in range(1, lg.settings.reg_season_count + 1):
            games = []
            for m in lg.box_scores(week=w):
                if not m.away_team:
                    continue
                for t, s, lu in ((m.home_team, m.home_score, m.home_lineup), (m.away_team, m.away_score, m.away_lineup)):
                    games.append({'team': t.team_id, 'score': s,
                                  'lineup': [(p.playerId, p.name, p.slot_position, p.position, p.points,
                                              p.eligibleSlots) for p in lu]})
            y['weeks'][w] = games
        out[year] = y
        print(year, 'picks', len(y['draft']), 'players', len(y['players']))
    except Exception as e:
        traceback.print_exc()
        out[year] = {'error': str(e)}
json.dump(out, open('tmp_check/drafts.json', 'w'), default=str)
