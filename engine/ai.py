"""A small neural network that learns from trade profit or loss, plus the chart. Starts the engine."""
import math
import random
import threading

import windows  # installs every earlier screen and addition
import app
import brain
import mathfx
import monitor
import predict
import server
import structure

OLD_KEY, KEY = 'ml2:', 'nn:'
SIZE, HIDDEN = 220, 8
HOLD = 24       # candles before an undecided trade is closed
SURE = 0.2      # strength needed to act
RATE = 0.003


def new_state(sym):
    """Starts from the earlier model's weights so its learning is carried over."""
    old = server.load(OLD_KEY + sym).get('w') or [0.0] * 214
    rnd = random.Random(1)
    return {'w': [v / 2 for v in old] + [0.0] * 6, 'v': [0.0] * HIDDEN,
            'W': [[rnd.uniform(-0.05, 0.05) for _ in range(SIZE)] for _ in range(HIDDEN)],
            'pending': [], 'scores': [], 'hits': [], 't': 0}


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def think(m, x):
    h = [math.tanh(dot(row, x)) for row in m['W']]
    return math.tanh(dot(m['w'], x) + dot(m['v'], h)), h


def learn(m, x, result):
    q, h = think(m, x)
    g = RATE * (result - q) * (1 - q * q)
    for n, row in enumerate(m['W']):
        gh = g * m['v'][n] * (1 - h[n] * h[n])
        m['W'][n] = [w + gh * v for w, v in zip(row, x)]
    m['v'] = [v + g * a for v, a in zip(m['v'], h)]
    m['w'] = [w + g * v for w, v in zip(m['w'], x)]


def settle(m, candle, spread):
    """Scores earlier opinions once the market shows what a trade would have made (in R)."""
    waiting = []
    for p in m['pending']:
        entry, dist, x, q, age = p
        up, down = candle[2] >= entry + dist, candle[3] <= entry - dist
        if not (up or down or age + 1 >= HOLD):
            p[4] += 1
            waiting.append(p)
            continue
        result = 0 if up and down else 1 if up else -1 if down else max(-1, min(1, (candle[4] - entry) / dist))
        if abs(q) > SURE:
            net = (result if q > 0 else -result) - spread / dist
            m['scores'] = (m['scores'] + [round(net, 3)])[-300:]
            m['hits'] = (m['hits'] + [int(net > 0)])[-300:]
        learn(m, x, result)
    m['pending'] = waiting


def step(sym):
    with server.LOCK:
        c = server.candles(sym, 3000)
        m = server.load(KEY + sym)
        if 'W' not in m:
            m = new_state(sym)
    for i in range(brain.WARMUP, len(c)):
        if c[i][0] <= m['t']:
            continue
        settle(m, c[i], server.SPREAD.get(sym, 0))
        window = c[i - brain.WARMUP:i + 1]
        fresh = i == len(c) - 1
        x = [max(-3, min(3, v)) / 3 for v in brain.features(window)]
        x += [predict.flow(sym) if fresh else 0] + (predict.option_inputs(sym) if fresh else [0] * 6)
        x += mathfx.features(window) + [1] + structure.features(window)
        q = think(m, x)[0]
        dist = brain.atr14(c, i) * 1.5
        if dist > 0:
            m['pending'].append([c[i][4], dist, [round(v, 3) for v in x], q, 0])
        m['t'], m['q'], m['p'] = c[i][0], q, (q + 1) / 2
    with server.LOCK:
        server.save(KEY + sym, m)


def average(m):
    s = m.get('scores', [])
    return sum(s) / len(s) if s else 0


def proven(m):
    return len(m.get('scores', [])) >= 200 and average(m) > 0.05


def trade(sym, spread):
    """Call with server.LOCK held."""
    m, s = server.load(KEY + sym), server.load(sym)
    c = server.candles(sym, 20)
    q = m.get('q', 0)
    if not c or m.get('t') != c[-1][0] or s.get('traded') == c[-1][0] or s['open']:
        return 'NONE'
    dist = brain.atr14(c, len(c) - 1) * 1.5
    if abs(q) <= SURE or not proven(m) or dist < 5 * spread:
        return 'NONE'
    side, price = 1 if q > 0 else -1, c[-1][4]
    s['traded'] = c[-1][0]
    s['open'] = {'side': side, 'rr': 1, 'sl': price - side * dist, 'tp': price + side * dist}
    server.save(sym, s)
    return f"{'BUY' if side > 0 else 'SELL'},{dist:.6f},{dist:.6f},{max(0.25, min(1, average(m) * 5)):.2f}"


def view(sym):
    with server.LOCK:
        m = server.load(KEY + sym)
    q = m.get('q', 0)
    lean = 'BUY' if q > SURE else 'SELL' if q < -SURE else 'WAIT'
    return (f"<p>Model opinion: <b>{lean}</b> ({q:+.2f})<br>Average result of its sure calls: {average(m):+.3f}R "
            f"over {len(m.get('scores', []))}<br>Allowed to trade: {'yes' if proven(m) else 'no, needs +0.05R over 200'}</p>")


def chart_window(show):
    def window():
        out = '<p>' + ''.join(f'<a class=b style="background:#80d8ff" href="/w/{n}">{label}</a>' for n, label in
                              (('chart-near', 'zoom in'), ('chart', 'normal'), ('chart-far', 'zoom out'))) + '</p>'
        for sym in list(server.SPREAD):
            with server.LOCK:
                c = server.candles(sym, 400)
                s = server.load(sym)
            f = predict.LIVE.get(sym)
            if f and c and f['t'] > c[-1][0]:
                c = list(c) + [(f['t'], f['o'], f['h'], f['l'], f['c'], f['v'])]
            out += f'<h3>{sym}</h3>' + structure.chart(list(c), show, s['open']) + view(sym)
        return out + '<p>Yellow EMA 20, blue EMA 50. Green/red bands: reversal areas. R: liquidity sweep.</p>'
    return window


def signal(sym):
    """Indicator rules no longer open trades; open trades still close as before."""
    out = app.signal(sym)
    if out != 'NONE':
        s = server.load(sym)
        s['open'] = None
        server.save(sym, s)
    return 'NONE'


predict.KEY, predict.step, predict.view = KEY, step, view
app.plain_trade = trade
server.signal = signal
windows.JOBS.pop('learn')
for name in ('strategy', 'model'):
    windows.WINDOWS.pop(name)
windows.WINDOWS.update({'chart': chart_window(80), 'chart-near': chart_window(40), 'chart-far': chart_window(200)})
LINKS = [('summary', '/'), ('chart', '/w/chart')] + [
    (k, '/w/' + k) for k in windows.WINDOWS if not k.startswith('chart')]
windows.BAR = windows.CSS + '<p>' + ''.join(
    f'<a class=b style="background:{c}" href="{u}">{n}</a>' for (n, u), c in zip(LINKS, windows.COLOURS)) + '</p>'

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
