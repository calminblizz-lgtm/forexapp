"""Market structure (BOS, CHoCH, sweeps, zones) and an SVG candle chart."""
import time

import brain

K = 3  # candles each side that confirm a swing


def analyse(c):
    """Uses only candles up to each point, so there is no looking ahead."""
    high = low = None  # last unbroken swing: (index, price)
    trend, events, zones, sweeps = 0, [], [], []
    for i in range(2 * K, len(c)):
        j = i - K
        window = c[j - K:i + 1]
        if c[j][2] == max(x[2] for x in window):
            high = (j, c[j][2])
        if c[j][3] == min(x[3] for x in window):
            low = (j, c[j][3])
        for level, side in ((high, 1), (low, -1)):
            if not level:
                continue
            start, price = level
            extreme = c[i][2] if side > 0 else c[i][3]
            if (c[i][4] - price) * side > 0:
                events.append((start, i, price, side, 'BOS' if trend == side else 'CHoCH'))
                trend = side
                span = c[start:i + 1]
                z = min(span, key=lambda x: x[3]) if side > 0 else max(span, key=lambda x: x[2])
                zones.append((c.index(z), z[3], z[2], side))
                if side > 0:
                    high = None
                else:
                    low = None
            elif (extreme - price) * side > 0:
                sweeps.append((i, extreme, -side))
    return {'trend': trend, 'events': events, 'zones': zones, 'sweeps': sweeps, 'high': high, 'low': low}


def features(c):
    s = analyse(c)
    last, atr = len(c) - 1, brain.atr14(c, len(c) - 1) or 1e-9
    recent = [e[3] for e in s['events'] if e[1] >= last - 2]

    def gap(level):
        return max(-1, min(1, (level[1] - c[-1][4]) / atr / 5)) if level else 0

    sweep = [x[2] for x in s['sweeps'] if x[0] >= last - 2]
    return [s['trend'], int(1 in recent), int(-1 in recent), gap(s['high']), gap(s['low']), sweep[-1] if sweep else 0]


def ema(values, n):
    out = values[:1]
    for v in values[1:]:
        out.append(out[-1] + 2 / (n + 1) * (v - out[-1]))
    return out


def chart(c, show=80, trade=None):
    if len(c) < 20:
        return '<p>Not enough candles for a chart.</p>'
    s = analyse(c)
    first = max(0, len(c) - show)
    view = c[first:]
    top, bottom = max(x[2] for x in view), min(x[3] for x in view)
    step = 310 / len(view)

    def x(i):
        return round(max(0, i - first) * step + step / 2, 1)

    def y(p):
        return round(10 + (top - p) / ((top - bottom) or 1) * 300, 1)

    def line(x1, y1, x2, y2, colour, extra=''):
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}" {extra}/>'

    def text(px, py, words, colour):
        return f'<text x="{px}" y="{py}" fill="{colour}" font-size="8">{words}</text>'

    out = ['<svg viewBox="0 0 360 330" style="width:100%;background:#131722">']
    for n in range(5):
        p = bottom + (top - bottom) * n / 4
        out.append(line(0, y(p), 310, y(p), '#2a2e39') + text(313, y(p) + 3, f'{p:.5g}', '#ccc'))
    # reversal areas: the latest two demand and supply zones
    for side, colour in ((1, '#26a69a'), (-1, '#ef5350')):
        for i, lo, hi, _ in [z for z in s['zones'] if z[3] == side and z[0] >= first][-2:]:
            out.append(f'<rect x="{x(i)}" y="{y(hi)}" width="{310 - x(i)}" height="{max(1, y(lo) - y(hi))}" '
                       f'fill="{colour}" opacity="0.18"/>')
    for i, (_, o, h, l, cl, _v) in enumerate(view, first):
        colour = '#26a69a' if cl >= o else '#ef5350'
        out.append(line(x(i), y(h), x(i), y(l), colour))
        out.append(f'<rect x="{round(x(i) - step * 0.35, 1)}" y="{y(max(o, cl))}" width="{round(step * 0.7, 1)}" '
                   f'height="{max(0.7, abs(y(o) - y(cl)))}" fill="{colour}"/>')
    closes = [r[4] for r in c]
    for n, colour in ((20, '#ffd740'), (50, '#40c4ff')):
        points = ' '.join(f'{x(i)},{y(v)}' for i, v in enumerate(ema(closes, n)) if i >= first and bottom <= v <= top)
        out.append(f'<polyline points="{points}" fill="none" stroke="{colour}"/>')
    for start, i, price, side, kind in [e for e in s['events'] if e[1] >= first][-6:]:
        colour = '#00e676' if side > 0 else '#ff5252'
        out.append(line(x(start), y(price), x(i), y(price), colour, 'stroke-dasharray="3"'))
        out.append(text(x(i) - 20, y(price) - 2, kind, colour))
    for i, price, side in [w for w in s['sweeps'] if w[0] >= first][-5:]:
        out.append(text(x(i) - 3, y(price) + (10 if side > 0 else -3), 'R', '#ffab40'))
    if trade:
        for p, colour in ((trade['sl'], '#ff5252'), (trade['tp'], '#00e676')):
            if bottom <= p <= top:
                out.append(line(0, y(p), 310, y(p), colour))
    out.append(line(0, y(c[-1][4]), 310, y(c[-1][4]), '#fff', 'stroke-dasharray="1,2"'))
    out.append(text(0, 325, time.strftime('%d %b %H:%M', time.localtime(view[0][0])), '#aaa'))
    out.append(text(250, 325, time.strftime('%d %b %H:%M', time.localtime(view[-1][0])), '#aaa'))
    return ''.join(out) + '</svg>'
