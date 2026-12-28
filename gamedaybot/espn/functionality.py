import os
if os.environ.get("AWS_EXECUTION_ENV") is not None:
    import utils.util as util
    import espn.awards as awards
else:
    import gamedaybot.utils.util as util
    import gamedaybot.espn.awards as awards
from datetime import date
import random
import statistics


def _tracked(box_scores):
    """All matchups in the regular season; only the playoff bracket in the playoffs (no consolation games)."""
    if not any(getattr(m, 'is_playoff', False) for m in box_scores):
        return list(box_scores)
    return [m for m in box_scores if getattr(m, 'matchup_type', '') == 'WINNERS_BRACKET']


def _real_games(box_scores):
    """Tracked matchups with two teams (a playoff bye has no opponent)."""
    return [m for m in _tracked(box_scores) if m.home_team and m.away_team]


def _sectioned(box_scores, line, bye_line=None):
    """Lines for each matchup; in the playoffs, only the playoff bracket, with byes listed."""
    games = _real_games(box_scores)
    if not any(getattr(m, 'is_playoff', False) for m in box_scores):
        return [line(m) for m in games]
    out = ['🏆 Playoffs'] + [line(m) for m in games]
    if bye_line:
        out += [bye_line(m) for m in _tracked(box_scores) if not m.away_team]
    return out


def get_champion(league, week):
    """The winner of the championship game, if `week` is the final playoff week."""
    games = [m for m in _real_games(league.box_scores(week=week))
             if getattr(m, 'matchup_type', '') == 'WINNERS_BRACKET']
    if len(games) != 1 or week != len(league.settings.matchup_periods):
        return None
    m = games[0]
    return m.home_team if m.home_score > m.away_score else m.away_team


def get_scoreboard_short(league, week=None, final=False):
    """
    Retrieve the scoreboard for a given week of the fantasy football season.

    Parameters
    ----------
    league: espn_api.football.League
        The league for which to retrieve the scoreboard.
    week: int
        The week of the season for which to retrieve the scoreboard.

    Returns
    -------
    list of dict
        A list of dictionaries representing the games on the scoreboard for the given week. Each dictionary contains
        information about a single game, including the teams and their scores.
    """

    # Gets current week's scoreboard
    box_scores = league.box_scores(week=week)
    if final:
        def line(i):
            w, l = (i.home_team, i.away_team) if i.home_score >= i.away_score else (i.away_team, i.home_team)
            ws, ls = max(i.home_score, i.away_score), min(i.home_score, i.away_score)
            return f'▶️ {util.owner_name(w)} def. {util.owner_name(l)}\n  • {ws:.2f} - {ls:.2f}'
        score = _sectioned(box_scores, line)
        week_label = week or league.current_week
        return '\n\n'.join(['🏁 FINAL SCORES\nWeek %s' % week_label] + score) \
            .replace('\n\n🏆 Playoffs\n\n', '\n\n🏆 Playoffs\n')
    score = _sectioned(box_scores, lambda i: '%s %.2f - %.2f %s' % (
        util.owner_name(i.home_team), i.home_score, i.away_score, util.owner_name(i.away_team)))
    text = ['Score Update'] + score
    return '\n'.join(text)


def get_projected_scoreboard(league, week=None):
    """
    Retrieve the projected scoreboard for a given week of the fantasy football season.

    Parameters
    ----------
    league: espn_api.football.League
        The league for which to retrieve the projected scoreboard.
    week: int
        The week of the season for which to retrieve the projected scoreboard.

    Returns
    -------
    list of dict
        A list of dictionaries representing the projected games on the scoreboard for the given week. Each dictionary
        contains information about a single game, including the teams and their projected scores.
    """

    # Gets current week's scoreboard projections
    box_scores = league.box_scores(week=week)
    score = _sectioned(box_scores, lambda i: '%s %.2f - %.2f %s' % (
        util.owner_name(i.home_team), get_projected_total(i.home_lineup),
        get_projected_total(i.away_lineup), util.owner_name(i.away_team)))
    text = ['Approximate Projected Scores'] + score
    return '\n'.join(text)


def get_standings(league, top_half_scoring=False, week=None):
    """
    Retrieve the current standings for a fantasy football league, with an option to include top-half scoring.

    Parameters
    ----------
    league: object
        The league object for which to retrieve the standings.
    top_half_scoring: bool, optional
        If True, include top-half scoring in the standings calculation. Defaults to False.
    week: int, optional
        The week for which to retrieve the standings. Defaults to the current week of the league.

    Returns
    -------
    str
        A string containing the current standings, formatted as a list of teams with their records and positions.
    """

    standings_txt = ''
    teams = league.teams
    standings = []
    if not top_half_scoring:
        standings = league.standings()
        n_playoff = getattr(league.settings, 'playoff_team_count', 0) or 0
        standings_txt = []
        for pos, team in enumerate(standings):
            ties = f'-{team.ties}' if getattr(team, 'ties', 0) else ''
            standings_txt += ['', f'▶️ {pos + 1}. {util.owner_name(team)} · {team.wins}-{team.losses}{ties}',
                              f'  • {team.points_for:,.2f} points for']
            if n_playoff and pos + 1 == n_playoff and len(standings) > n_playoff:
                standings_txt += ['', '✂️ ─── playoff line ───']
    else:
        # top half scoring can be enabled by default in ESPN now.
        # this should generally not be used
        top_half_totals = {util.owner_name(t): 0 for t in teams}
        if not week:
            week = league.current_week
        for w in range(1, week):
            top_half_totals = top_half_wins(league, top_half_totals, w)

        for t in teams:
            wins = top_half_totals[util.owner_name(t)] + t.wins
            standings.append((wins, t.losses, util.owner_name(t)))

        standings = sorted(standings, key=lambda tup: tup[0], reverse=True)
        standings_txt = []
        for pos, (wins, losses, team_name) in enumerate(standings):
            standings_txt += ['', f'▶️ {pos + 1}. {team_name} · {wins}-{losses}',
                              f'  • Includes {top_half_totals[team_name]} top-half scoring wins']
    text = ["📋 STANDINGS", f"After Week {league.current_week - 1}"] + standings_txt

    return "\n".join(text)


