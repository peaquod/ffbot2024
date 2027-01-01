"""Fetches public half-PPR 12-team ADP (Fantasy Football Calculator) for 2022-2026. Posts nothing."""
import json, requests
out = {}
for year in range(2022, 2027):
    url = f'https://fantasyfootballcalculator.com/api/v1/adp/half-ppr?teams=12&year={year}&position=all'
    try:
        r = requests.get(url, timeout=30, headers={'User-Agent': 'Mozilla/5.0'})
        data = r.json()
        out[year] = {'meta': data.get('meta'), 'players': data.get('players', [])}
        print(year, r.status_code, len(out[year]['players']), out[year]['meta'])
    except Exception as e:
        print(year, 'failed', e)
        out[year] = {'error': str(e)}
json.dump(out, open('tmp_check/adp.json', 'w'))
