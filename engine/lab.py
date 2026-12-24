"""Scalper factory: invent, test, forward test on live prices, keep or delete.

Target and stop are both one average candle range, so a win rate cannot be faked with a
tiny target and a huge stop. Only scalpers winning 70% of their last 30 live tests trade on MT5.
"""
import html
import random
import sys
import threading
import time

import keeper

keeper.restore()  # before the database is opened

import brain
import mathfx
import server
import structure

GOAL, NEEDED, HOLD, POOL = 0.70, 30, 20, 10
PAIRS = ('XAUUSD', 'USDJPY')
NAMES = ['trend', 'break up', 'break down', 'room to high', 'room to low', 'sweep'] + mathfx.NAMES + [
    '3-candle move', '10-candle move', 'upper wick', 'lower wick', 'candle body', 'volume']
CACHE, PRICE, FLOW = {}, {}, {}


def inputs(c):
    """c: 101 closed candles. Returns (values, average candle range)."""
    atr = brain.atr14(c, len(c) - 1) or 1e-9
    _, o, h, l, close, v = c[-1]
    size = (h - l) or 1e-9
    volume = sum(r[5] for r in c) / len(c) or 1
    x = structure.features(c) + mathfx.features(c) + [
        (close - c[-4][4]) / atr, (close - c[-11][4]) / atr, (h - max(o, close)) / size,
        (min(o, close) - l) / size, (close - o) / atr, v / volume]
    return [round(a, 3) for a in x], atr


def history(sym):
    with server.LOCK:
        c = list(server.candles(sym, 2500))
    seen = CACHE.setdefault(sym, {})
    rows = []
    for i in range(100, len(c)):
        if c[i][0] not in seen:
            seen[c[i][0]] = inputs(c[i - 100:i + 1])
        rows.append((seen[c[i][0]], c[i]))
    return rows


def outcomes(rows, side, spread):
    """For an entry at each candle: (won, exit index). Ties and time-outs in loss count as losses."""
    out = []
    for i, ((_, atr), k) in enumerate(rows):
        entry = k[4] + (spread if side > 0 else 0)
        result = None
        for j in range(i + 1, min(i + 1 + HOLD, len(rows))):
            _, _, h, l, close, _ = rows[j][1]
            if side < 0:
                h, l, close = h + spread, l + spread, close + spread
            if (l <= entry - atr) if side > 0 else (h >= entry + atr):
                result = (False, j)
            elif (h >= entry + atr) if side > 0 else (l <= entry - atr):
                result = (True, j)
            elif j == i + HOLD:
                result = ((close - entry) * side > 0, j)
            if result:
                break
        out.append(result)
    return out


def matches(rules, x):
    return all((x[i] > level) == above for i, above, level in rules)


def test(rules, rows, results, start, end):
    wins = total = free = 0
    for i in range(start, end):
        if i >= free and results[i] and results[i][1] < end and matches(rules, rows[i][0][0]):
            won, free = results[i]
            wins += won
            total += 1
    return (wins / total if total else 0), total


def rule(rows):
    i = random.randrange(len(NAMES))
    return [i, random.random() < 0.5, random.choice(rows)[0][0][i]]


def state(sym):
    s = server.load('lab:' + sym)
    if 'pool' not in s:
        s = {'pool': [], 'tried': 0, 'deleted': 0, 'seen': 0}
    return s


def invent(sym):
    rows = history(sym)
    if len(rows) < 500:
        return
    spread, cut = server.SPREAD.get(sym, 0), int(len(rows) * 0.7)
    results = {side: outcomes(rows, side, spread) for side in (1, -1)}
    best = [(random.choice((1, -1)), [rule(rows), rule(rows)]) for _ in range(80)]
    tried = 0
    for _ in range(5):  # keep the best, change them, try again
        scored = []
        for side, rules in best:
            rate, n = test(rules, rows, results[side], 0, cut)
            tried += 1
            scored.append((rate if n >= 30 else 0, side, rules))
        scored.sort(key=lambda a: -a[0])
        best = [(side, rules) for _, side, rules in scored[:20]]
        for side, rules in best[:20]:
            for _ in range(2):
                child = [list(r) for r in rules]
                if len(child) < 3 and random.random() < 0.5:
                    child.append(rule(rows))
                else:
                    child[random.randrange(len(child))] = rule(rows)
                best.append((side, child))
    found = []
    for side, rules in best:
        rate, n = test(rules, rows, results[side], 0, cut)
        unseen, m = test(rules, rows, results[side], cut, len(rows))
        if n >= 30 and m >= 15 and rate >= 0.62 and unseen >= GOAL:
            found.append({'side': side, 'rules': rules, 'past': rate, 'unseen': unseen, 'live': [], 'open': None})
    with server.LOCK:
        s = state(sym)
        s['tried'] += tried
        for new in found:
            if len(s['pool']) < POOL and all(p['rules'] != new['rules'] for p in s['pool']):
                s['pool'].append(new)
        server.save('lab:' + sym, s)


def factory():
    while True:
        for sym in list(server.SPREAD):
            if any(p in sym for p in PAIRS):
                try:
                    invent(sym)
                except Exception as e:
                    print(sym, 'factory error:', e)
        time.sleep(60)


def rate(p):
    last = p['live'][-NEEDED:]
    return sum(last) / len(last) if last else 0


def proven(p):
    return len(p['live']) >= NEEDED and rate(p) >= GOAL


