import os
if os.environ.get("AWS_EXECUTION_ENV") is not None:
    # For use in lambda function
    import utils.util as util
    import espn.history as history
    import espn.lowlights as lowlights
    import espn.playoffs as playoffs
    import espn.champion as champion
    from chat.groupme import GroupMe
    from chat.slack import Slack
    from chat.discord import Discord
else:
    # For local use
    import sys
    sys.path.insert(1, os.path.abspath('.'))
    import gamedaybot.utils.util as util
    from gamedaybot.chat.groupme import GroupMe
    from gamedaybot.chat.slack import Slack
    from gamedaybot.chat.discord import Discord
    from gamedaybot.espn.env_vars import get_env_vars
    import gamedaybot.espn.functionality as espn
    import gamedaybot.espn.season_recap as recap
    import gamedaybot.espn.history as history
    import gamedaybot.espn.lowlights as lowlights
    import gamedaybot.espn.playoffs as playoffs
    import gamedaybot.espn.champion as champion


from espn_api.football import League
import json
import logging

logger = logging.getLogger(__name__)
# logger.setLevel(logging.INFO)
logger.setLevel(logging.DEBUG)


def _send_media(post, groupme_bot, slack_bot, discord_bot):
    """
    Posts a photo natively in GroupMe when GROUPME_ACCESS_TOKEN is set (bots can only attach
    images uploaded with a personal token); otherwise, and for videos, posts the text with a link.
    """
    text, image, link = post.get('text', ''), post.get('image'), post.get('link')
    with_link = f"{text}\n{link}" if link else text
    token = os.environ.get('GROUPME_ACCESS_TOKEN')
    sent = False
    if image and token:
        try:
            groupme_bot.send_picture(text, groupme_bot.upload_picture(image, token))
            sent = True
        except Exception:
            logger.exception("Photo upload failed; posting a link instead")
    if not sent:
        groupme_bot.send_message(with_link)
    slack_bot.send_message(with_link)
    discord_bot.send_message(with_link)


def _safe_history(func, *args, **kwargs):
    """Runs a league-history feature; if it fails, logs it and returns '' so the main post still goes out."""
    try:
        return func(*args, **kwargs)
    except Exception:
        logger.exception("League history failed in %s", func.__name__)
        return ''


