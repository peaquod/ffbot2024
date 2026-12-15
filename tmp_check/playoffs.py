"""One-off: dump this week's playoff bracket layout (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
from espn_api.football import League
from gamedaybot.utils import util
lg = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(lg)
s = lg.settings
out = {'current_week': lg.current_week, 'scoringPeriodId': lg.scoringPeriodId, 'reg_season_count': s.reg_season_count,
       'playoff_team_count': getattr(s, 'playoff_team_count', None),
       'playoff_matchup_period_length': getattr(s, 'playoff_matchup_period_length', None),
       'playoff_seed_tie_rule': getattr(s, 'playoff_seed_tie_rule', None),
       'matchup_periods': {k: v for k, v in s.matchup_periods.items() if int(k) >= 14},
       'standings': [(util.owner_name(t), t.standing, getattr(t, 'playoff_pct', None)) for t in lg.standings()],
       'weeks': {}}
for wk in (lg.current_week, lg.current_week + 1):
    try:
        out['weeks'][wk] = [{'home': util.owner_name(m.home_team) if m.home_team else None,
                             'away': util.owner_name(m.away_team) if m.away_team else None,
                             'is_playoff': getattr(m, 'is_playoff', None), 'type': getattr(m, 'matchup_type', None)}
                            for m in lg.box_scores(week=wk)]
    except Exception as e:
        out['weeks'][wk] = str(e)
json.dump(out, open('tmp_check/playoffs.json', 'w'), indent=1)
