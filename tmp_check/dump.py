"""Dumps the whole season (all weeks so far) to JSON. Posts nothing."""
import json, os
from espn_api.football import League

lg = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
def pl(p):
    return {k: getattr(p, k, None) for k in ('name', 'playerId', 'position', 'slot_position', 'points',
            'projected_points', 'eligibleSlots', 'game_played', 'injuryStatus', 'on_bye_week', 'proTeam')}
def team(t):
    return {'team_id': t.team_id, 'team_abbrev': t.team_abbrev, 'team_name': t.team_name, 'owners': t.owners,
            'standing': t.standing, 'final_standing': getattr(t, 'final_standing', 0), 'wins': t.wins,
            'losses': t.losses, 'ties': t.ties, 'points_for': t.points_for, 'points_against': t.points_against,
            'logo_url': getattr(t, 'logo_url', None)}
out = {'year': lg.year, 'current_week': lg.current_week, 'scoringPeriodId': lg.scoringPeriodId,
       'reg_season_count': lg.settings.reg_season_count, 'matchup_periods': lg.settings.matchup_periods,
       'playoff_team_count': lg.settings.playoff_team_count, 'teams': [team(t) for t in lg.teams], 'weeks': {}}
for w in range(1, lg.current_week + 1):
    games = []
    for m in lg.box_scores(week=w):
        games.append({'home': m.home_team.team_id, 'away': m.away_team.team_id if m.away_team else None,
                      'home_score': m.home_score, 'away_score': m.away_score,
                      'home_projected': m.home_projected, 'away_projected': m.away_projected,
                      'is_playoff': m.is_playoff, 'matchup_type': m.matchup_type,
                      'home_lineup': [pl(p) for p in m.home_lineup], 'away_lineup': [pl(p) for p in (m.away_lineup or [])]})
    out['weeks'][w] = games
json.dump(out, open('tmp_check/season.json', 'w'), default=str)
print('weeks', list(out['weeks']), 'current', lg.current_week, lg.scoringPeriodId)
