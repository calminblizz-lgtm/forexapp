"""A visual strategy tester for the five robots on up to 10000 MT5 candles. Starts the engine."""
import threading
import time

import tuned  # installs everything else
import keeper
import lab
import robots
import server

BARS, SHOW, START = 10000, 60, 100.0
CACHE = {}


def trades(k, p, c, spread):
    """Every trade: (entry index, exit index, side, entry, stop, target, profit in $ at 0.01 lot)."""
    d, out, used, i = robots.prepare(c), [], set(), 201
    while i < len(c):
        atr, open_ = d['atr'][i - 1], c[i][1]
        side, entry, trail = 0, 0, 0
        if atr > 0 and atr >= 3 * spread:
            if k == 0:
                up, down = open_ + spread + p['a'] * atr, open_ - p['a'] * atr
                bought, sold = c[i][2] + spread >= up, c[i][3] <= down
                if bought or sold:
                    side, entry, trail = (1, up, p['b'] * atr) if bought else (-1, down, p['b'] * atr)
                    if bought and sold:  # order within the candle unknown: count a loss
                        out.append((i, i, 1, up, up - p['sl'] * atr, up + p['tp'] * atr, -p['sl'] * atr))
                        side = 0
            else:
                side = robots.signal(k, p, d, i, used)
                entry = open_ + (spread if side > 0 else 0)
        if side:
            risk, target = p['sl'] * atr, p['tp'] * atr
            r, j = robots.manage(c, i, side, entry, risk, target, trail, spread)
            if r is None:
                break
            out.append((i, j, side, entry, entry - side * risk, entry + side * target, r * risk))
            i = j
        i += 1
    return out


def load(k):
    syms = [s for s in list(server.SPREAD) if 'XAU' in s and s.endswith('_300')]
    with server.LOCK:
        saved = server.load('robots').get('robots', {}).get(robots.NAMES[k])
        c = list(server.candles(syms[0], BARS)) if syms else []
    if not saved or len(c) < 300:
        return None
    key = (k, c[-1][0], str(saved['p']))
    if key not in CACHE:
        CACHE.clear()
        CACHE[key] = (c, trades(k, saved['p'], c, server.SPREAD[syms[0]]))
    return CACHE[key]


def chart(c, done, pos):
    first = max(0, pos - SHOW + 1)
    view = c[first:pos + 1]
    top, bottom = max(r[2] for r in view), min(r[3] for r in view)
    step = 310 / SHOW

    def x(i):
        return max(0, i - first) * step + step / 2

    def y(v):
        return 10 + (top - max(bottom, min(top, v))) / ((top - bottom) or 1) * 230

    def line(a, b, e, f, colour, dash=''):
        return f'<path d="M{a:.1f} {b:.1f}L{e:.1f} {f:.1f}" stroke="{colour}" stroke-dasharray="{dash}"/>'

    out = ['<svg viewBox="0 0 360 250" style="width:100%;background:#000">']
    for n in range(5):
        v = bottom + (top - bottom) * n / 4
        out.append(line(0, y(v), 310, y(v), '#333', '2') +
                   f'<text x="312" y="{y(v) + 3:.1f}" fill="#ccc" font-size="8">{v:.2f}</text>')
    for i, (_, o, h, l, close, _v) in enumerate(view, first):
        colour = '#00ff00' if close >= o else '#ff4040'
        out.append(line(x(i), y(h), x(i), y(l), colour) +
                   f'<rect x="{x(i) - step * 0.35:.1f}" y="{y(max(o, close)):.1f}" width="{step * 0.7:.1f}" '
                   f'height="{max(0.8, abs(y(o) - y(close))):.1f}" fill="{colour}"/>')
    for i, j, side, entry, stop, target, money in done:
        if j < first:
            continue
        out.append(line(x(i), y(stop), x(j), y(stop), '#ff5252', '3') + line(x(i), y(target), x(j), y(target), '#00e676', '3')
                   + f'<text x="{x(i) - 3:.1f}" y="{y(entry) + 3:.1f}" fill="#40c4ff" font-size="11">'
                   f'{"&#9650;" if side > 0 else "&#9660;"}</text><text x="{x(j) - 6:.1f}" y="{y(entry) - 6:.1f}" '
                   f'fill="{"#00e676" if money > 0 else "#ff5252"}" font-size="7">{money:+.2f}</text>')
    return ''.join(out) + '</svg>'


