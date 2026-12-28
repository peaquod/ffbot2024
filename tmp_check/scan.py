"""One-off: list every missing starter this season, win or lose (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
from espn_api.football import League
from gamedaybot.utils import util
import gamedaybot.espn.functionality as espn
lg = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(lg)
rows = []
for w in range(1, lg.current_week):
    box = espn._real_games(lg.box_scores(week=w))
    slots = max(([x.slot_position for x in lu if x.slot_position not in ('BE', 'IR')]
                 for m in box for lu in (m.home_lineup, m.away_lineup)), key=len)
    for m in box:
        for team, sc, lu, opp, osc in ((m.home_team, m.home_score, m.home_lineup, m.away_team, m.away_score),
                                       (m.away_team, m.away_score, m.away_lineup, m.home_team, m.home_score)):
            found, gain = espn.missing_person(lu, slots)
            if found:
                rows.append({'week': w, 'team': util.owner_name(team), 'score': sc, 'opp_score': osc, 'gain': gain,
                             'missing': [(s, x.name if x else 'EMPTY', b.name if b else None, b.points if b else 0) for s, x, b in found]})
json.dump(rows, open('tmp_check/scan.json', 'w'), indent=1, ensure_ascii=False)
