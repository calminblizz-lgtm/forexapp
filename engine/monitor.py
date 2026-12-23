"""Runs the engine with a detailed live dashboard and Deriv public ticks."""
import collections
import html
import json
import threading
import time

import brain
import server

URL = 'wss://api.derivws.com/trading/v1/options/ws/public'
SYMBOLS = ['frxXAUUSD', 'frxEURUSD', 'frxGBPUSD', 'frxUSDJPY']
TICKS = {s: collections.deque(maxlen=10) for s in SYMBOLS}
LOG = collections.deque(maxlen=40)
LAST = {}
NAMES = ['SMA distance', 'EMA distance', 'up-move share', 'momentum', 'range position',
         'BOS up', 'BOS down', 'buy-side sweep', 'sell-side sweep', 'relative volume',
         'volume delta', 'z-score', 'candle size', 'efficiency', 'body pressure',
         'bullish FVG', 'bearish FVG', 'premium/discount', 'up closes', 'VWAP distance']


def log(text):
    LOG.appendleft(time.strftime('%H:%M:%S ') + text)


plain_signal = server.signal
plain_invent = brain.invent


def signal(sym):
    out = plain_signal(sym)
    LAST[sym] = time.strftime('%H:%M:%S ') + out
    log(f'{sym}: candles received, signal {out}')
    return out


def invent(c, spread, old=None):
    if len(c) < 1500:
        log(f'Learning skipped: {len(c)} of 1500 candles')
        return None
    log(f'Learning started on {len(c)} candles')
    found = plain_invent(c, spread, old)
    log('Strategy passed the unseen test' if found else 'No strategy passed the unseen test')
    return found


server.signal = signal
brain.invent = invent


def deriv():
    while True:
        try:
            import websocket
            ws = websocket.create_connection(URL, timeout=60)
            for s in SYMBOLS:
                ws.send(json.dumps({'ticks': s, 'subscribe': 1}))
            log('Deriv connected')
            while True:
                msg = json.loads(ws.recv())
                if 'error' in msg:
                    log('Deriv: ' + str(msg['error'].get('message')))
                elif msg.get('msg_type') == 'tick':
                    t = msg['tick']
                    sym = t.get('symbol') or t.get('underlying_symbol')
                    if sym in TICKS:
                        TICKS[sym].appendleft((t['epoch'], t['quote']))
        except Exception as e:
            log(f'Deriv error: {e}')
            time.sleep(15)


def table(rows):
    body = ''.join('<tr>' + ''.join(f'<td>{html.escape(str(x))}</td>' for x in r) + '</tr>' for r in rows)
    return f'<div style="overflow-x:auto"><table border=1 cellpadding=4>{body}</table></div>'


def name(k):
    return f'{NAMES[k % 20]} ({brain.PERIODS[k // 20]})'


def symbol_view(sym):
    with server.LOCK:
        s = server.load(sym)
        c = server.candles(sym, brain.WARMUP + 1)
        count = server.DB.execute('select count(*) from candles where sym=?', (sym,)).fetchone()[0]
    out = f'<h3>{html.escape(sym)}</h3><p>Candles stored: {count}<br>Last signal: {html.escape(LAST.get(sym, "-"))}'
    out += f'<br>Paper trades: {len(s["paper"])}, total {sum(s["paper"]):.1f}R<br>Risk: {server.risk_percent(s["paper"])}%</p>'
    if s['open']:
        p = s['open']
        out += f'<p>Open paper {"BUY" if p["side"] > 0 else "SELL"}: SL {p["sl"]:.5f}, TP {p["tp"]:.5f}</p>'
    if len(c) <= brain.WARMUP:
        return out + '<p>Not enough candles for indicators yet.</p>'
    now = brain.features(c)
    st = s['strategy']
    if st:
        out += f'<p>Strategy: {"BUY" if st["side"] > 0 else "SELL"}, SL {st["sl"]} ATR, reward {st["rr"]}R, edge {st["edge"]:.2f}R on {st["trades"]} unseen trades</p>'
        out += table([('Rule', 'Needs', 'Now', 'Met')] + [
            (name(k), f'{"above" if above else "not above"} {t:.3f}', f'{now[k]:.3f}',
             'yes' if (now[k] > t) == above else 'no') for k, above, t in st['rules']])
    else:
        out += '<p>No passing strategy yet, so no trades.</p>'
    rows = [['Indicator'] + brain.PERIODS]
    rows += [[NAMES[i]] + [f'{now[n * 20 + i]:.2f}' for n in range(10)] for i in range(20)]
    return out + '<p>All 200 values</p>' + table(rows)


def page():
    out = '<h2>forexapp</h2><h3>Deriv live ticks</h3>'
    rows = [('Symbol', 'Price', 'Change', 'Age (s)')]
    for s, q in TICKS.items():
        items = list(q)
        if items:
            rows.append((s[3:], items[0][1], f'{items[0][1] - items[-1][1]:+.5f}', int(time.time() - items[0][0])))
        else:
            rows.append((s[3:], 'waiting', '-', '-'))
    out += table(rows)
    out += ''.join(symbol_view(s) for s in list(server.SPREAD)) or '<p>Waiting for candles.</p>'
    return out + '<h3>Activity</h3><p>' + '<br>'.join(html.escape(x) for x in list(LOG)) + '</p>'


def do_GET(self):
    if self.client_address[0] != '127.0.0.1':
        return self.reply(403, 'local only')
    if self.path == '/data':
        return self.reply(200, page(), 'text/html')
    # The page arrives filled in. Without JavaScript it reloads itself; with it, it updates in place.
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<noscript><meta http-equiv=refresh content=10></noscript>'
               '<body style="font-family:sans-serif;background:#111;color:#eee">' + page() +
               '<script>async function u(){try{const r=await fetch("/data");'
               'if(r.ok)document.body.innerHTML=await r.text()}catch(e){}setTimeout(u,3000)}'
               'setTimeout(u,3000)</script>', 'text/html')


server.Handler.do_GET = do_GET

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    threading.Thread(target=server.learn, daemon=True).start()
    threading.Thread(target=deriv, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
