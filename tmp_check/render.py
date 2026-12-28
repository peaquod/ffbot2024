"""Rehearsal: renders the champion video on GitHub's machine with a stand-in champion. Posts nothing."""
import json, sys, time
sys.path.insert(0, '.')
from gamedaybot.espn import champion_video as cv
data = json.load(open('tmp_check/vdata.json'))
data['stats'] = [(e, t.replace(' points as a starter', ' pts')) for e, t in data['stats']]
t = time.time()
print(cv.render(data, 'tmp_check/champion_rehearsal.mp4'), round(time.time() - t), 's')