def top_half_wins(league, top_half_totals, week):
    box_scores = league.box_scores(week=week)

    scores = [(i.home_score, util.owner_name(i.home_team)) for i in box_scores] + \
        [(i.away_score, util.owner_name(i.away_team)) for i in box_scores if i.away_team]

    scores = sorted(scores, key=lambda tup: tup[0], reverse=True)

    for i in range(0, len(scores) // 2):
        points, team_name = scores[i]
        top_half_totals[team_name] += 1

    return top_half_totals


def get_projected_total(lineup):
    """
    Retrieve the projected total points for a given lineup in a fantasy football league.

    Parameters
    ----------
    lineup : list
        A list of player objects that represents the lineup

    Returns
    -------
    float
        The projected total points for the given lineup.
    """

    total_projected = 0
    for i in lineup:
        # exclude player on bench and injured reserve
        if i.slot_position != 'BE' and i.slot_position != 'IR':
            # Check if the player has already played or not
            if i.points != 0 or i.game_played > 0:
                total_projected += i.points
            else:
                total_projected += i.projected_points
    return total_projected


def all_played(lineup):
    """
    Check if all the players in a given lineup have played their game.

    Parameters
    ----------
    lineup : list
        A list of player objects that represents the lineup

    Returns
    -------
    bool
        True if all the players in the lineup have played their game, False otherwise.
    """

    for i in lineup:
        # exclude player on bench and injured reserve
        if i.slot_position != 'BE' and i.slot_position != 'IR' and i.game_played < 100:
            return False
    return True


def get_monitor(league):
    """
    Retrieve a list of players from a given fantasy football league that should be monitored during a game.

    Parameters
    ----------
    league: object
        The league object for which to retrieve the monitor players.

    Returns
    -------
    str
        A string containing the list of players to monitor, formatted as a list of player names and status.
    """

    box_scores = league.box_scores()
    monitor = []
    text = ''
    for i in box_scores:
        monitor += scan_roster(i.home_lineup, i.home_team)
        monitor += scan_roster(i.away_lineup, i.away_team)

    if monitor:
        text = ['Starting Players to Monitor'] + monitor
    else:
        text = ['No Players to Monitor this week. Good Luck!']
    return '\n'.join(text)


def scan_roster(lineup, team):
    """
    Retrieve a list of players from a given fantasy football league that have a status.

    Parameters
    ----------
    lineup : list
        A list of player objects that represents the lineup
    team : object
        The team object for which to retrieve the monitor players

    Returns
    -------
    list
        A list of strings containing the list of players to monitor, formatted as a list of player names and statuses.
    """

    count = 0
    players = []
    for i in lineup:
        # exclude bench and injured players and active or normal players
        if i.slot_position != 'BE' and i.slot_position != 'IR' and \
            i.injuryStatus != 'ACTIVE' and i.injuryStatus != 'NORMAL' \
                and i.game_played == 0:

            count += 1
            player = i.position + ' ' + i.name + ' - ' + i.injuryStatus.title().replace('_', ' ')
            players += [player]

        if i.slot_position == 'IR' and \
            i.injuryStatus != 'INJURY_RESERVE' and i.injuryStatus != 'OUT':

            count += 1
            player = i.position + ' ' + i.name + ' - Not IR eligible'
            players += [player]

    list = ""
    report = ""

    for p in players:
        list += p + "\n"

    if count > 0:
        s = '%s: \n%s \n' % (util.owner_name(team), list[:-1])
        report = [s.lstrip()]

    return report


def get_matchups(league, week=None):
    """
    This week's matchups, one block per game with records (or seeds in the playoffs) and
    projected scores. In the playoffs only the playoff bracket is shown, with byes.
    """
    matchups = league.box_scores(week=week)
    playoffs = any(getattr(i, 'is_playoff', False) for i in matchups)

    def label(team):
        if playoffs:
            return f'{util.owner_name(team)} ({team.standing})'
        return f'{util.owner_name(team)} ({team.wins}-{team.losses})'

    def block(i):
        hp, ap = get_projected_total(i.home_lineup), get_projected_total(i.away_lineup)
        return (f'▶️ {label(i.home_team)} vs {label(i.away_team)}\n'
                f'  • Projected: {util.owner_name(i.home_team)} {hp:.2f} - {ap:.2f} {util.owner_name(i.away_team)}')

    blocks = [block(i) for i in _real_games(matchups)]
    if playoffs:
        blocks += [f'▶️ {label(i.home_team)}: BYE 😴' for i in _tracked(matchups) if not i.away_team]
    title = '🏈 MATCHUPS' + (' · 🏆 Playoffs' if playoffs else '')
    return '\n\n'.join(['SET YOUR WEEKLY PICKEMS BEFORE THE START OF THE THURSDAY NIGHT GAME', title] + blocks)

def get_close_scores(league, week=None):
    """
    Retrieve the projected closest scores (15 points or closer) for a given week in a fantasy football league.

    Parameters
    ----------
    league: object
        The league object for which to retrieve the closest scores.
    week : int, optional
        The week number for which to retrieve the closest scores, by default None.

    Returns
    -------
    str
        A string containing the projected closest scores for the given week, formatted as a list of team names and abbreviation.
    """

    # Gets current projected closest scores (15 points or closer)
    box_scores = league.box_scores(week=week)
    score = []

    for i in box_scores:
        if i.away_team:
            away_projected = get_projected_total(i.away_lineup)
            home_projected = get_projected_total(i.home_lineup)
            diffScore = away_projected - home_projected

            if (abs(diffScore) <= 15 and (not all_played(i.away_lineup) or not all_played(i.home_lineup))):
                score += ['%s %.2f - %.2f %s' % (util.owner_name(i.home_team), i.home_projected,
                                                    i.away_projected, util.owner_name(i.away_team))]

    if not score:
        return ('')
    text = ['Projected Close Scores'] + score
    return '\n'.join(text)


def get_waiver_report(league, faab=False):
    """
    This function generates a waiver report for a given league.
    The report lists all the waiver transactions that occurred on the current day,
    including the team that made the transaction, the player added and the player dropped (if applicable).

    Parameters
    ----------
    league: object
        The league object for which the report is being generated
    faab : bool, optional
        A flag to indicate whether the report should include FAAB amount spent, by default False.

    Returns
    -------
    str
        A string containing the waiver report
    """

    # Get the recent activity of the league
    activities = league.recent_activity(50)
    # Initialize an empty list to store the report
    report = []
    # Get the current date
    today = date.today().strftime('%Y-%m-%d')
    text = ''

    # Iterate through each activity
    for activity in activities:
        actions = activity.actions
        # Get the date of the activity
        d2 = date.fromtimestamp(activity.date / 1000).strftime('%Y-%m-%d')
        # Check if the activity is from today
        if d2 == today:
            # Check if the activity is a waiver add (not a drop)
            if len(actions) == 1 and actions[0][1] == 'WAIVER ADDED':
                # Get the team, player name and position
                team_name = util.owner_name(actions[0][0])
                player_name = actions[0][2].name
                player_position = actions[0][2].position
                if faab:
                    # Get the FAAB amount spent
                    faab_amount = actions[0][3]
                    # Add the transaction to the report
                    s = f'{team_name} \nADDED {player_position} {player_name} (${faab_amount})\n'
                else:
                    s = f'{team_name} \nADDED {player_position} {player_name}\n'
                report += [s.lstrip()]
            elif len(actions) > 1:
                if actions[0][1] == 'WAIVER ADDED' or actions[1][1] == 'WAIVER ADDED':
                    if actions[0][1] == 'WAIVER ADDED':
                        if faab:
                            s = '%s \nADDED %s %s ($%s)\nDROPPED %s %s\n' % (
                                util.owner_name(actions[0][0]), actions[0][2].position, actions[0][2].name,
                                actions[0][3], actions[1][2].position, actions[1][2].name)
                        else:
                            s = '%s \nADDED %s %s\nDROPPED %s %s\n' % (
                                util.owner_name(actions[0][0]), actions[0][2].position, actions[0][2].name,
                                actions[1][2].position, actions[1][2].name)
                    else:
                        if faab:
                            s = '%s \nADDED %s %s ($%s)\nDROPPED %s %s\n' % (
                                util.owner_name(actions[0][0]), actions[1][2].position, actions[1][2].name,
                                actions[1][3], actions[0][2].position, actions[0][2].name)
                        else:
                            s = '%s \nADDED %s %s\nDROPPED %s %s\n' % (
                                util.owner_name(actions[0][0]), actions[1][2].position, actions[1][2].name,
                                actions[0][2].position, actions[0][2].name)
                    report += [s.lstrip()]

    report.reverse()

    if not report:
        report += ['No waiver transactions']
    else:
        blocks = []
        for item in report:
            lines = [l.strip() for l in item.strip().splitlines() if l.strip()]
            block = [f'▶️ {lines[0]}']
            for l in lines[1:]:
                if l.startswith('ADDED '):
                    block.append(f'  • ➕ Added {l[6:]}')
                elif l.startswith('DROPPED '):
                    block.append(f'  • ➖ Dropped {l[8:]}')
                else:
                    block.append(f'  • {l}')
            blocks.append('\n'.join(block))
        text = ['🔄 WAIVER REPORT', f'{today}', ''] + ['\n\n'.join(blocks)]

    return '\n'.join(text)


def get_power_rankings(league, week=None):
    """
    This function returns the power rankings of the teams in the league for a specific week,
    along with the change in power ranking number and playoff percentage from the previous week.
    If the week is not provided, it defaults to the current week.
    The power rankings are determined using a 2 step dominance algorithm,
    as well as a combination of points scored and margin of victory.
    It's weighted 80/15/5 respectively.

    Parameters
    ----------
    league: object
        The league object for which the power rankings are being generated
    week : int, optional
        The week for which the power rankings are to be returned (default is current week)

    Returns
    -------
    str
        A string representing the power rankings with changes from the previous week
    """

    # Check if the week is provided, if not use the previous week
    if not week:
        week = league.current_week - 1

    p_rank_up_emoji = "🟢"
    p_rank_down_emoji = "🔻"
    p_rank_same_emoji = "🟰"

    # Get the power rankings for the previous 2 weeks
    current_rankings = league.power_rankings(week=week)
    previous_rankings = league.power_rankings(week=week-1) if week > 1 else []

    # Normalize the scores
    def normalize_rankings(rankings):
        if not rankings:
            return []
        max_score = max(float(score) for score, _ in rankings)
        return [(f"{99.99 * float(score) / max_score:.2f}", team) for score, team in rankings]


    normalized_current_rankings = normalize_rankings(current_rankings)
    normalized_previous_rankings = normalize_rankings(previous_rankings)

    # Convert normalized previous rankings to a dictionary for easy lookup
    previous_rankings_dict = {util.owner_name(team): score for score, team in normalized_previous_rankings}

    # Prepare the output: one block per team.
    reg = league.settings.reg_season_count
    in_playoffs = week > reg or league.current_week - 1 >= reg
    n_playoff = getattr(league.settings, 'playoff_team_count', 0) or 0
    rankings_text = ['💪 POWER RANKINGS', f'After Week {week}']
    rank = 0
    for normalized_current_score, current_team in normalized_current_rankings:
        seed = getattr(current_team, 'standing', 0) or 0
        if in_playoffs and n_playoff and not (1 <= seed <= n_playoff):
            continue        # playoffs: only the playoff bracket
        rank += 1
        name = util.owner_name(current_team)
        change = 'new'
        if name in previous_rankings_dict:
            previous_score = previous_rankings_dict[name]
            pct = ((float(normalized_current_score) - float(previous_score)) / float(previous_score)) * 100
            if round(pct, 1) > 0:
                change = f'{p_rank_up_emoji} Up {pct:.1f}%'
            elif round(pct, 1) < 0:
                change = f'{p_rank_down_emoji} Down {abs(pct):.1f}%'
            else:
                change = f'{p_rank_same_emoji} No change'
        extra = f'{seed} seed' if in_playoffs else f'Playoff odds {current_team.playoff_pct:.0f}%'
        rankings_text += ['', f'▶️ {rank}. {name} · {normalized_current_score}',
                          f'  • {change} from last week · {extra}']

    return '\n'.join(rankings_text)


def get_starter_counts(league):
    """
    Get the number of starters for each position

    Parameters
    ----------
    league : object
        The league object for which the starter counts are being generated

    Returns
    -------
    dict
        A dictionary containing the number of players at each position within the starting lineup.
    """

    # Get the box scores for last week
    box_scores = league.box_scores(week=league.current_week - 1)
    # Initialize a dictionary to store the home team's starters and their positions
    h_starters = {}
    # Initialize a variable to keep track of the number of home team starters
    h_starter_count = 0
    # Initialize a dictionary to store the away team's starters and their positions
    a_starters = {}
    # Initialize a variable to keep track of the number of away team starters
    a_starter_count = 0
    # Iterate through each game in the box scores
    for i in box_scores:
        # Iterate through each player in the home team's lineup
        for player in i.home_lineup:
            # Check if the player is a starter (not on the bench or injured)
            if (player.slot_position != 'BE' and player.slot_position != 'IR'):
                # Increment the number of home team starters
                h_starter_count += 1
                try:
                    # Try to increment the count for this position in the h_starters dictionary
                    h_starters[player.slot_position] = h_starters[player.slot_position] + 1
                except KeyError:
                    # If the position is not in the dictionary yet, add it and set the count to 1
                    h_starters[player.slot_position] = 1
        # in the rare case when someone has an empty slot we need to check the other team as well
        for player in i.away_lineup:
            if (player.slot_position != 'BE' and player.slot_position != 'IR'):
                a_starter_count += 1
                try:
                    a_starters[player.slot_position] = a_starters[player.slot_position] + 1
                except KeyError:
                    a_starters[player.slot_position] = 1

        # if statement for the ultra rare case of a matchup with both entire teams (or one with a bye) on the bench
        if a_starter_count!=0 and h_starter_count != 0:
            if a_starter_count > h_starter_count:
                return a_starters
            else:
                return h_starters


def best_flex(flexes, player_pool, num):
    """
    Given a list of flex positions, a dictionary of player pool, and a number of players to return,
    this function returns the best flex players from the player pool.

    Parameters
    ----------
    flexes : list
        a list of strings representing the flex positions
    player_pool : dict
        a dictionary with keys as position and values as a dictionary with player name as key and value as score
    num : int
        number of players to return from the player pool

    Returns
    ----------
    best : dict
        a dictionary containing the best flex players from the player pool
    player_pool : dict
        the updated player pool after removing the best flex players
    """

    pool = {}
    # iterate through each flex position
    for flex_position in flexes:
        # add players from flex position to the pool
        try:
            pool = pool | player_pool[flex_position]
        except KeyError:
            pass
    # sort the pool by score in descending order
    pool = {k: v for k, v in sorted(pool.items(), key=lambda item: item[1], reverse=True)}
    # get the top num players from the pool
    best = dict(list(pool.items())[:num])
    # remove the best flex players from the player pool
    for pos in player_pool:
        for p in best:
            if p in player_pool[pos]:
                player_pool[pos].pop(p)
    return best, player_pool


def optimal_lineup_score(lineup, starter_counts):
    """
    This function returns the optimal lineup score based on the provided lineup and starter counts.

    Parameters
    ----------
    lineup : list
        A list of player objects for which the optimal lineup score is being generated
    starter_counts : dict
        A dictionary containing the number of starters for each position

    Returns
    -------
    tuple
        A tuple containing the optimal lineup score, the provided lineup score, the difference between the two scores,
        and the percentage of the provided lineup's score compared to the optimal lineup's score.
    """

    best_lineup = {}
    position_players = {}

    # get all players and points
    score = 0
    score_pct = 0
    best_score = 0

    for player in lineup:
        try:
            position_players[player.position][player.name] = player.points
        except KeyError:
            position_players[player.position] = {}
            position_players[player.position][player.name] = player.points
        if player.slot_position not in ['BE', 'IR']:
            score += player.points

    # sort players by position for points
    for position in starter_counts:
        try:
            position_players[position] = {k: v for k, v in sorted(
                position_players[position].items(), key=lambda item: item[1], reverse=True)}
            best_lineup[position] = dict(list(position_players[position].items())[:starter_counts[position]])
            position_players[position] = dict(list(position_players[position].items())[starter_counts[position]:])
        except KeyError:
            best_lineup[position] = {}

    # flexes. need to figure out best in other single positions first
    for position in starter_counts:
        # flex
        if 'D/ST' not in position and '/' in position:
            flex = position.split('/')
            result = best_flex(flex, position_players, starter_counts[position])
            best_lineup[position] = result[0]
            position_players = result[1]

    # Offensive Player. need to figure out best in other positions first
    if 'OP' in starter_counts:
        flex = ['RB', 'WR', 'TE', 'QB']
        result = best_flex(flex, position_players, starter_counts['OP'])
        best_lineup['OP'] = result[0]
        position_players = result[1]

    # Defensive Player. need to figure out best in other positions first
    if 'DP' in starter_counts:
        flex = ['DT', 'DE', 'LB', 'CB', 'S']
        result = best_flex(flex, position_players, starter_counts['DP'])
        best_lineup['DP'] = result[0]
        position_players = result[1]

    for position in best_lineup:
        best_score += sum(best_lineup[position].values())

    if best_score != 0:
        score_pct = (score / best_score) * 100

    return (best_score, score, best_score - score, score_pct)


def optimal_team_scores(league, week=None, full_report=False, recap=False):
    """
    This function returns the optimal team scores or managers.

    Parameters
    ----------
    league : object
        The league object for which the optimal team scores are being generated
    week : int, optional
        The week for which the optimal team scores are to be returned (default is the previous week)
    full_report : bool, optional
        A boolean indicating if a full report should be returned (default is False)

    Returns
    -------
    str or tuple
        If full_report is True, a string representing the full report of the optimal team scores.
        If full_report is False, a tuple containing the best and worst manager strings.
    """

    if not week:
        week = league.current_week - 1
    box_scores = _real_games(league.box_scores(week=week))
    results = []
    best_scores = {}
    starter_counts = get_starter_counts(league)

    for i in box_scores:
        if i.home_team != 0:
            best_scores[i.home_team] = optimal_lineup_score(i.home_lineup, starter_counts)
        if i.away_team != 0:
            best_scores[i.away_team] = optimal_lineup_score(i.away_lineup, starter_counts)

    best_scores = {key: value for key, value in sorted(best_scores.items(), key=lambda item: item[1][3], reverse=True)}

    if full_report:
        i = 1
        for score in best_scores:
            s = ['%2d: %4s: %6.2f (%6.2f - %.2f%%)' %
                 (i, util.owner_name(score), best_scores[score][0],
                  best_scores[score][1], best_scores[score][3])]
            results += s
            i += 1

        text = ['Optimal Scores:  (Actual - % of optimal)'] + results
        return '\n'.join(text)
    else:
        num_teams = 0
        team_names = ''
        for score in best_scores:
            if best_scores[score][3] > 99.8:
                num_teams += 1
                team_names += util.owner_name(score) + ', '
            else:
                break

        if num_teams <= 1:
            best = next(iter(best_scores.items()))
            best_mgr_str = ['🤖 Best Manager 🤖'] + ['%s scored %.2f%% of their optimal score!' % (util.owner_name(best[0]), best[1][3])]
        else:
            team_names = team_names[:-2]
            best_mgr_str = ['🤖 Best Managers 🤖'] + [f'{team_names} scored their optimal score!']

        worst = best_scores.popitem()
        if recap:
            return util.owner_name(worst[0])

        worst_mgr_str = ['🤡 Worst Manager 🤡'] + ['%s left %.2f points on their bench. Only scoring %.2f%% of their optimal score.' %
                                                 (util.owner_name(worst[0]), worst[1][0] - worst[1][1], worst[1][3])]

        return (best_mgr_str + worst_mgr_str)


def get_achievers_trophy(league, week=None, recap=False):
    """
    This function returns the overachiever and underachiever of the league
    based on the difference between the projected score and the actual score.

    Parameters
    ----------
    league: object
        The league object for which the overachiever and underachiever are being determined
    week : int, optional
        The week for which the overachiever and underachiever are to be returned (default is current week)

    Returns
    -------
    str
        A string representing the overachiever and underachiever of the league
    """

    box_scores = _real_games(league.box_scores(week=week))
    high_achiever_str = ['📈 Overachiever 📈']
    low_achiever_str = ['📉 Underachiever 📉']
    best_performance = -9999
    worst_performance = 9999
    for i in box_scores:
        home_performance = i.home_score - i.home_projected
        away_performance = i.away_score - i.away_projected

        if i.home_team != 0:
            if home_performance > best_performance:
                best_performance = home_performance
                over_achiever = i.home_team
            if home_performance < worst_performance:
                worst_performance = home_performance
                under_achiever = i.home_team
        if i.away_team != 0:
            if away_performance > best_performance:
                best_performance = away_performance
                over_achiever = i.away_team
            if away_performance < worst_performance:
                worst_performance = away_performance
                under_achiever = i.away_team

    if recap:
        return util.owner_name(over_achiever), util.owner_name(under_achiever)

    if best_performance > 0:
        high_achiever_str += ['%s was %.2f points over their projection' % (util.owner_name(over_achiever), best_performance)]
    else:
        high_achiever_str += ['No team out performed their projection']

    if worst_performance < 0:
        low_achiever_str += ['%s was %.2f points under their projection' % (util.owner_name(under_achiever), abs(worst_performance))]
    else:
        low_achiever_str += ['No team was worse than their projection']

    return (high_achiever_str + low_achiever_str)


def get_weekly_score_with_win_loss(league, week=None):
    box_scores = _real_games(league.box_scores(week=week))
    weekly_scores = {}
    for i in box_scores:
        if i.home_team != 0 and i.away_team != 0:
            if i.home_score > i.away_score:
                weekly_scores[i.home_team] = [i.home_score, 'W']
                weekly_scores[i.away_team] = [i.away_score, 'L']
            else:
                weekly_scores[i.home_team] = [i.home_score, 'L']
                weekly_scores[i.away_team] = [i.away_score, 'W']
    return dict(sorted(weekly_scores.items(), key=lambda item: item[1], reverse=True))


def get_lucky_trophy(league, week=None, recap=False):
    """
    This function takes in a league object and an optional week parameter. It retrieves the box scores for the specified league and week, and creates a dictionary with the weekly scores for each team. The teams are sorted in descending order by their scores, and the team with the lowest score and won is determined to be the lucky team for the week. The team with the highest score and lost is determined to be the unlucky team for the week. The function returns a list containing the lucky and unlucky teams, along with their records for the week.
    Parameters:
    league (object): A league object containing information about the league and its teams.
    week (int, optional): The week for which the box scores should be retrieved. If no week is specified, the current week will be used.
    Returns:
    list: A list containing the lucky and unlucky teams, along with their records for the week.
    """
    weekly_scores = get_weekly_score_with_win_loss(league, week=week)
    losses = 0
    unlucky_record = ''
    lucky_record = ''
    num_teams = len(weekly_scores) - 1

    for t in weekly_scores:
        if weekly_scores[t][1] == 'L':
            unlucky_team = t
            unlucky_record = str(num_teams - losses) + '-' + str(losses)
            break
        losses += 1

    wins = 0
    weekly_scores = dict(sorted(weekly_scores.items(), key=lambda item: item[1]))
    for t in weekly_scores:
        if weekly_scores[t][1] == 'W':
            lucky_team = t
            lucky_record = str(wins) + '-' + str(num_teams - wins)
            break
        wins += 1

    if recap:
        return util.owner_name(lucky_team), util.owner_name(unlucky_team), weekly_scores

    lucky_str = ['🍀 Lucky 🍀']+['%s was %s against the league, but still got the win' % (util.owner_name(lucky_team), lucky_record)]
    unlucky_str = ['😡 Unlucky 😡']+['%s was %s against the league, but still took an L' % (util.owner_name(unlucky_team), unlucky_record)]
    return (lucky_str + unlucky_str)


SLOT_NAMES = {'RB/WR/TE': 'FLEX', 'OP': 'SUPERFLEX', 'D/ST': 'D/ST'}


def _did_not_play(p):
    """A starter who scored nothing because they never played: on bye, ruled out or injured."""
    if p.points != 0:
        return False
    status = (getattr(p, 'injuryStatus', '') or '').upper()
    return (getattr(p, 'projected_points', 0) == 0 or getattr(p, 'game_played', 100) == 0
            or status in ('OUT', 'INJURY_RESERVE', 'IR', 'SUSPENSION'))


def missing_person(lineup, slots):
    """
    The missing starters in a lineup and what the bench could have added:
    [(slot, missing player or None for an empty slot, best bench player or None)], gain.
    """
    starters = [p for p in lineup if p.slot_position not in ('BE', 'IR')]
    bench = [p for p in lineup if p.slot_position == 'BE' and p.points > 0]
    missing = [(p.slot_position, p) for p in starters if _did_not_play(p)]
    filled = [p.slot_position for p in starters]
    for slot in set(slots):
        for _ in range(slots.count(slot) - filled.count(slot)):
            missing.append((slot, None))
    if not missing:
        return [], 0.0
    # Fill the most restrictive missing slots first with the best eligible bench player.
    def eligible(p, slot):
        return slot in (getattr(p, 'eligibleSlots', None) or [p.position])
    missing.sort(key=lambda m: sum(1 for p in bench if eligible(p, m[0])))
    used, out, gain = set(), [], 0.0
    for slot, who in missing:
        options = sorted((p for p in bench if id(p) not in used and eligible(p, slot)), key=lambda p: -p.points)
        sub = options[0] if options else None
        if sub:
            used.add(id(sub))
            gain += sub.points
        out.append((slot, who, sub))
    return out, round(gain, 2)


GACY = 'gacy'
DST = 'D/ST'


def week_defenses(league, week, box_scores):
    """
    Every NFL defense that played this week: [(defense, points, available)], where available
    means it was a free agent. Rostered ones come from the lineups, the rest from free agency.
    """
    seen = {}
    for m in box_scores:
        for lu in (m.home_lineup, m.away_lineup):
            for pl in lu:
                if pl.position == DST:
                    seen.setdefault(getattr(pl, 'playerId', pl.name), (pl, False))
    try:
        for pl in league.free_agents(week=week, size=60, position=DST):
            seen.setdefault(getattr(pl, 'playerId', pl.name), (pl, True))
    except Exception:
        pass
    return [(pl, pl.points, free) for pl, free in seen.values() if not getattr(pl, 'on_bye_week', False)]


def gacy_winners(league, week):
    """
    Teams that lost with a missing person in the starting lineup (an empty spot or a starter
    who didn't play) when a bench player would have won them the game.
    """
    box_scores = _real_games(league.box_scores(week=week))
    slots = []
    for m in box_scores:
        for lu in (m.home_lineup, m.away_lineup):
            s_ = [p.slot_position for p in lu if p.slot_position not in ('BE', 'IR')]
            if len(s_) > len(slots):
                slots = s_
    winners, defenses = [], None
    for m in box_scores:
        for team, score, lineup, opp, opp_score in ((m.home_team, m.home_score, m.home_lineup, m.away_team, m.away_score),
                                                    (m.away_team, m.away_score, m.away_lineup, m.home_team, m.home_score)):
            if score >= opp_score:
                continue
            found, gain = missing_person(lineup, slots)
            defense = None
            if any(slot == DST for slot, _, _ in found):
                # A missing defense: any defense they could have picked up counts, not just the bench.
                if defenses is None:
                    defenses = week_defenses(league, week, box_scores)
                gain -= sum(sub.points for slot, _, sub in found if slot == DST and sub)
                found = [(slot, who, None if slot == DST else sub) for slot, who, sub in found]
                starter = next((who for slot, who, _ in found if slot == DST and who), None)
                mine = {id(pl) for pl in lineup}
                others = [(pl, pts) for pl, pts, free in defenses if pl is not starter
                          and getattr(pl, 'name', None) != getattr(starter, 'name', 0)]
                could = [pts for pl, pts, free in defenses if free or (id(pl) in mine and pl.slot_position == 'BE')]
                needed = round(opp_score - score - gain, 2)        # a defense had to score more than this
                if not could or score + gain + max(could) <= opp_score:
                    continue
                gain += max(could)
                defense = {'needed': needed, 'others': others,
                           'not_enough': sorted([(pl, pts) for pl, pts in others if pts <= needed], key=lambda x: x[1])}
            if found and score + gain > opp_score:
                winners.append({'team': team, 'opp': opp, 'margin': round(opp_score - score, 2),
                                'found': found, 'defense': defense})
    return winners


def get_missing_person_trophy(league, week):
    """
    The John Wayne Gacy Medal, an honorary Clownie, with each recipient's career count from the
    league's award records. Returns [] when nobody qualifies.
    """
    winners = gacy_winners(league, week)
    if not winners:
        return []
    year = getattr(league, 'year', 0)
    earlier = awards.entries(GACY, before=(year, week))
    bullets = ['An honorary Clownie medal, earned with a missing person in the starting lineup that cost the game']
    for w in winners:
        team, name = w['team'], util.owner_name(w['team'])
        bullets.append(f"{name} lost to {util.owner_name(w['opp'])} by {w['margin']:.2f}")
        for slot, who, sub in w['found']:
            slot_name = SLOT_NAMES.get(slot, slot)
            bullets.append(f"Started {who.name} ({slot_name}), who didn't play" if who else f'Left the {slot_name} spot empty')
        subs = [f'{sub.name} ({sub.points:.2f})' for _, _, sub in w['found'] if sub]
        d = w.get('defense')
        if subs:
            bullets.append(f'{" and ".join(subs)} sat on the bench' + ('' if d else '. That was the game'))
        if d:
            bullets += defense_lines(name, d)
        mine = [e for e in earlier if awards.same_person(e, team, name)]
        if not earlier:
            bullets.append(f'🎉 {name} earned the inaugural Gacy medal! Congratulations on being the first')
        elif not mine:
            bullets.append(f'🥇 First Gacy earned by {name}')
        else:
            when = ', '.join(f"{e['year']} Wk {e['week']}" for e in mine)
            bullets.append(f'🔁 Gacys earned by {name}: {len(mine) + 1} (also {when})')
    return ['🤡 The John Wayne Gacy Medal 🤡', bullets]


def defense_lines(name, d):
    """The missing-defense part of a Gacy: literally any other defense would have won it."""
    others, losers = d['others'], d['not_enough']
    if not losers:
        lines = [f'{name} could have started literally any other defense in the NFL and won']
    else:
        names = [f'{pl.name} ({pts:.2f})' for pl, pts in losers]
        listed = names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]
        lines = [f'{name} could have started literally any other defense in the NFL and won, except {listed}']
    if others:
        won = len(others) - len(losers)
        lines.append(f'{won} of {len(others)} defenses that played would have won it ({100 * won / len(others):.0f}%)')
    return lines


