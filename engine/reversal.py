"""Predicts breakouts and reversals from structure, flow, options and maths. Starts the engine."""
import html
import math
import os
import random
import threading

import mode  # installs everything else
import account
import ai
import brain
import mathfx
import predict
import server
import structure
import windows

KEY = 'rv:'
AHEAD = 12  # candles allowed for a break or reversal to happen
FLOW = {}   # sym: {candle time: order flow as last seen}
GUIDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'FOREX_KNOWLEDGE.md')


def clip(v):
    return max(-1, min(1, v))


def inputs(sym, c, fresh):
    s = structure.analyse(c)
    atr = brain.atr14(c, len(c) - 1) or 1e-9
    t, o, h, l, close, v = c[-1]
    size = (h - l) or 1e-9
    volume = sum(r[5] for r in c[-100:]) / len(c[-100:])

    def zone(side):
        found = [z for z in s['zones'] if z[3] == side]
        return clip((close - (found[-1][1] + found[-1][2]) / 2) / atr / 5) if found else 0

    return (structure.features(c) + [zone(1), zone(-1), (h - max(o, close)) / size, (min(o, close) - l) / size,
            clip((close - o) / atr / 2), clip((close - c[-11][4]) / atr / 5), clip(v / (volume or 1) - 1),
            FLOW.get(sym, {}).get(t, 0)] + (predict.option_inputs(sym) if fresh else [0] * 6)
            + mathfx.features(c) + [1])


def chance(w, x):
    return 1 / (1 + math.exp(-max(-20, min(20, ai.dot(w, x)))))


def new_state(n):
    rnd = random.Random(1)
    return {'heads': [[0.0] * n for _ in range(3)], 'seen': [[], [], []], 'right': [[], [], []], 'watch': [],
            'w': [0.0] * (n + 3), 'v': [0.0] * ai.HIDDEN,
            'W': [[rnd.uniform(-0.05, 0.05) for _ in range(n + 3)] for _ in range(ai.HIDDEN)],
            'pending': [], 'scores': [], 'hits': [], 't': 0}


def resolve(m, candle):
    """Learns from what actually broke or reversed."""
    close, waiting = candle[4], []
    for e in m['watch']:
        e['age'] += 1
        if e['hi'] and close > e['hi']:
            e['up'] = 1
        if e['lo'] and close < e['lo']:
            e['down'] = 1
        move = (close - e['c']) * e['d']
        if e['rev'] is None and abs(move) >= 1.5 * e['a']:
            e['rev'] = int(move < 0)
        if e['age'] < AHEAD:
            waiting.append(e)
            continue
        results = (e['up'] if e['hi'] else None, e['down'] if e['lo'] else None, e['rev'])
        for k, y in enumerate(results):
            if y is None:
                continue
            error = y - chance(m['heads'][k], e['x'])
            m['heads'][k] = [w + 0.02 * error * v for w, v in zip(m['heads'][k], e['x'])]
            m['seen'][k] = (m['seen'][k] + [y])[-300:]
            if e['p'][k] > 0.6:
                m['right'][k] = (m['right'][k] + [y])[-200:]
    m['watch'] = waiting


def judge(sym, m, c, fresh):
    x = inputs(sym, c, fresh)
    p = [chance(w, x) for w in m['heads']]
    full = x + p
    return x, p, full, ai.think(m, full)[0]


def step(sym):
    with server.LOCK:
        c = server.candles(sym, 3000)
        m = server.load(KEY + sym)
    for i in range(brain.WARMUP, len(c)):
        t, close = c[i][0], c[i][4]
        if t <= m.get('t', 0):
            continue
        window = c[i - brain.WARMUP:i + 1]
        fresh = i == len(c) - 1
        if 'heads' not in m:
            m = new_state(len(inputs(sym, window, False)))
        ai.settle(m, c[i], server.SPREAD.get(sym, 0))
        resolve(m, c[i])
        x, p, full, q = judge(sym, m, window, fresh)
        atr, s = brain.atr14(c, i), structure.analyse(window)
        hi = s['high'][1] if s['high'] else None
        lo = s['low'][1] if s['low'] else None
        d = 1 if close >= c[i - 10][4] else -1
        if atr > 0:
            m['watch'].append({'c': close, 'a': atr, 'hi': hi, 'lo': lo, 'd': d, 'age': 0, 'up': 0, 'down': 0,
                               'rev': None, 'x': [round(v, 3) for v in x], 'p': p})
            m['pending'].append([close, atr * 1.5, [round(v, 3) for v in full], q, 0])
        m.update(t=t, q=q, p=(q + 1) / 2, now=p, levels=[hi, lo], trend=d)
    with server.LOCK:
        server.save(KEY + sym, m)


def opinion(sym, f):
    """The same judgement on the live forming candle, every 2 seconds."""
    old = account.THOUGHT.get(sym)
    if old and account.time.time() - old[0] < 2:
        return old[1], old[2]
    m = server.load(KEY + sym)
    c = list(server.candles(sym, brain.WARMUP + 1))
    c = [r for r in c if r[0] < f['t']][-brain.WARMUP:] + [(f['t'], f['o'], f['h'], f['l'], f['c'], f['v'])]
    if 'heads' not in m or len(c) <= brain.WARMUP:
        return 0, 0
    q, dist = judge(sym, m, c, True)[3], brain.atr14(c, len(c) - 1) * 1.5
    account.THOUGHT[sym] = (account.time.time(), q, dist)
    return q, dist


plain_view = ai.view


def view(sym):
    with server.LOCK:
        m = server.load(KEY + sym)
    if 'now' not in m:
        return '<p>Model is still reading the candles.</p>'
    hi, lo = m['levels']
    labels = (f'Break above {hi}' if hi else 'Break above (no level)',
              f'Break below {lo}' if lo else 'Break below (no level)',
              f"Reversal of the {'up' if m['trend'] > 0 else 'down'} move")
    rows = [('Prediction', 'Chance', 'Right when over 60%', 'Usual rate')]
    for k, label in enumerate(labels):
        right, seen = m['right'][k], m['seen'][k]
        rows.append((label, f"{100 * m['now'][k]:.0f}%", f'{sum(right)}/{len(right)}',
                     f'{100 * sum(seen) / len(seen):.0f}%' if seen else '-'))
    return windows.T(rows) + plain_view(sym)


plain_trade = predict.trade


def trade(sym, spread):
    seen = FLOW.setdefault(sym, {})
    seen[predict.LIVE[sym]['t']] = predict.flow(sym)
    while len(seen) > 50:
        del seen[min(seen)]
    return plain_trade(sym, spread)


def guide():
    with open(GUIDE, encoding='utf-8') as fh:
        return f'<pre style="white-space:pre-wrap">{html.escape(fh.read())}</pre>'


ai.KEY = predict.KEY = KEY
predict.step, predict.view, predict.trade = step, view, trade
ai.view, account.opinion = view, opinion
structure.ema = lambda values, n: []  # no moving averages: the chart shows structure only
windows.WINDOWS['guide'] = guide
windows.BAR += '<a class=b style="background:#ffd740" href="/w/guide">guide</a>'

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
