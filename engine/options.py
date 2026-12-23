"""GLD options from Alpaca (free indicative feed) as a proxy for gold.

Put your Alpaca paper API key on line 1 and the secret on line 2 of ~/.forexapp_alpaca
Run this file on its own to test the connection.
"""
import datetime
import json
import os
import time
import urllib.parse
import urllib.request

KEY_FILE = os.path.expanduser('~/.forexapp_alpaca')
DATA_URL = 'https://data.alpaca.markets'
TRADE_URL = 'https://paper-api.alpaca.markets'
MAP = {'XAU': ('GLD', 1)}
DATA = {}
ERRORS = {}


def get(url, params):
    if not os.path.exists(KEY_FILE):
        raise RuntimeError('add your Alpaca keys to ~/.forexapp_alpaca')
    with open(KEY_FILE) as fh:
        key, secret = fh.read().split()[:2]
    req = urllib.request.Request(url + '?' + urllib.parse.urlencode(params),
                                 headers={'APCA-API-KEY-ID': key, 'APCA-API-SECRET-KEY': secret})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def pages(url, params):
    while True:
        d = get(url, params)
        yield d
        if not d.get('next_page_token'):
            return
        params = dict(params, page_token=d['next_page_token'])


def read(etf):
    today = datetime.date.today()
    span = {'expiration_date_gte': str(today + datetime.timedelta(7)),
            'expiration_date_lte': str(today + datetime.timedelta(45))}
    spot = get(f'{DATA_URL}/v2/stocks/{etf}/trades/latest', {'feed': 'iex'})['trade']['p']
    interest = {}
    for d in pages(f'{TRADE_URL}/v2/options/contracts', dict(span, underlying_symbols=etf, limit=10000)):
        for c in d['option_contracts']:
            interest[c['symbol']] = float(c.get('open_interest') or 0)
    rows = []
    for d in pages(f'{DATA_URL}/v1beta1/options/snapshots/{etf}', dict(span, feed='indicative', limit=1000)):
        for code, snap in d['snapshots'].items():
            if snap.get('greeks') and snap.get('impliedVolatility'):
                rows.append(dict(snap['greeks'], iv=snap['impliedVolatility'], side=code[-9],
                                 oi=interest.get(code, 0)))

    def iv(side, delta):
        return min((o for o in rows if o['side'] == side), key=lambda o: abs(abs(o['delta']) - delta))['iv']

    def total(key):
        return sum(o[key] * o['oi'] * 100 for o in rows)

    gex = sum(o['gamma'] * o['oi'] * (1 if o['side'] == 'C' else -1) for o in rows) * spot * spot
    gross = sum(abs(o['delta']) * o['oi'] for o in rows) or 1
    return {'IV': (iv('C', 0.5) + iv('P', 0.5)) / 2, 'IV skew (25d put-call)': iv('P', 0.25) - iv('C', 0.25),
            'Gamma exposure': gex, 'Net delta ratio': sum(o['delta'] * o['oi'] for o in rows) / gross,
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
    for etf, _ in MAP.values():
        try:
            DATA[etf] = read(etf)
            ERRORS.pop(etf, None)
        except Exception as e:
            ERRORS[etf] = str(e)
            DATA.pop(etf, None)


def run():
    while True:
        refresh()
        time.sleep(900)


if __name__ == '__main__':
    refresh()
    print(DATA or ERRORS)
