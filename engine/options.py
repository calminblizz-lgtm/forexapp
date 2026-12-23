"""Delayed CBOE ETF options as a proxy for gold and FX option positioning."""
import datetime
import json
import time
import urllib.request

URL = 'https://cdn.cboe.com/api/global/delayed_quotes/options/{}.json'
# pair: (ETF, direction). FXY rises when USDJPY falls.
MAP = {'XAU': ('GLD', 1), 'EURUSD': ('FXE', 1), 'GBPUSD': ('FXB', 1), 'USDJPY': ('FXY', -1)}
DATA = {}
ERRORS = {}


def read(etf):
    req = urllib.request.Request(URL.format(etf), headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30) as res:
        d = json.load(res)['data']
    spot, today, rows = d['current_price'], datetime.date.today(), []
    for o in d['options']:
        code = o['option']
        days = (datetime.datetime.strptime(code[-15:-9], '%y%m%d').date() - today).days
        if 7 <= days <= 45:
            rows.append(dict(o, side=code[-9]))

    def iv(side, delta):
        good = [o for o in rows if o['side'] == side and o['iv'] > 0]
        return min(good, key=lambda o: abs(abs(o['delta']) - delta))['iv']

    def total(key):
        return sum(o[key] * o['open_interest'] * 100 for o in rows)

    gex = sum(o['gamma'] * o['open_interest'] * (1 if o['side'] == 'C' else -1) for o in rows) * spot * spot
    gross = sum(abs(o['delta']) * o['open_interest'] for o in rows) or 1
    return {'IV': (iv('C', 0.5) + iv('P', 0.5)) / 2, 'IV skew (25d put-call)': iv('P', 0.25) - iv('C', 0.25),
            'Gamma exposure': gex, 'Net delta ratio': sum(o['delta'] * o['open_interest'] for o in rows) / gross,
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


def run():
    while True:
        for etf, _ in MAP.values():
            try:
                DATA[etf] = read(etf)
                ERRORS.pop(etf, None)
            except Exception as e:
                ERRORS[etf] = str(e)
                DATA.pop(etf, None)
        time.sleep(900)
