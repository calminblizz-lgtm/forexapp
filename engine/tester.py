"""Records the model's test trades and draws them on the chart. Starts the engine."""
import threading

import ai
import predict
import server
import structure
import windows

plain_settle = ai.settle


def settle(m, candle, spread):
    """Same scoring and learning, and keeps a record of each sure call that closed."""
    before = list(m['pending'])
    plain_settle(m, candle, spread)
    for p in before:
        entry, dist, _, q, age = p
        if abs(q) <= ai.SURE or any(p is w for w in m['pending']):
            continue
        up, down = candle[2] >= entry + dist, candle[3] <= entry - dist
        result = 0 if up and down else 1 if up else -1 if down else max(-1, min(1, (candle[4] - entry) / dist))
        side = 1 if q > 0 else -1
        record = {'exit': candle[0], 'age': age, 'entry': entry, 'dist': dist, 'side': side,
                  'r': side * result - spread / dist}
        m['trades'] = (m.get('trades', []) + [record])[-600:]


def one_at_a_time(c, m):
    """(entry index, exit index, trade) without overlaps, like a strategy tester."""
    index = {r[0]: i for i, r in enumerate(c)}
    found = []
    for t in m.get('trades', []):
        if t['exit'] in index:
            found.append((index[t['exit']] - t['age'] - 1, index[t['exit']], t))
    closed_at = index.get(m.get('t'), len(c) - 1)
    for entry, dist, _, q, age in m.get('pending', []):
        if abs(q) > ai.SURE:
            found.append((closed_at - age, len(c) - 1, {'entry': entry, 'dist': dist, 'side': 1 if q > 0 else -1, 'r': None}))
    out, free = [], -1
    for start, end, t in sorted(found, key=lambda f: f[0]):
        if start >= free:
            out.append((start, end, t))
            free = end
    return out


def draw(c, m, show):
    svg = structure.chart(c, show)
    if not svg.startswith('<svg'):
        return svg
    first = max(0, len(c) - show)
    view = c[first:]
    top, bottom = max(r[2] for r in view), min(r[3] for r in view)
    step = 310 / len(view)

    def x(i):
        return round(max(0, i - first) * step + step / 2, 1)

    def y(p):
        return round(10 + (top - max(bottom, min(top, p))) / ((top - bottom) or 1) * 300, 1)

    out, shown = [], [t for t in one_at_a_time(c, m) if t[0] >= first]
    for start, end, t in shown:
        side, entry, dist = t['side'], t['entry'], t['dist']
        width = max(step, x(end) - x(start))
        for level, colour in ((entry + side * dist, '#00e676'), (entry - side * dist, '#ff5252')):
            out.append(f'<rect x="{x(start)}" y="{min(y(level), y(entry))}" width="{width:.1f}" '
                       f'height="{abs(y(level) - y(entry))}" fill="{colour}" opacity="0.22" stroke="{colour}"/>')
        label = ('BUY' if side > 0 else 'SELL') + ('' if t['r'] is None else f" {t['r']:+.1f}R")
        arrow = '&#9650;' if side > 0 else '&#9660;'
        out.append(f'<text x="{x(start) - 4}" y="{y(entry) + (10 if side > 0 else -3)}" font-size="8" '
                   f'fill="#fff">{arrow} {label}</text>')
    done = [t['r'] for _, _, t in shown if t['r'] is not None]
    wins = sum(r > 0 for r in done)
    stats = (f'<p>Test trades on screen: {len(done)}, won {wins}, total {sum(done):+.2f}R after spread</p>'
             if done else '<p>No finished test trade on screen yet.</p>')
    return svg.replace('</svg>', ''.join(out) + '</svg>') + stats


def chart_window(show):
    def window():
        out = '<p>' + ''.join(f'<a class=b style="background:#80d8ff" href="/w/{n}">{label}</a>' for n, label in
                              (('chart-near', 'zoom in'), ('chart', 'normal'), ('chart-far', 'zoom out'))) + '</p>'
        for sym in list(server.SPREAD):
            with server.LOCK:
                c = list(server.candles(sym, 400))
                m = server.load(ai.KEY + sym)
            f = predict.LIVE.get(sym)
            if f and c and f['t'] > c[-1][0]:
                c.append((f['t'], f['o'], f['h'], f['l'], f['c'], f['v']))
            out += f'<h3>{sym}</h3>' + draw(c, m, show) + ai.view(sym)
        return out + '<p>Green box: entry to take profit. Red box: entry to stop loss.</p>'
    return window


ai.settle = settle
windows.WINDOWS.update({'chart': chart_window(80), 'chart-near': chart_window(40), 'chart-far': chart_window(200)})

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