def espn_bot(function):
    """
    This function is used to send messages to a messaging platform (e.g. Slack, Discord, or GroupMe) with information
    about a fantasy football league.

    Parameters
    ----------
    function: str
        A string that specifies which type of information to send (e.g. "get_matchups", "get_power_rankings").

    Returns
    -------
    None

    Notes
    -----
    The function uses the following information from the data dictionary:

    str_limit: the character limit for messages on slack.
    bot_id: the id of the GroupMe bot.
        If not provided, defaults to 1.
    slack_webhook_url: the webhook url for the slack bot.
        If not provided, defaults to 1.
    discord_webhook_url: the webhook url for the discord bot.
        If not provided, defaults to 1.
    league_id: the id of the fantasy football league.
    year: the year of the league.
        If not provided, defaults to current year.
    swid: the swid of the league.
        If not provided, defaults to '{1}'.
    espn_s2: the espn s2 of the league.
        If not provided, defaults to '1'.
    top_half_scoring: a boolean that indicates whether to include only the top half of the league in the standings.
        If not provided, defaults to False.
    random_phrase: a boolean that indicates whether to include a random phrase in the message.
        If not provided, defaults to False.

    The function creates GroupMe, Slack, and Discord objects, and a League object using the provided information.
    It then uses the specified function to generate a message and sends it through the appropriate messaging platform.

    Possible function values:

    get_matchups: sends the current week's matchups and the projected scores for the remaining games.
    get_monitor: sends a message with a summary of the current week's scores.
    get_scoreboard_short: sends a short version of the current week's scores.
    get_projected_scoreboard: sends the projected scores for the remaining games.
    get_close_scores: sends a message with the scores of games that have a difference of less than 7 points.
    get_power_rankings: sends a message with the power rankings for the league.
    get_trophies: sends a message with the trophies for the league.
    get_standings: sends a message with the standings for the league.
    get_final: sends the final scores and trophies for the previous week.
    get_waiver_report: sends a message with the waiver report for the league.
    init: sends a message to confirm that the bot has been set up.
    """

    data = get_env_vars()
    str_limit = data['str_limit']  # slack char limit

    try:
        bot_id = data['bot_id']
    except KeyError:
        bot_id = 1

    try:
        slack_webhook_url = data['slack_webhook_url']
    except KeyError:
        slack_webhook_url = 1

    try:
        discord_webhook_url = data['discord_webhook_url']
    except KeyError:
        discord_webhook_url = 1

    if (len(str(bot_id)) <= 1 and
        len(str(slack_webhook_url)) <= 1 and
            len(str(discord_webhook_url)) <= 1):
        # Ensure that there's info for at least one messaging platform,
        # use length of str in case of blank but non null env variable
        raise Exception("No messaging platform info provided. Be sure one of BOT_ID, SLACK_WEBHOOK_URL, or DISCORD_WEBHOOK_URL env variables are set")

    league_id = data['league_id']

    try:
        year = int(data['year'])
    except KeyError:
        year = 2026

    try:
        swid = data['swid']
    except KeyError:
        swid = '{1}'

    if swid.find("{", 0) == -1:
        swid = "{" + swid
    if swid.find("}", -1) == -1:
        swid = swid + "}"

    try:
        espn_s2 = data['espn_s2']
    except KeyError:
        espn_s2 = '1'

    try:
        top_half_scoring = util.str_to_bool(data['top_half_scoring'])
    except KeyError:
        top_half_scoring = False

    try:
        random_phrase = util.str_to_bool(data['random_phrase'])
    except KeyError:
        random_phrase = False

    groupme_bot = GroupMe(bot_id)
    slack_bot = Slack(slack_webhook_url)
    discord_bot = Discord(discord_webhook_url)

    if swid == '{1}' or espn_s2 == '1':
        league = League(league_id=league_id, year=year)
    else:
        league = League(league_id=league_id, year=year, espn_s2=espn_s2, swid=swid)

    util.set_owner_names(league)

    try:
        broadcast_message = data['broadcast_message']
    except KeyError:
        broadcast_message = None

    # always let init and broadcast run
    last_period = len(league.settings.matchup_periods)
    after_final = league.scoringPeriodId == last_period + 1 and function == "get_final"
    if function not in ["init", "broadcast", "win_matrix", "trophy_recap", "get_history_report", "get_clownies",
                        "get_champion_report", "champion_report_if_due"] and \
            league.scoringPeriodId > last_period and not after_final:
        logger.info("Not in active season")
        return

    text = ''
    after_post = []      # steps to run after the posts go out
    logger.info("Function: " + function)

    if function == "get_matchups":
        text = espn.get_matchups(league)        # includes projected scores
        text = [text, _safe_history(history.get_matchup_history, league)]
    elif function == "get_monitor":
        text = espn.get_monitor(league)
    elif function == "get_scoreboard_short":
        text = espn.get_scoreboard_short(league)
        text = text + "\n\n" + espn.get_projected_scoreboard(league)
    elif function == "get_projected_scoreboard":
        text = espn.get_projected_scoreboard(league)
    elif function == "get_close_scores":
        text = espn.get_close_scores(league)
    elif function == "get_power_rankings":
        text = espn.get_power_rankings(league)
    elif function == "get_trophies":
        text = espn.get_trophies(league)
    elif function in ("get_standings", "get_luck_report", "get_form_report") and \
            league.current_week - 1 > league.settings.reg_season_count:
        # Regular-season reports: one final edition after Week 14, then they'd only repeat.
        logger.info("%s skipped: regular season is over", function)
    elif function == "get_standings":
        text = espn.get_standings(league, top_half_scoring)
    elif function == "get_luck_report":
        text = espn.get_luck_report(league)
    elif function == "get_form_report":
        text = espn.get_form_report(league)
    elif function == "get_strength_of_schedule":
        # Once the regular season is over, it becomes the Strength of Playoff Schedule.
        if league.current_week - 1 >= league.settings.reg_season_count:
            text = playoffs.get_playoff_schedule(league)
        else:
            text = espn.get_strength_of_schedule(league)
    elif function == "get_clown_watch":
        text = espn.get_clown_watch(league)
        # The Tuesday after the last regular-season week, the Clownies replace the (now certain) Clown Watch.
        if league.current_week - 1 == league.settings.reg_season_count:
            text = lowlights.get_clownies(league) or text
    elif function == "win_matrix":
        text = recap.win_matrix(league)
    elif function == "trophy_recap":
        text = recap.trophy_recap(league)
        # groupme_bot.send_message(text, file_path='/tmp/season_recap.png')
        # slack_bot.send_message(text, file_path='/tmp/season_recap.png')
        # discord_bot.send_message(text, file_path='/tmp/season_recap.png')
    elif function == "get_final":
        # on Tuesday we need to get the scores of last week (after the championship, the last period)
        week = last_period if after_final else league.current_week - 1
        text = "🎊The Fetti Report🎊\n\n"
        champ = espn.get_champion(league, week)
        if champ:
            text += "🏆 YOUR %s CHAMPION: %s 🏆\n\n" % (league.year, util.owner_name(champ).upper())
        text += espn.get_scoreboard_short(league, week=week, final=True)
        text = text + "\n\n" + espn.get_trophies(league, week=week)
        text = [text, _safe_history(history.get_record_alerts, league, week=week)]
        after_post.append(lambda: espn.record_gacy(league, week))
    elif function == "get_clownies":
        text = lowlights.get_clownies(league)
    elif function in ("get_champion_report", "champion_report_if_due"):
        # The slot version only posts the week after the final, once; the manual one always does.
        if function == "get_champion_report" or champion.report_due(league):
            season = champion.champion_season(league)
            text = champion.get_champion_report(league, season=season) if season else ''
            if season and function == "champion_report_if_due":
                after_post.append(lambda: champion.record_posted(league, season))
        else:
            logger.info("Champion report: not due")
    elif function == "get_history_report":
        text = _safe_history(history.get_history_report, league) or ''
    elif function == "get_record_alerts":
        text = _safe_history(history.get_record_alerts, league)
    elif function == "get_matchup_history":
        text = _safe_history(history.get_matchup_history, league)
    elif function == "get_waiver_report" and swid != '{1}' and espn_s2 != '1':
        faab = league.settings.faab
        text = espn.get_waiver_report(league, faab)
    elif function == "broadcast":
        try:
            text = broadcast_message
        except KeyError:
            # do nothing here, empty broadcast message
            pass
    elif function == "init":
        try:
            text = data["init_msg"]
        except KeyError:
            # do nothing here, empty init message
            pass
    else:
        text = "Something bad happened. HALP"

    logger.debug(data)
    # A list means several separate posts, sent in order; empty ones are skipped.
    # A dict is a media post: {'text': ..., 'image': local path, 'link': public URL}.
    parts = text if isinstance(text, list) else [text]
    logger.debug(text)
    for part in parts:
        if not part:
            continue
        if isinstance(part, dict):
            _send_media(part, groupme_bot, slack_bot, discord_bot)
            continue
        for message in util.str_limit_check(part, str_limit):
            groupme_bot.send_message(message)
            slack_bot.send_message(message)
            discord_bot.send_message(message)
    # Things to do once the posts have gone out (e.g. saving awards to the league records).
    for hook in after_post:
        try:
            hook()
        except Exception:
            logger.exception("After-post step failed")


if __name__ == '__main__':
    from gamedaybot.espn.scheduler import scheduler

    espn_bot("init")
    scheduler()
