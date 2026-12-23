"""Fetches Yahoo Finance USDJPY candles (learning and paper trades only). Gold comes from MT5."""
import json
import os
import time
import urllib.request

HOME = os.path.dirname(os.path.abspath(__file__))
PAIRS = {'USDJPY': 0.02}  # assumed spread
URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{}=X?interval=5m&range={}'


def fetch(pair, span):
    req = urllib.request.Request(URL.format(pair, span), headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30) as res:
        data = json.load(res)['chart']['result'][0]
    q = data['indicators']['quote'][0]
    rows = []
    for t, o, h, l, c, v in zip(data['timestamp'], q['open'], q['high'], q['low'], q['close'], q['volume']):
        if None not in (o, h, l, c) and t + 300 <= time.time():  # closed candles only
            # FX has no volume here; 1 gives equal weighting instead of dividing by zero
            rows.append(f'{t},{o},{h},{l},{c},{v or 1}')
    return rows


def send(pair, spread, rows):
    with open(os.path.join(HOME, 'token.txt')) as fh:
        token = fh.read().strip()
    body = '\n'.join([f'YAHOO_{pair},300,{spread}'] + rows).encode()
    req = urllib.request.Request('http://127.0.0.1:8000/candles', body, {'X-Token': token})
    urllib.request.urlopen(req, timeout=60).close()


if __name__ == '__main__':
    loaded = set()
    time.sleep(3)
    while True:
        for pair, spread in PAIRS.items():
            try:
                send(pair, spread, fetch(pair, '1d' if pair in loaded else '60d'))
                loaded.add(pair)
            except Exception as e:
                print(pair, 'source error:', e)
        time.sleep(300)