def record_gacy(league, week):
    """Saves this week's Gacy winners to the league's award records."""
    year = getattr(league, 'year', 0)
    new = []
    for w in gacy_winners(league, week):
        new.append({'year': year, 'week': week, 'name': util.owner_name(w['team']),
                    'owner_ids': awards.owner_ids(w['team']), 'opponent': util.owner_name(w['opp']),
                    'margin': w['margin'],
                    'missing': [{'slot': SLOT_NAMES.get(sl, sl), 'player': who.name if who else None,
                                 'bench': sub.name if sub else None, 'bench_points': sub.points if sub else 0}
                                for sl, who, sub in w['found']]})
        if w.get('defense'):
            d = w['defense']
            new[-1]['defenses_that_would_have_won'] = f"{len(d['others']) - len(d['not_enough'])} of {len(d['others'])}"
    return awards.record(GACY, new)


def format_trophies(text):
    """
    Turns ['header', '👑 High score 👑', 'Ann with 150 points', ...] into a readable post:
    each trophy as a title with bullet points.
    """
    out = [text[0]]
    items = text[1:]
    for k in range(0, len(items) - 1, 2):
        title, line = items[k], items[k + 1]
        parts = title.split(' ')
        if len(parts) > 2 and parts[0] == parts[-1]:
            title = ' '.join(parts[:-1])          # '👑 High score 👑' -> '👑 High score'
        bullets = line if isinstance(line, list) else [x.strip() for x in line.split('. ') if x.strip()]
        out += ['', title.upper()] + [f'  • {x}' for x in bullets]
    return '\n'.join(out)


