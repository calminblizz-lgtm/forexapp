"""GLD options from MarketData.app (free plan: delayed) as a proxy for gold.

Put your API token in ~/.forexapp_marketdata
Run this file on its own to test the connection.
"""
import json
import os
import time
import urllib.request

TOKEN_FILE = os.path.expanduser('~/.forexapp_marketdata')
CACHE = os.path.expanduser('~/.forexapp_gold.json')
# about 30 days to expiry, strikes nearest the price; each contract costs one credit
URL = 'https://api.marketdata.app/v1/options/chain/GLD/?dte=30&strikeLimit=40'
MAP = {'XAU': ('GLD', 1)}
DATA = {}
ERRORS = {}


def download():
    """At most once a day; the saved copy is reused after restarts."""
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < 86400:
        with open(CACHE) as fh:
            return json.load(fh)
    if not os.path.exists(TOKEN_FILE):
        raise RuntimeError('add your token to ~/.forexapp_marketdata')
    with open(TOKEN_FILE) as fh:
        token = fh.read().strip()
    req = urllib.request.Request(URL, headers={'Authorization': 'Bearer ' + token, 'User-Agent': 'forexapp/1.0'})
    with urllib.request.urlopen(req, timeout=30) as res:
        d = json.load(res)
    if d.get('s') != 'ok':
        raise RuntimeError(d.get('errmsg') or 'no option data returned')
    with open(CACHE, 'w') as fh:
        json.dump(d, fh)
    return d


def read():
    d = download()
    keys = ('side', 'iv', 'delta', 'gamma', 'theta', 'vega', 'openInterest', 'underlyingPrice')
    rows = [dict(zip(keys, values)) for values in zip(*(d[k] for k in keys))]
    rows = [o for o in rows if None not in o.values() and o['iv'] > 0]
    if not rows:
        raise RuntimeError('the reply had no IV or Greeks')
    spot = rows[0]['underlyingPrice']

    def iv(side, delta):
        return min((o for o in rows if o['side'] == side), key=lambda o: abs(abs(o['delta']) - delta))['iv']

    def total(key):
        return sum(o[key] * o['openInterest'] * 100 for o in rows)

    gex = sum(o['gamma'] * o['openInterest'] * (1 if o['side'] == 'call' else -1) for o in rows) * spot * spot
    gross = sum(abs(o['delta']) * o['openInterest'] for o in rows) or 1
    return {'IV': (iv('call', 0.5) + iv('put', 0.5)) / 2,
            'IV skew (25d put-call)': iv('put', 0.25) - iv('call', 0.25),
            'Gamma exposure': gex, 'Net delta ratio': sum(o['delta'] * o['openInterest'] for o in rows) / gross,
            'Delta': total('delta'), 'Vega': total('vega'), 'Theta': total('theta')}


def lookup(sym):
    for pair, (etf, sign) in MAP.items():
        if pair in sym:
            return etf, sign, DATA.get(etf)
    return None, 1, None


def features(sym):
    _, sign, d = lookup(sym)
    if not d:
        return [0, 0, 0, 0]
    return [sign * d['IV skew (25d put-call)'] * 10, (d['IV'] - 0.15) * 5,
            1 if d['Gamma exposure'] > 0 else -1, sign * d['Net delta ratio']]


def refresh():
    try:
        DATA['GLD'] = read()
        ERRORS.pop('GLD', None)
    except Exception as e:
        ERRORS['GLD'] = str(e)
        DATA.pop('GLD', None)


def run():
    while True:
        refresh()
        time.sleep(3600)


if __name__ == '__main__':
    refresh()
    print(DATA or ERRORS)
