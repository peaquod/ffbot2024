"""One-off: rebuild league history with playoff settings (posts nothing)."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
import gamedaybot.espn.history as history
data = history.build_history(int(os.environ['LEAGUE_ID']), 2026)
json.dump(data, open('tmp_check/league_history.json', 'w'), indent=1, sort_keys=True)