def get_trophies(league, week=None, recap=False):
    """
    Returns trophies for the highest score, lowest score, closest score, and biggest win.

    Parameters
    ----------
    league : object
        The league object for which the trophies are to be returned
    week : int, optional
        The week for which the trophies are to be returned (default is current week)

    Returns
    -------
    str
        A string representing the trophies
    """
    if not week:
        week = league.current_week - 1

    matchups = _real_games(league.box_scores(week=week))
    low_score = 9999
    high_score = -1
    closest_score = 9999
    biggest_blowout = -1

    for i in matchups:
        if i.home_team != 0:
            if i.home_score > high_score:
                high_score = i.home_score
                high_team = i.home_team
            if i.home_score < low_score:
                low_score = i.home_score
                low_team = i.home_team
        if i.away_team != 0:
            if i.away_score > high_score:
                high_score = i.away_score
                high_team = i.away_team
            if i.away_score < low_score:
                low_score = i.away_score
                low_team = i.away_team

        if i.away_team != 0 and i.home_team != 0:
            if i.away_score - i.home_score != 0 and \
                    abs(i.away_score - i.home_score) < closest_score:
                closest_score = abs(i.away_score - i.home_score)
                if i.away_score - i.home_score < 0:
                    close_winner = i.home_team
                    close_loser = i.away_team
                else:
                    close_winner = i.away_team
                    close_loser = i.home_team
            if abs(i.away_score - i.home_score) > biggest_blowout:
                biggest_blowout = abs(i.away_score - i.home_score)
                if i.away_score - i.home_score < 0:
                    ownerer = i.home_team
                    blown_out = i.away_team
                else:
                    ownerer = i.away_team
                    blown_out = i.home_team

    if (recap):
        return util.owner_name(high_team), util.owner_name(low_team), util.owner_name(blown_out), util.owner_name(close_winner)

    high_score_str = ['👑 High score 👑']+['%s with %.2f points' % (util.owner_name(high_team), high_score)]
    low_score_str = ['💩 Low score 💩']+['%s with %.2f points' % (util.owner_name(low_team), low_score)]
    close_score_str = ['😅 Close win 😅']+['%s barely beat %s by %.2f points' %
                                         (util.owner_name(close_winner), util.owner_name(close_loser), closest_score)]
    blowout_str = ['😱 Blow out 😱']+['%s blew out %s by %.2f points' % (util.owner_name(ownerer), util.owner_name(blown_out), biggest_blowout)]

    text = ['🏆 TROPHIES OF THE WEEK'] + high_score_str + low_score_str + blowout_str + close_score_str + \
        get_lucky_trophy(league, week) + get_achievers_trophy(league, week) + optimal_team_scores(league, week)
    text += get_missing_person_trophy(league, week)
    return format_trophies(text)


