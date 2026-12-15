"""One-off preview of the Clownies on the real season (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
from espn_api.football import League
from gamedaybot.utils import util
import gamedaybot.espn.lowlights as lowlights

league = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(league)
games = lowlights.season_games(league)
msgs = lowlights.get_clownies(league, games=games)
rows = [{'week': g['week'], 'team': util.owner_name(g['team']), 'opp': util.owner_name(g['opp']),
         'score': g['score'], 'opp_score': g['opp_score'], 'best': g['best'],
         'projected': g['projected'], 'zeros': g['zeros']} for g in games]
with open('tmp_check/clownies.json', 'w') as f:
    json.dump({'current_week': league.current_week, 'reg_season_count': league.settings.reg_season_count,
               'messages': msgs, 'games': rows,
               'standings': [(util.owner_name(t), t.wins, t.losses, t.ties, t.points_for) for t in league.standings()]},
              f, indent=1, ensure_ascii=False)
print('\n\n'.join(msgs))
