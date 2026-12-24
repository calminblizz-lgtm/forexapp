"""Extra gold option measures for the model and the chart. Starts the engine."""
import math
import threading
import time

import reversal  # installs everything else
import ai
import brain
import options
import predict
import server
import structure
import windows

LEVELS = {}  # gold chart: (call wall, put wall, expected daily move) in gold prices
plain_read = options.read


def read():
    v = plain_read()
    d = options.download()
    rows = [(s, k, oi or 0) for s, k, oi in zip(d['side'], d['strike'], d['openInterest'])]
    calls = [(oi, k) for s, k, oi in rows if s == 'call']
    puts = [(oi, k) for s, k, oi in rows if s == 'put']
    spot, quoted = d['underlyingPrice'][0], d['updated'][0]
    v['Put/call open interest'] = sum(p[0] for p in puts) / (sum(c[0] for c in calls) or 1)
    v['Call wall (GLD)'], v['Put wall (GLD)'] = max(calls)[1], max(puts)[1]
    v['Expected daily move (GLD)'] = spot * v['IV'] / math.sqrt(252)
    day = time.strftime('%Y-%m-%d', time.gmtime(quoted))
    names = ('IV', 'IV skew (25d put-call)', 'Put/call open interest')
    with server.LOCK:
        days = server.load('gold_days').get('days', {})
        days[day] = {n: v[n] for n in names}
        server.save('gold_days', {'days': days})
        # turn GLD strikes into gold prices using gold's price when GLD was quoted
        for sym in list(server.SPREAD):
            then = [c for c in server.candles(sym, 3000) if c[0] <= quoted] if 'XAU' in sym else []
            if then and quoted - then[-1][0] < 4 * 86400:
                ratio = then[-1][4] / spot
                LEVELS[sym] = (v['Call wall (GLD)'] * ratio, v['Put wall (GLD)'] * ratio,
                               v['Expected daily move (GLD)'] * ratio)
    earlier = sorted(k for k in days if k < day)
    for n in names:
        v[n + ' change'] = v[n] - days[earlier[-1]][n] if earlier else 0
    return v


def extras(sym, c):
    d = options.DATA.get('GLD')
    if 'XAU' not in sym or not d:
        return [0] * 6
    atr, close = brain.atr14(c, len(c) - 1) or 1e-9, c[-1][4]
    call, put, _ = LEVELS.get(sym, (close, close, 0))
    clip = reversal.clip
    return [clip((call - close) / atr / 10), clip((close - put) / atr / 10), clip(d['Put/call open interest'] - 1),
            clip(d['IV change'] * 20), clip(d['IV skew (25d put-call) change'] * 20),
            clip(d['Put/call open interest change'] * 2)]


def grow(values, size):
    values.extend([0.0] * (size - len(values)))


def judge(sym, m, c, fresh):
    base = reversal.inputs(sym, c, fresh)
    more = extras(sym, c) if fresh else [0] * 6
    x = base + more
    size = len(x) + 3
    # widen the saved weights with zeros, so what was learned stays
    for w in m['heads']:
        grow(w, len(x))
    for w in [m['w']] + m['W']:
        grow(w, size)
    for p in m['pending']:
        grow(p[2], size)
    for e in m['watch']:
        grow(e['x'], len(x))
    p = [reversal.chance(w, x) for w in m['heads']]
    full = base + p + more
    return x, p, full, ai.think(m, full)[0]


plain_view = ai.view
plain_chart = structure.chart


def view(sym):
    out = plain_view(sym)
    if sym in LEVELS:
        call, put, move = LEVELS[sym]
        out += f'<p>Options levels: call wall {call:.1f}, put wall {put:.1f}<br>Expected daily move: about {move:.1f}</p>'
    return out


def chart(c, show=80, trade=None):
    svg = plain_chart(c, show, trade)
    if not svg.startswith('<svg'):
        return svg
    shown = c[-show:]
    top, bottom = max(r[2] for r in shown), min(r[3] for r in shown)
    lines = ''
    for call, put, _ in list(LEVELS.values()):
        for price, label, colour in ((call, 'CALL WALL', '#e040fb'), (put, 'PUT WALL', '#00e5ff')):
            if bottom <= price <= top:
                y = 10 + (top - price) / ((top - bottom) or 1) * 300
                lines += (f'<line x1="0" y1="{y:.1f}" x2="310" y2="{y:.1f}" stroke="{colour}"/>'
                          f'<text x="2" y="{y - 2:.1f}" fill="{colour}" font-size="8">{label}</text>')
    return svg.replace('</svg>', lines + '</svg>')


options.read = read
reversal.judge = judge
ai.view = predict.view = view
structure.chart = chart

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