def tick(sym, f_time, bid, ask):
    """Live forward test. Called with server.LOCK held. Returns an order for the EA or NONE."""
    s, order = state(sym), 'NONE'
    for p in s['pool']:
        t = p['open']
        if not t:
            continue
        move = ((bid if p['side'] > 0 else ask) - t['entry']) * p['side']
        if abs(move) >= t['atr'] or time.time() > t['until']:
            p['live'] = (p['live'] + [int(move > 0)])[-100:]
            p['open'] = None
    keep = [p for p in s['pool'] if not (len(p['live']) >= 15 and rate(p) < 0.5 or
                                         len(p['live']) >= NEEDED and rate(p) < 0.6)]
    s['deleted'] += len(s['pool']) - len(keep)
    s['pool'] = keep
    c = list(server.candles(sym, 101))
    tf = int(sym.rsplit('_', 1)[1])
    if len(c) == 101 and c[-1][0] != s['seen'] and f_time - c[-1][0] <= 2 * tf:
        s['seen'] = c[-1][0]
        x, atr = inputs(c)
        for p in sorted(keep, key=rate, reverse=True):
            side = p['side']
            # order flow has no history, so it can only veto a live entry
            if p['open'] or atr < 3 * (ask - bid) or FLOW.get(sym, 0) * side < -0.3 or not matches(p['rules'], x):
                continue
            p['open'] = {'entry': ask if side > 0 else bid, 'atr': atr, 'until': time.time() + HOLD * tf}
            if proven(p) and order == 'NONE':
                order = f"{'BUY' if side > 0 else 'SELL'},{atr:.6f},{atr:.6f},1.00"
                print(sym, 'order:', order)
    server.save('lab:' + sym, s)
    return order


plain_post = server.Handler.do_POST
UP = {}  # sym: [candle time, last price, buys, sells]


def do_POST(self):
    if self.path != '/live':
        return plain_post(self)
    if self.headers.get('X-Token', '') != server.TOKEN:
        return self.reply(403, 'NONE')
    lines = self.rfile.read(int(self.headers['Content-Length'])).decode().strip('\0\r\n ').splitlines()
    sym = '_'.join(lines[0].split(','))
    t, _, _, _, close, _, bid, ask = [float(a) for a in lines[1].split(',')]
    u = UP.get(sym)
    if not u or u[0] != t:
        u = UP[sym] = [t, close, 0, 0]
    u[2] += close > u[1]
    u[3] += close < u[1]
    u[1] = close
    FLOW[sym] = (u[2] - u[3]) / ((u[2] + u[3]) or 1)
    PRICE[sym] = (bid, time.time())
    allowed = any(p in sym for p in PAIRS)
    with server.LOCK:
        self.reply(200, tick(sym, t, bid, ask) if allowed else 'NONE')


def words(p):
    return ' and '.join(f"{NAMES[i]} {'above' if a else 'not above'} {v:g}" for i, a, v in p['rules'])


def page():
    out = '<h2 style="color:#ffd740">Scalper factory</h2><p>Goal: 70% of the last 30 live tests</p>'
    for sym in [k for k in list(server.SPREAD) if any(p in k for p in PAIRS)]:
        with server.LOCK:
            s = state(sym)
        price = PRICE.get(sym)
        live = f'{price[0]} ({time.time() - price[1]:.0f}s ago)' if price else 'waiting for the EA'
        out += (f'<h3 style="color:#40c4ff">{sym}</h3><p>Live price: {live}<br>Tried {s["tried"]}, deleted '
                f'after live testing {s["deleted"]}, testing {len(s["pool"])}</p>')
        for p in sorted(s['pool'], key=rate, reverse=True):
            status = '<b style="color:#00e676">TRADING</b>' if proven(p) else '<b style="color:#ffab40">TESTING</b>'
            out += (f'<div style="border:1px solid #555;border-radius:8px;padding:8px;margin:6px 0">{status} '
                    f"{'BUY' if p['side'] > 0 else 'SELL'} when {html.escape(words(p))}<br>Past {100 * p['past']:.0f}%, "
                    f"unseen {100 * p['unseen']:.0f}%, <b>live {sum(p['live'][-NEEDED:])}/{len(p['live'][-NEEDED:])}</b>"
                    f"{', trade open' if p['open'] else ''}</div>")
    return out if server.SPREAD else out + '<p>Waiting for candles from MT5.</p>'


def do_GET(self):
    if self.client_address[0] != '127.0.0.1':
        return self.reply(403, 'local only')
    if self.path == '/data':
        return self.reply(200, page(), 'text/html')
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<noscript><meta http-equiv=refresh content=5></noscript>'
               '<body style="font-family:sans-serif;background:#111827;color:#eee">' + page() +
               '<script>async function u(){try{const r=await fetch("/data");if(r.ok)document.body.innerHTML='
               'await r.text()}catch(e){}setTimeout(u,1000)}setTimeout(u,1000)</script>', 'text/html')


plain_error = server.ThreadingHTTPServer.handle_error


def handle_error(self, request, client_address):
    if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
        plain_error(self, request, client_address)


server.signal = lambda sym: 'NONE'  # closed candles are only stored
server.Handler.do_POST, server.Handler.do_GET = do_POST, do_GET
server.Handler.log_message = lambda *args: None
server.ThreadingHTTPServer.handle_error = handle_error

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Scalper factory running. Open the forexapp app.')
    for job in (factory, keeper.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