def _completed_weeks(league):
    """
    Returns the number of finished regular-season weeks.

    Parameters
    ----------
    league : object
        The league object.

    Returns
    -------
    int
        How many regular-season weeks have been played.
    """
    return max(0, min(league.current_week - 1, league.settings.reg_season_count))


def _weekly_results(league, weeks):
    """
    Builds each team's score, opponent score and result for every played week, skipping byes.

    Parameters
    ----------
    league : object
        The league object.
    weeks : int
        Number of weeks to include, starting from week 1.

    Returns
    -------
    dict
        {team: [(week_index, score, opponent_score), ...]}
    """
    results = {team: [] for team in league.teams}
    for team in league.teams:
        for w in range(weeks):
            if w >= len(team.schedule) or w >= len(team.scores):
                continue
            opponent = team.schedule[w]
            if opponent is team or opponent is None:
                continue
            score = team.scores[w]
            opp_score = opponent.scores[w]
            if score is None or opp_score is None:
                continue
            results[team].append((w, score, opp_score))
    return results


def _season_averages(results):
    """Returns each team's average weekly score from the output of _weekly_results."""
    return {team: (sum(s for _, s, _ in games) / len(games)) for team, games in results.items() if games}


def get_luck_report(league):
    """
    Compares each team's actual record with its expected wins: how often its weekly score
    would have beaten every other team that week. A big positive gap means a lucky schedule.

    Parameters
    ----------
    league : object
        The league object.

    Returns
    -------
    str
        The luck report, or an empty string before any games are played.
    """
    weeks = _completed_weeks(league)
    if weeks < 1:
        return ''
    results = _weekly_results(league, weeks)

    expected = {team: 0.0 for team in league.teams}
    actual = {team: [0, 0, 0] for team in league.teams}
    for w in range(weeks):
        week_scores = [(team, s) for team, games in results.items() for gw, s, _ in games if gw == w]
        if len(week_scores) < 2:
            continue
        for team, score in week_scores:
            beat = sum(1 for other, s in week_scores if other is not team and s < score)
            tied = sum(1 for other, s in week_scores if other is not team and s == score)
            expected[team] += (beat + 0.5 * tied) / (len(week_scores) - 1)

    for team, games in results.items():
        for _, score, opp_score in games:
            if score > opp_score:
                actual[team][0] += 1
            elif score < opp_score:
                actual[team][1] += 1
            else:
                actual[team][2] += 1

    rows = []
    for team in league.teams:
        wins, losses, ties = actual[team]
        luck = round(wins + 0.5 * ties - expected[team], 1) or 0.0
        rows.append((luck, team, wins, losses, ties))
    rows.sort(key=lambda r: r[0], reverse=True)

    text = [f'🍀 LUCK REPORT', f'Record vs expected wins, through Week {weeks}']
    for pos, (luck, team, wins, losses, ties) in enumerate(rows, start=1):
        record = f'{wins}-{losses}' + (f'-{ties}' if ties else '')
        emoji = ''
        if pos == 1 and luck >= 1:
            emoji = ' 🍀'
        elif pos == len(rows) and luck <= -1:
            emoji = ' 💀'
        text += ['', f'▶️ {pos}. {util.owner_name(team)} · {record}{emoji}',
                 f'  • Expected {expected[team]:.1f} wins · {luck:+.1f} luck']
    return '\n'.join(text)


