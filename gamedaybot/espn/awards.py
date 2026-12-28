"""
League award records that build up over time (starting with the John Wayne Gacy Award).

Saved in data/awards.json, which the scheduled workflow commits back to the repo after a post,
so every award is kept for future reference.
"""
import json
import os

AWARDS_FILE = os.environ.get('AWARDS_FILE') or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'data', 'awards.json')


def load():
    try:
        with open(AWARDS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(data):
    os.makedirs(os.path.dirname(AWARDS_FILE), exist_ok=True)
    with open(AWARDS_FILE, 'w') as f:
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write('\n')


def owner_ids(team):
    ids = [o.get('id') for o in (getattr(team, 'owners', None) or []) if o.get('id')]
    return ids


def same_person(entry, team, name):
    """Matches an award entry to a team by ESPN account (or by name when there are no ids)."""
    ids = set(owner_ids(team))
    if ids and set(entry.get('owner_ids') or []):
        return bool(ids & set(entry['owner_ids']))
    return entry.get('name') == name


def entries(award, before=None):
    """Award entries, oldest first; `before` = (year, week) keeps only earlier ones."""
    rows = sorted(load().get(award, []), key=lambda e: (e['year'], e['week']))
    if before:
        rows = [e for e in rows if (e['year'], e['week']) < tuple(before)]
    return rows


def record(award, new_entries):
    """Adds entries, skipping any already recorded for the same year, week and person."""
    if not new_entries:
        return False
    data = load()
    rows = data.setdefault(award, [])
    keys = {(e['year'], e['week'], e['name']) for e in rows}
    added = False
    for e in new_entries:
        if (e['year'], e['week'], e['name']) not in keys:
            rows.append(e)
            added = True
    if added:
        save(data)
    return added
