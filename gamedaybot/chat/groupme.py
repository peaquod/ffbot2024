import requests
import json
import logging

logger = logging.getLogger(__name__)


class GroupMeException(Exception):
    pass


class GroupMe(object):
    """
    Creates a GroupMe bot to send messages to a specified chatroom.

    Parameters:
    bot_id (str): The unique bot ID for the GroupMe chatroom.

    Attributes:
    bot_id (str): The unique bot ID for the GroupMe chatroom.
    """

    def __init__(self, bot_id):
        self.bot_id = bot_id

    def __repr__(self):
        return "GroupMeBot(%s)" % self.bot_id

    def send_message(self, text):
        """
        Sends a message to the specified GroupMe chatroom.

        Parameters:
        text (str): The message to be sent to the chatroom. Limit 1000 characters.

        Returns:
        r (requests.Response): The response from the GroupMe API.
        """
        template = {
            "bot_id": self.bot_id,
            "text": text,
            "attachments": []
        }

        headers = {'content-type': 'application/json'}

        if self.bot_id not in (1, "1", ''):
            r = requests.post("https://api.groupme.com/v3/bots/post",
                              data=json.dumps(template), headers=headers)
            if r.status_code != 202:
                logger.error(r.content)
                raise GroupMeException(r.content)

            return r

    def upload_picture(self, path, access_token):
        """
        Uploads an image to GroupMe's image service and returns its URL.
        Bots can only attach images hosted there, and uploading needs a personal
        access token (from dev.groupme.com).
        """
        with open(path, 'rb') as f:
            r = requests.post("https://image.groupme.com/pictures", data=f.read(),
                              headers={'X-Access-Token': access_token, 'Content-Type': 'image/jpeg'})
        if r.status_code not in (200, 201):
            raise GroupMeException(r.content)
        return r.json()['payload']['url']

    def send_picture(self, text, picture_url):
        """Sends a message with an image (a GroupMe image service URL) attached."""
        template = {"bot_id": self.bot_id, "text": text, "picture_url": picture_url}
        if self.bot_id not in (1, "1", ''):
            r = requests.post("https://api.groupme.com/v3/bots/post", data=json.dumps(template),
                              headers={'content-type': 'application/json'})
            if r.status_code != 202:
                logger.error(r.content)
                raise GroupMeException(r.content)
            return r