def get_strength_of_schedule(league):
    """
    Ranks teams by how tough their remaining regular-season opponents are, using each
    opponent's season scoring average. Also shows how tough their schedule has been so far.

    Parameters
    ----------
    league : object
        The league object.

    Returns
    -------
    str
        The strength of schedule report, or an empty string if no regular-season games remain
        or none have been played.
    """
    weeks = _completed_weeks(league)
    reg_season = league.settings.reg_season_count
    if weeks < 1 or weeks >= reg_season:
        return ''
    averages = _season_averages(_weekly_results(league, weeks))
    if not averages:
        return ''

    rows = []
    for team in league.teams:
        played = [averages[team.schedule[w]] for w in range(min(weeks, len(team.schedule)))
                  if team.schedule[w] is not team and team.schedule[w] in averages]
        remaining = [averages[team.schedule[w]] for w in range(weeks, min(reg_season, len(team.schedule)))
                     if team.schedule[w] is not team and team.schedule[w] in averages]
        if not remaining:
            continue
        played_avg = sum(played) / len(played) if played else 0
        rows.append((sum(remaining) / len(remaining), played_avg, team))
    if not rows:
        return ''
    rows.sort(key=lambda r: r[0])

    text = ['📅 STRENGTH OF SCHEDULE', 'Easiest remaining schedule first']
    for pos, (remaining_avg, played_avg, team) in enumerate(rows, start=1):
        emoji = ' 😬' if pos == len(rows) else ''
        text += ['', f'▶️ {pos}. {util.owner_name(team)}{emoji}',
                 f'  • Remaining opponents avg {remaining_avg:.1f} · so far {played_avg:.1f}']
    return '\n'.join(text)


