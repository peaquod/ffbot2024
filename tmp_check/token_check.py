"""One-off: upload-only test of the GroupMe access token. Posts nothing to any chat."""
import os, sys
sys.path.insert(1, os.path.abspath('.'))
from gamedaybot.chat.groupme import GroupMe
token = os.environ.get('GROUPME_ACCESS_TOKEN')
with open('tmp_check/token.txt', 'w') as f:
    if not token:
        f.write('NO TOKEN SECRET FOUND\n')
    else:
        try:
            url = GroupMe('test').upload_picture('media/photos/paul.jpg', token)
            f.write(f'UPLOAD OK: {url.startswith("https://i.groupme.com/")}\n')
        except Exception as e:
            f.write(f'UPLOAD FAILED: {str(e)[:300]}\n')
