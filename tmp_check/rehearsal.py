"""One-off dress rehearsal of tonight's 6:30 posts against live ESPN data. Sends NOTHING:
GroupMe, Slack and Discord are replaced with a recorder."""
import json, os, sys
sys.path.insert(1, os.path.abspath('.'))
import gamedaybot.espn.espn_bot as bot
sent = []
bot.GroupMe.send_message = lambda self, t: sent.append({'text': t})
bot.GroupMe.upload_picture = lambda self, path, token: f'(would upload {os.path.basename(path)})'
bot.GroupMe.send_picture = lambda self, t, url: sent.append({'text': t, 'picture': url})
bot.Slack.send_message = lambda self, t: None
bot.Discord.send_message = lambda self, t: None
os.environ['GROUPME_ACCESS_TOKEN'] = 'rehearsal'
for f in ['get_power_rankings', 'get_strength_of_schedule', 'get_clown_watch']:
    sent.append({'function': f})
    bot.espn_bot(f)
json.dump(sent, open('tmp_check/rehearsal.json', 'w'), indent=1, ensure_ascii=False)