def get_form_report(league, recent_weeks=3, threshold=10):
    """
    Compares each team's average over the last few weeks with its season average.

    Parameters
    ----------
    league : object
        The league object.
    recent_weeks : int, optional
        How many recent weeks count as current form (default 3).
    threshold : float, optional
        Points above or below the season average to be marked hot or cold (default 10).

    Returns
    -------
    str
        The form report, or an empty string until there are more played weeks than recent_weeks.
    """
    weeks = _completed_weeks(league)
    if weeks <= recent_weeks:
        return ''
    results = _weekly_results(league, weeks)

    rows = []
    for team, games in results.items():
        if not games:
            continue
        season_avg = sum(s for _, s, _ in games) / len(games)
        recent = [s for w, s, _ in games if w >= weeks - recent_weeks]
        if not recent:
            continue
        recent_avg = sum(recent) / len(recent)
        rows.append((recent_avg, round(recent_avg - season_avg, 1) or 0.0, team))
    rows.sort(key=lambda r: r[0], reverse=True)

    text = ['🔥 WHO\'S HOT & WHO\'S NOT 🧊', f'Average points over the last {recent_weeks} weeks']
    for recent_avg, diff, team in rows:
        emoji = ' 🔥' if diff >= threshold else ' 🧊' if diff <= -threshold else ''
        text += ['', f'▶️ {util.owner_name(team)} · {recent_avg:.1f}{emoji}',
                 f'  • {diff:+.1f} vs their season average']
    return '\n'.join(text)