def curve(values):
    top, bottom = max(values), min(values)
    points = ' '.join(f'{i * 360 / max(1, len(values) - 1):.1f},{5 + (top - v) / ((top - bottom) or 1) * 60:.1f}'
                      for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 360 70" style="width:100%;background:#000"><polyline points="{points}" '
            'fill="none" stroke="#40c4ff"/></svg>')


def page(k, pos, play):
    link = '<a style="color:#111;background:#80d8ff;padding:6px 10px;border-radius:12px;margin:3px;display:inline-block" href="{}">{}</a>'
    out = '<p>' + link.format('/', 'back') + ''.join(
        link.format(f'/test/{n}', n + 1) for n in range(5)) + f'</p><h3>Tester: {robots.NAMES[k]}</h3>'
    data = load(k)
    if not data:
        return out + '<p>Waiting for M5 gold candles and a tuned robot.</p>', ''
    c, all_trades = data
    last = len(c) - 1
    pos = max(260, min(last, last if pos is None else pos))
    done = [t for t in all_trades if t[1] <= pos]
    money = [t[6] for t in done]
    balance = [START]
    for m in money:
        balance.append(balance[-1] + m)
    peak, drawdown = START, 0
    for b in balance:
        peak = max(peak, b)
        drawdown = max(drawdown, peak - b)
    gain, loss = sum(m for m in money if m > 0), -sum(m for m in money if m < 0)
    wins = sum(m > 0 for m in money)
    stamp = time.strftime('%d %b %H:%M', time.gmtime(c[pos][0]))
    out += (f'<p>{len(c)} of {BARS} candles. Now at {pos + 1}: {stamp}</p>' + chart(c, done, pos) + '<p>'
            + link.format(f'/test/{k}/260', 'start') + link.format(f'/test/{k}/{pos - 50}', '-50')
            + link.format(f'/test/{k}/{pos}/{0 if play else 1}', 'pause' if play else 'play')
            + link.format(f'/test/{k}/{pos + 50}', '+50') + link.format(f'/test/{k}', 'end') + '</p>' + curve(balance)
            + f'<p>Balance ${balance[-1]:.2f} | net {balance[-1] - START:+.2f}<br>Trades {len(money)}, won '
            f'{100 * wins / (len(money) or 1):.0f}%<br>Profit factor {gain / loss if loss else 0:.2f} | '
            f'max drawdown ${drawdown:.2f}</p><table border=1 cellpadding=4 style="border-collapse:collapse">'
            '<tr><td>Closed</td><td>Type</td><td>Entry</td><td>Profit $</td></tr>')
    for i, j, side, entry, _, _, m in done[-10:][::-1]:
        out += (f'<tr><td>{time.strftime("%d %H:%M", time.gmtime(c[j][0]))}</td><td>{"buy" if side > 0 else "sell"}</td>'
                f'<td>{entry:.2f}</td><td>{m:+.2f}</td></tr>')
    refresh = f'<meta http-equiv=refresh content="1;url=/test/{k}/{pos + 3}/1">' if play and pos < last else ''
    return out + '</table>', refresh


plain_get = server.Handler.do_GET
plain_page = lab.page


def do_GET(self):
    parts = self.path.strip('/').split('/')
    if parts[0] != 'test' or self.client_address[0] != '127.0.0.1':
        return plain_get(self)
    numbers = [int(a) for a in parts[1:] if a.lstrip('-').isdigit()] + [None] * 3
    k = numbers[0] if numbers[0] in range(5) else 0
    body, refresh = page(k, numbers[1], numbers[2] == 1)
    self.reply(200, '<meta name=viewport content="width=device-width">' + refresh +
               '<body style="font-family:sans-serif;background:#111827;color:#eee;font-size:13px">' + body, 'text/html')


def home():
    return ('<p><a style="color:#111;background:#00e676;padding:8px 14px;border-radius:14px" href="/test/0">'
            'Strategy tester</a></p>' + plain_page())


server.Handler.do_GET = do_GET
lab.page = home

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running with the strategy tester. Open the forexapp app.')
    for job in (lab.factory, keeper.run, robots.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
