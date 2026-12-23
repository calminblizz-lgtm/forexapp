"""A virtual $100 account that trades only on live prices from the EA. Starts the engine."""
import threading
import time

import tester  # installs everything else
import ai
import app
import brain
import mathfx
import noise
import predict
import server
import structure
import windows

START, GOAL, RISK = 100.0, 1000.0, 0.01
SEEN = {}  # sym: (price, time received)
THOUGHT = {}  # sym: (time, opinion, stop distance)


def load():
    a = server.load('account')
    if 'balance' not in a:  # first run: server.load gives a chart's empty state, not an account
        a = {'balance': START, 'open': {}, 'pending': {}, 'history': [], 'last': {}}
    return a


def opinion(sym, f):
    """The model's view including the forming candle, refreshed every 2 seconds."""
    old = THOUGHT.get(sym)
    if old and time.time() - old[0] < 2:
        return old[1], old[2]
    m = server.load(ai.KEY + sym)
    c = list(server.candles(sym, brain.WARMUP + 1))
    c = [r for r in c if r[0] < f['t']][-brain.WARMUP:] + [(f['t'], f['o'], f['h'], f['l'], f['c'], f['v'])]
    if 'W' not in m or len(c) <= brain.WARMUP:
        return 0, 0
    x = [max(-3, min(3, v)) / 3 for v in brain.features(c)]
    x += [predict.flow(sym)] + predict.option_inputs(sym) + mathfx.features(c) + [1] + structure.features(c)
    q, dist = ai.think(m, x)[0], brain.atr14(c, len(c) - 1) * 1.5
    THOUGHT[sym] = (time.time(), q, dist)
    return q, dist


def tick(sym, spread):
    """Called for every live price, with server.LOCK held."""
    f = predict.LIVE[sym]
    bid, ask = f['c'], f['c'] + spread
    SEEN[sym] = (bid, time.time())
    a, changed = load(), False
    p = a['open'].get(sym)
    if p:
        price = bid if p['side'] > 0 else ask
        if (price - p['sl']) * p['side'] <= 0 or (price - p['tp']) * p['side'] >= 0:
            money = p['risk'] * (price - p['entry']) * p['side'] / p['dist']
            a['balance'] += money
            a['history'] = (a['history'] + [dict(p, sym=sym, exit=price, money=money, closed=time.time())])[-500:]
            del a['open'][sym]
            changed = True
    order = a['pending'].get(sym)
    if order:
        price = ask if order['side'] > 0 else bid
        if time.time() > order['expires']:
            del a['pending'][sym]
            changed = True
        elif (price - order['entry']) * order['side'] <= 0:
            side, dist = order['side'], order['dist']
            a['open'][sym] = dict(order, entry=price, sl=price - side * dist, tp=price + side * dist,
                                  opened=time.time())
            del a['pending'][sym]
            changed = True
    if sym not in a['open'] and sym not in a['pending'] and 0 < a['balance'] < GOAL and a['last'].get(sym) != f['t']:
        q, dist = opinion(sym, f)
        if abs(q) > ai.SURE and dist >= 5 * spread and dist > 0 and not noise.check(sym)[0]:
            side = 1 if q > 0 else -1
            entry = (ask if side > 0 else bid) - side * dist * 0.2  # wait for a small pullback
            tf = int(sym.rsplit('_', 1)[1])
            a['pending'][sym] = {'side': side, 'entry': entry, 'dist': dist, 'risk': a['balance'] * RISK,
                                 'expires': time.time() + 3 * tf}
            a['last'][sym] = f['t']
            changed = True
    if changed:
        server.save('account', a)


plain_trade = predict.trade


def trade(sym, spread):
    if app.allowed(sym):
        try:
            tick(sym, spread)
        except Exception as e:
            print('account error:', e)
    return plain_trade(sym, spread)


def side(p):
    return 'BUY' if p['side'] > 0 else 'SELL'


def window():
    with server.LOCK:
        a = load()
    bal, hist = a['balance'], a['history']
    done = max(0, min(100, (bal - START) / (GOAL - START) * 100))
    wins = sum(h['money'] > 0 for h in hist)
    out = (f'<h2>Balance ${bal:.2f}</h2><p>Goal ${GOAL:.0f} | profit {bal - START:+.2f} | '
           f'{len(hist)} closed, {wins} won</p><div style="background:#333;border-radius:8px">'
           f'<div style="width:{done:.1f}%;height:12px;background:#00e676;border-radius:8px"></div></div>')
    feed = [('Chart', 'Price', 'Seconds ago', 'Opinion')] + [
        (s, v[0], f'{time.time() - v[1]:.1f}', f'{THOUGHT[s][1]:+.2f}' if s in THOUGHT else '-')
        for s, v in list(SEEN.items())]
    out += '<h4>Live prices from MT5</h4>' + (windows.T(feed) if SEEN else '<p>waiting for the EA</p>')
    rows = [('Chart', 'Side', 'Entry', 'SL', 'TP', 'P/L $')]
    for s, p in a['open'].items():
        now = SEEN.get(s, (p['entry'], 0))[0]
        rows.append((s, side(p), f"{p['entry']:.5g}", f"{p['sl']:.5g}", f"{p['tp']:.5g}",
                     f"{p['risk'] * (now - p['entry']) * p['side'] / p['dist']:+.2f}"))
    out += '<h4>Live trades</h4>' + windows.T(rows)
    out += '<h4>Pending</h4>' + windows.T([('Chart', 'Order', 'At', 'Seconds left')] + [
        (s, side(p) + ' LIMIT', f"{p['entry']:.5g}", int(p['expires'] - time.time())) for s, p in a['pending'].items()])
    out += '<h4>History</h4>' + windows.T([('Closed', 'Chart', 'Side', 'Entry', 'Exit', '$')] + [
        (time.strftime('%d %H:%M', time.localtime(h['closed'])), h['sym'], side(h), f"{h['entry']:.5g}",
         f"{h['exit']:.5g}", f"{h['money']:+.2f}") for h in hist[::-1][:50]])
    return out


plain_get = server.Handler.do_GET


def do_GET(self):
    if self.path.split('?')[0] != '/w/account' or self.client_address[0] != '127.0.0.1':
        return plain_get(self)
    body = windows.BAR + window()
    if '?' in self.path:
        return self.reply(200, body, 'text/html')
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<noscript><meta http-equiv=refresh content=2></noscript>'
               f'<body style="{windows.STYLE}">{body}<script>async function u(){{try{{const r=await '
               'fetch("/w/account?live");if(r.ok){const y=scrollY;document.body.innerHTML=await r.text();'
               'scrollTo(0,y)}}catch(e){}setTimeout(u,500)}setTimeout(u,500)</script>', 'text/html')


server.Handler.do_GET = do_GET
predict.trade = trade
windows.BAR += '<a class=b style="background:#00e676" href="/w/account">$ account</a>'

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