def last_place_odds(league, simulations=10000):
    """
    Estimates each team's chance of finishing last in the regular season by playing out
    the remaining schedule many times.

    Each simulated season starts by drawing how good each team "really" is around its
    season average (pulled toward the league average, more so early in the season), since
    a few weeks of scores is a small sample. Each simulated week, a team then scores a
    random amount around that, with the league's typical week-to-week spread. Last place
    is the fewest wins, then the fewest points.

    Parameters
    ----------
    league : object
        The league object.
    simulations : int, optional
        How many seasons to simulate (default 10000).

    Returns
    -------
    list
        [(team, chance_of_last, wins, losses, ties), ...] sorted most likely first, or an
        empty list before any games are played or after the regular season.
    """
    weeks = _completed_weeks(league)
    reg_season = league.settings.reg_season_count
    if weeks < 1 or league.current_week - 1 > reg_season:
        return []
    results = _weekly_results(league, weeks)
    teams = [t for t in league.teams if results.get(t)]
    if len(teams) < 2:
        return []

    wins, losses, ties, points = {}, {}, {}, {}
    for team in teams:
        games = results[team]
        wins[team] = sum(1 for _, s, o in games if s > o)
        losses[team] = sum(1 for _, s, o in games if s < o)
        ties[team] = sum(1 for _, s, o in games if s == o)
        points[team] = sum(s for _, s, _ in games)

    all_scores = [s for t in teams for _, s, _ in results[t]]
    league_avg = statistics.mean(all_scores)
    # Shrink each team's average toward the league's so a hot or cold start isn't overrated.
    shrink = 3
    mean = {t: (points[t] + shrink * league_avg) / (len(results[t]) + shrink) for t in teams}
    spread = [s - statistics.mean([x for _, x, _ in results[t]]) for t in teams for _, s, _ in results[t]]
    sd = max(statistics.pstdev(spread) if len(spread) > 1 else 0, 15.0)
    # How unsure we are of each team's true average after the games played so far.
    mean_sd = {t: sd / (len(results[t]) + shrink) ** 0.5 for t in teams}

    remaining = []
    for w in range(weeks, reg_season):
        games = set()
        for team in teams:
            if w < len(team.schedule):
                opp = team.schedule[w]
                if opp is not team and opp in mean:
                    games.add(frozenset((team, opp)))
        remaining.append([tuple(g) for g in games])

    rng = random.Random(f'{league.current_week}-{len(teams)}')
    last_counts = {t: 0 for t in teams}
    for _ in range(simulations):
        true_mean = {t: rng.gauss(mean[t], mean_sd[t]) for t in teams}
        sim_wins = {t: wins[t] + 0.5 * ties[t] for t in teams}
        sim_points = dict(points)
        for games in remaining:
            for a, b in games:
                sa, sb = rng.gauss(true_mean[a], sd), rng.gauss(true_mean[b], sd)
                sim_points[a] += sa
                sim_points[b] += sb
                if sa > sb:
                    sim_wins[a] += 1
                else:
                    sim_wins[b] += 1
        last = min(teams, key=lambda t: (sim_wins[t], sim_points[t]))
        last_counts[last] += 1

    odds = [(t, last_counts[t] / simulations, wins[t], losses[t], ties[t]) for t in teams]
    odds.sort(key=lambda r: (-r[1], r[2] + 0.5 * r[4], points[r[0]]))
    return odds


def get_clown_watch(league, count=3):
    """
    Lists the teams most likely to finish last in the regular season.

    Parameters
    ----------
    league : object
        The league object.
    count : int, optional
        How many teams to list (default 3).

    Returns
    -------
    str
        The Clown Watch report, or an empty string before any games are played or after
        the regular season.
    """
    odds = last_place_odds(league)
    if not odds:
        return ''
    text = ['🤡 CLOWN WATCH 🤡', 'Most likely to finish last']
    for pos, (team, chance, wins, losses, ties) in enumerate(odds[:count], start=1):
        record = f'{wins}-{losses}' + (f'-{ties}' if ties else '')
        pct = '<1%' if 0 < chance < 0.005 else f'{chance:.0%}'
        text += ['', f'▶️ {pos}. {util.owner_name(team)} · {record}', f'  • {pct} chance of finishing last']
    return '\n'.join(text)
