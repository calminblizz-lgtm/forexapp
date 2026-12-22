"""Receives MT5 candles, learns in the background, returns signals, serves dashboard."""
import html
import json
import os
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import brain

HOME = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HOME, 'token.txt')
if not os.path.exists(TOKEN_FILE):
    with open(TOKEN_FILE, 'w') as fh:
        fh.write(secrets.token_hex(16))
with open(TOKEN_FILE) as fh:
    TOKEN = fh.read().strip()

DB = sqlite3.connect(os.path.join(HOME, 'data.db'), check_same_thread=False)
DB.execute('create table if not exists candles(sym text,t int,o real,h real,l real,c real,v real,primary key(sym,t))')
DB.execute('create table if not exists state(sym text primary key,json text)')
LOCK = threading.Lock()
SPREAD = {}


def load(sym):
    row = DB.execute('select json from state where sym=?', (sym,)).fetchone()
    return json.loads(row[0]) if row else {'strategy': None, 'paper': [], 'open': None, 'last': 0}


def save(sym, s):
    DB.execute('replace into state values(?,?)', (sym, json.dumps(s)))
    DB.commit()


def candles(sym, n):
    q = 'select t,o,h,l,c,v from candles where sym=? order by t desc limit ?'
    return DB.execute(q, (sym, n)).fetchall()[::-1]


def risk_percent(paper):
    """The AI picks low / medium / aggressive from recent paper results."""
    r = paper[-30:]
    if len(r) < 20 or sum(r) <= 0:
        return 0.25
    return 1.0 if sum(r) / len(r) > 0.3 else 0.5


def signal(sym):
    c = candles(sym, brain.WARMUP + 1)
    s = load(sym)
    if len(c) <= brain.WARMUP or c[-1][0] <= s['last']:
        return 'NONE'
    s['last'] = c[-1][0]
    p = s['open']
    if p:
        _, _, h, l, _, _ = c[-1]
        if (l <= p['sl']) if p['side'] > 0 else (h >= p['sl']):
            s['paper'].append(-1)
            s['open'] = None
        elif (h >= p['tp']) if p['side'] > 0 else (l <= p['tp']):
            s['paper'].append(p['rr'])
            s['open'] = None
    out = 'NONE'
    st = s['strategy']
    if st and not s['open'] and brain.matches(st, brain.features(c)):
        dist = brain.atr14(c, len(c) - 1) * st['sl']
        price, side = c[-1][4], st['side']
        s['open'] = {'side': side, 'rr': st['rr'], 'sl': price - side * dist,
                     'tp': price + side * dist * st['rr']}
        out = f"{'BUY' if side > 0 else 'SELL'},{dist:.6f},{dist * st['rr']:.6f},{risk_percent(s['paper'])}"
    save(sym, s)
    return out


def learn():
    done = {}
    while True:
        time.sleep(60)
        for sym, spread in list(SPREAD.items()):
            if time.time() - done.get(sym, 0) < 3600:
                continue
            with LOCK:
                c = candles(sym, 6000)
                old = load(sym)['strategy']
            found = brain.invent(c, spread, old)
            done[sym] = time.time()
            with LOCK:
                s = load(sym)
                s['strategy'] = found  # no validated edge means no trading
                save(sym, s)


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, text, kind='text/plain'):
        data = text.encode()
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != '/candles' or not secrets.compare_digest(self.headers.get('X-Token', ''), TOKEN):
            return self.reply(403, 'NONE')
        body = self.rfile.read(int(self.headers['Content-Length'])).decode().strip('\0\r\n ')
        lines = body.splitlines()
        sym, tf, spread = lines[0].split(',')
        key = f'{sym}_{tf}'
        rows = [[key] + [float(x) for x in line.split(',')] for line in lines[1:]]
        with LOCK:
            SPREAD[key] = float(spread)
            DB.executemany('replace into candles values(?,?,?,?,?,?,?)', rows)
            DB.commit()
            self.reply(200, signal(key))

    def do_GET(self):
        if self.client_address[0] != '127.0.0.1':
            return self.reply(403, 'local only')
        page = ('<meta name=viewport content="width=device-width"><meta http-equiv=refresh content=10>'
                '<body style="font-family:sans-serif;background:#111;color:#eee"><h2>forexapp</h2>')
        with LOCK:
            for sym in list(SPREAD):
                s = load(sym)
                st, r = s['strategy'], s['paper']
                info = f"edge {st['edge']:.2f}R on {st['trades']} unseen trades" if st else 'still learning, not trading'
                page += (f'<h3>{html.escape(sym)}</h3><p>{info}<br>paper trades: {len(r)}, total {sum(r):.1f}R'
                         f'<br>risk per trade: {risk_percent(r)}%</p>')
        self.reply(200, page if SPREAD else page + '<p>Waiting for MT5 candles.</p>', 'text/html')


if __name__ == '__main__':
    print('EA token:', TOKEN)
    threading.Thread(target=learn, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', 8000), Handler).serve_forever()
