"""Predicts direction 6 candles ahead and corrects its weights after every result."""
import math
import secrets
import time

import brain
import mathfx
import options
import server

H = 6
SIZE = 214  # 200 indicators, 1 order flow, 6 options, 6 maths, 1 bias
KEY = 'ml2:'
LIVE = {}


def flow(sym):
    f = LIVE.get(sym)
    return (f['buy'] - f['sell']) / ((f['buy'] + f['sell']) or 1) if f else 0


def option_inputs(sym):
    _, _, d = options.lookup(sym)
    extra = [0, 0]
    if d:
        extra = [max(-1, min(1, d['Theta'] / (d['Vega'] or 1))), max(-1, min(1, d['Delta'] / 1e8))]
        extra[1] *= options.lookup(sym)[1]
    return options.features(sym) + extra


def step(sym):
    with server.LOCK:
        c = server.candles(sym, 3000)
        m = server.load(KEY + sym)
    w = m.setdefault('w', [0.0] * SIZE)
    pending, hits = m.setdefault('pending', []), m.setdefault('hits', [])
    done = m.get('t', 0)
    for i in range(brain.WARMUP, len(c)):
        t, close = c[i][0], c[i][4]
        if t <= done:
            continue
        if len(pending) >= H:  # learn from the prediction made H candles ago
            old_close, x, p = pending.pop(0)
            y = 1 if close > old_close else 0
            if abs(p - 0.5) > 0.1:
                hits.append(int((p > 0.5) == y))
                del hits[:-300]
            for k in range(SIZE):
                w[k] = w[k] * 0.9999 + 0.005 * (y - p) * x[k]
        window = c[i - brain.WARMUP:i + 1]
        x = [max(-3, min(3, v)) / 3 for v in brain.features(window)]
        fresh = i == len(c) - 1
        x += [flow(sym) if fresh else 0] + (option_inputs(sym) if fresh else [0] * 6)
        x += mathfx.features(window) + [1]
        z = sum(a * b for a, b in zip(w, x))
        p = 1 / (1 + math.exp(-max(-20, min(20, z))))
        pending.append([close, [round(v, 3) for v in x], p])
        m['t'], m['p'] = t, p
    with server.LOCK:
        server.save(KEY + sym, m)


def run():
    while True:
        for sym in list(server.SPREAD):
            try:
                step(sym)
            except Exception as e:
                print(sym, 'predict error:', e)
        time.sleep(5)


def proven(hits):
    return len(hits) >= 200 and sum(hits) / len(hits) >= 0.55


def risk(hits):
    """A tenth-to-twentieth Kelly stake for 1:1 reward, between 0.25% and 1%."""
    edge = 2 * sum(hits) / len(hits) - 1
    return max(0.25, min(1.0, edge * 5))


def trade(sym, spread):
    """Call with server.LOCK held. One signal per candle, only after the model has proved itself."""
    m, s = server.load(KEY + sym), server.load(sym)
    c = server.candles(sym, 20)
    p = m.get('p', 0.5)
    if not c or m.get('t') != c[-1][0] or s.get('traded') == c[-1][0] or s['open']:
        return 'NONE'
    dist = brain.atr14(c, len(c) - 1) * 1.5
    if abs(p - 0.5) <= 0.1 or not proven(m.get('hits', [])) or dist < 5 * spread:
        return 'NONE'
    side = 1 if p > 0.5 else -1
    price = c[-1][4]
    s['traded'] = c[-1][0]
    s['open'] = {'side': side, 'rr': 1, 'sl': price - side * dist, 'tp': price + side * dist}
    server.save(sym, s)
    return f"{'BUY' if side > 0 else 'SELL'},{dist:.6f},{dist:.6f},{risk(m['hits']):.2f}"


plain_post = server.Handler.do_POST


def do_POST(self):
    if self.path != '/live':
        return plain_post(self)
    if not secrets.compare_digest(self.headers.get('X-Token', ''), server.TOKEN):
        return self.reply(403, 'NONE')
    lines = self.rfile.read(int(self.headers['Content-Length'])).decode().strip('\0\r\n ').splitlines()
    sym, tf = lines[0].split(',')
    key = f'{sym}_{tf}'
    t, o, h, l, c, v, bid, ask = [float(x) for x in lines[1].split(',')]
    f = LIVE.get(key)
    if not f or f['t'] != t:
        f = LIVE[key] = {'t': t, 'buy': 0, 'sell': 0, 'c': c, 'v': v}
    added = max(0, v - f['v'])
    if c > f['c']:
        f['buy'] += added
    elif c < f['c']:
        f['sell'] += added
    f.update(o=o, h=h, l=l, c=c, v=v, seen=time.time())
    with server.LOCK:
        self.reply(200, trade(key, ask - bid))


server.Handler.do_POST = do_POST


def view(sym):
    with server.LOCK:
        m = server.load(KEY + sym)
        recent = server.candles(sym, 101)
    out, hits, f = '', m.get('hits', []), LIVE.get(sym)
    if f:
        out += (f"<p>Forming candle: O {f['o']} H {f['h']} L {f['l']} C {f['c']} ({int(time.time() - f['seen'])}s ago)"
                f"<br>Order flow estimate: {flow(sym):+.2f}</p>")
    if 'p' in m:
        rate = f'{100 * sum(hits) / len(hits):.1f}% of {len(hits)}' if hits else 'none yet'
        out += (f"<p>Chance price is higher in {H} candles: {100 * m['p']:.0f}%<br>Confident calls correct: {rate}"
                f"<br>Allowed to trade: {'yes' if proven(hits) else 'no, needs 55% over 200'}</p>")
    if len(recent) >= 101:
        out += '<p>' + '<br>'.join(f'{n}: {v:.3f}' for n, v in zip(mathfx.NAMES, mathfx.values(recent))) + '</p>'
    etf, _, d = options.lookup(sym)
    if d:
        out += f'<p>{etf} options (delayed)<br>' + '<br>'.join(f'{k}: {v:,.3f}' for k, v in d.items()) + '</p>'
    elif etf:
        out += f'<p>{etf} options: {options.ERRORS.get(etf, "waiting")[:80]}</p>'
    return out
