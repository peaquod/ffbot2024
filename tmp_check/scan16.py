"""Lists every missing starter in Week 16 with the bench and the result. Posts nothing."""
import os, sys, json
sys.path.insert(0, '.')
from espn_api.football import League
from gamedaybot.utils import util
import gamedaybot.espn.functionality as espn
lg = League(league_id=int(os.environ['LEAGUE_ID']), year=2026)
util.set_owner_names(lg)
out = []
for week in (15, 16):
    for m in lg.box_scores(week=week):
        if not m.away_team:
            continue
        for t, s, lu, o, os_ in ((m.home_team, m.home_score, m.home_lineup, m.away_team, m.away_score),
                                 (m.away_team, m.away_score, m.away_lineup, m.home_team, m.home_score)):
            starters = [p for p in lu if p.slot_position not in ('BE', 'IR')]
            zero = [p for p in starters if p.points <= 0]
            out.append({'week': week, 'team': util.owner_name(t), 'opp': util.owner_name(o), 'score': s, 'opp_score': os_,
                        'type': m.matchup_type, 'n_starters': len(starters),
                        'zero_starters': [(p.name, p.slot_position, p.points, p.projected_points, getattr(p, 'game_played', None),
                                           p.injuryStatus, getattr(p, 'on_bye_week', None)) for p in zero],
                        'bench': [(p.name, p.position, p.points, p.eligibleSlots) for p in lu if p.slot_position == 'BE']})
    out.append({'week': week, 'gacy': [(util.owner_name(w['team']), w['margin']) for w in espn.gacy_winners(lg, week)]})
json.dump(out, open('tmp_check/scan16.json', 'w'), default=str, indent=1)
print(lg.current_week, lg.scoringPeriodId)
