"""One-off: find every Missing Person case this season (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
from espn_api.football import League
from gamedaybot.utils import util
import gamedaybot.espn.functionality as espn
lg = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(lg)
out = {'current_week': lg.current_week, 'scoringPeriodId': lg.scoringPeriodId, 'weeks': {}}
for w in range(1, min(lg.current_week, 17) + 1):
    try:
        out['weeks'][w] = espn.get_missing_person_trophy(lg, w)
    except Exception as e:
        out['weeks'][w] = f'ERROR {e}'
json.dump(out, open('tmp_check/scan.json', 'w'), indent=1, ensure_ascii=False)
