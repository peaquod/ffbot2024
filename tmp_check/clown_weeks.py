"""One-off: the clown's week-by-week games with player detail, for the video (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
from espn_api.football import League
from gamedaybot.utils import util
import gamedaybot.espn.lowlights as lowlights

league = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(league)
games = lowlights.season_games(league)
team = lowlights.clown(league, games)[0]
weeks = []
for week in range(1, league.settings.reg_season_count + 1):
    for m in league.box_scores(week=week):
        if team not in (m.home_team, m.away_team) or not m.away_team:
            continue
        mine_home = m.home_team is team or m.home_team.team_id == team.team_id
        mine, theirs = (m.home_lineup, m.away_lineup) if mine_home else (m.away_lineup, m.home_lineup)
        opp = m.away_team if mine_home else m.home_team
        def starters(lu):
            return sorted([{'name': p.name, 'pos': p.position, 'pts': p.points, 'proj': p.projected_points}
                           for p in lu if p.slot_position not in ('BE', 'IR')], key=lambda x: -x['pts'])
        bench = sorted([{'name': p.name, 'pos': p.position, 'pts': p.points} for p in mine if p.slot_position == 'BE'],
                       key=lambda x: -x['pts'])
        g = next(x for x in games if x['week'] == week and x['team'].team_id == team.team_id)
        weeks.append({'week': week, 'opp': util.owner_name(opp), 'score': g['score'], 'opp_score': g['opp_score'],
                      'best': g['best'], 'projected': g['projected'],
                      'starters': starters(mine), 'bench': bench[:3], 'opp_starters': starters(theirs)[:3]})
with open('tmp_check/clown_weeks.json', 'w') as f:
    json.dump({'clown': util.owner_name(team), 'weeks': weeks}, f, indent=1, ensure_ascii=False)
print('saved', len(weeks), 'weeks for', util.owner_name(team))
