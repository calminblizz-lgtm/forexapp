"""Separate screens showing each part of the engine at work. Starts the whole engine."""
import html
import inspect
import math
import threading
import time

import app  # installs the summary screen, noise filter and other additions
import brain
import keeper
import mathfx
import monitor
import noise
import options
import predict
import server

T = monitor.table
STYLE = 'font-family:sans-serif;background:#111;color:#eee;font-size:13px'
JOBS = {'learn': (keeper.learn, 'evolves strategies hourly'), 'backup': (keeper.run, 'backs up every 2 min'),
        'ticks': (monitor.deriv, 'receives Deriv ticks'), 'model': (predict.run, 'predicts and learns every 5 s'),
        'options': (options.run, 'reads gold options')}
EXTRA = (['order flow', 'IV skew', 'IV level', 'gamma sign', 'net delta', 'theta/vega', 'total delta']
         + mathfx.NAMES + ['bias'])


def code(*funcs):
    text = '\n'.join(inspect.getsource(f) for f in funcs)
    return f'<h4>How it is calculated (the running code)</h4><pre style="overflow-x:auto">{html.escape(text)}</pre>'


def per_chart(draw):
    out = ''
    for sym in list(server.SPREAD):
        with server.LOCK:
            s, m = server.load(sym), server.load(predict.KEY + sym)
            c = server.candles(sym, brain.WARMUP + 1)
        out += f'<h3>{html.escape(sym)}</h3>' + draw(sym, s, m, c)
    return out or '<p>Waiting for candles.</p>'


def jobs():
    alive = {t.name for t in threading.enumerate()}
    rows = [('Job', 'Does', 'State')] + [(n, d, 'running' if n in alive else 'STOPPED') for n, (_, d) in JOBS.items()]
    log = '<br>'.join(html.escape(x) for x in list(monitor.LOG))
    return T(rows) + f'<p>{html.escape(keeper.STATUS[0])}</p><h4>Activity</h4><p>{log}</p>'


def ticks():
    out = ''
    for s, q in monitor.TICKS.items():
        out += f'<h4>{s[3:]}</h4>' + T([('Time', 'Price')] + [(time.strftime('%H:%M:%S', time.localtime(t)), p)
                                                             for t, p in list(q)])
    return out


def candles():
    def draw(sym, s, m, c):
        f = predict.LIVE.get(sym)
        out = ''
        if f:
            out = (f"<p>Forming: O {f['o']} H {f['h']} L {f['l']} C {f['c']}<br>Flow = (buy {f['buy']:.0f} - sell "
                   f"{f['sell']:.0f}) / total = {predict.flow(sym):+.2f}</p>")
        return out + T([('Time', 'Open', 'High', 'Low', 'Close', 'Vol')] + [
            (time.strftime('%d %H:%M', time.localtime(r[0])), *r[1:]) for r in c[-12:][::-1]])
    return per_chart(draw)


def indicators():
    def draw(sym, s, m, c):
        if len(c) <= brain.WARMUP:
            return '<p>Not enough candles.</p>'
        now = brain.features(c)
        return T([['Indicator'] + list(brain.PERIODS)] + [
            [monitor.NAMES[i]] + [f'{now[n * 20 + i]:.2f}' for n in range(10)] for i in range(20)])
    return per_chart(draw) + code(brain.features)


def strategy():
    def draw(sym, s, m, c):
        st = s['strategy']
        if not st or len(c) <= brain.WARMUP:
            return '<p>No passing strategy now.</p>'
        now = brain.features(c)
        return (f"<p>{'BUY' if st['side'] > 0 else 'SELL'}: stop {st['sl']} ATR, reward {st['rr']}R, "
                f"{st['edge']:.2f}R over {st['trades']} unseen trades</p>") + T([('Rule', 'Level', 'Now', 'Met')] + [
                    (monitor.name(k), ('above ' if up else 'not above ') + f'{v:.3f}', f'{now[k]:.3f}',
                     'yes' if (now[k] > v) == up else 'no') for k, up, v in st['rules']])
    return per_chart(draw) + code(brain.invent.__globals__.get('plain_invent', brain.invent))


def model():
    def draw(sym, s, m, c):
        if not m.get('pending'):
            return '<p>Model has not run yet.</p>'
        x, p, w = m['pending'][-1][1], m['pending'][-1][2], m['w']
        parts = sorted(((w[k] * x[k], k) for k in range(len(x))), key=lambda a: -abs(a[0]))
        z = sum(v for v, _ in parts)
        rows = [('Input', 'Value', 'Weight', 'Value x weight')] + [
            (monitor.name(k) if k < 200 else EXTRA[k - 200], f'{x[k]:.3f}', f'{w[k]:.4f}', f'{v:+.4f}')
            for v, k in parts[:12]]
        hits = m.get('hits', [])
        rate = sum(hits) / len(hits) if hits else 0
        return (f'<p>z = sum of all {len(x)} (value x weight) = {z:+.3f}<br>chance up = 1 / (1 + e^-z) = '
                f'{100 * p:.1f}%<br>confident calls correct = {sum(hits)} / {len(hits)} = {100 * rate:.1f}%<br>'
                f"trading allowed: {'yes' if predict.proven(hits) else 'no'}</p><p>12 biggest inputs</p>") + T(rows)
    return per_chart(draw) + code(predict.step, predict.proven, predict.risk, predict.trade)


def maths():
    def draw(sym, s, m, c):
        if len(c) < 101:
            return '<p>Needs 101 candles.</p>'
        return T([('Measure', 'Value')] + [(n, f'{v:.4f}') for n, v in zip(mathfx.NAMES, mathfx.values(c))])
    return per_chart(draw) + code(mathfx.values, mathfx.gk)


def gold():
    d = options.DATA.get('GLD')
    out = (T([('GLD figure', 'Value')] + [(k, f'{v:,.4f}') for k, v in d.items()]) if d
           else f"<p>{html.escape(options.ERRORS.get('GLD', 'waiting'))}</p>")
    return out + code(options.read, options.features)


def trades():
    def draw(sym, s, m, c):
        p = s['open']
        now = f"{'BUY' if p['side'] > 0 else 'SELL'}, stop {p['sl']:.5f}, target {p['tp']:.5f}" if p else 'none'
        return (f"<p>Open paper trade: {now}<br>Closed: {len(s['paper'])}, total {sum(s['paper']):.2f}R<br>"
                f"Last results: {', '.join(f'{r:+.1f}' for r in s['paper'][-20:]) or '-'}<br>"
                f"Noise: {html.escape(noise.check_locked(sym))}</p>")
    return per_chart(draw) + code(noise.check, server.risk_percent)


def check_locked(sym):
    with server.LOCK:
        return noise.check(sym)[1]


noise.check_locked = check_locked
WINDOWS = {'jobs': jobs, 'ticks': ticks, 'candles': candles, 'indicators': indicators, 'strategy': strategy,
           'model': model, 'maths': maths, 'gold': gold, 'trades': trades}
BAR = ('<p style="line-height:2.2">' + ' | '.join(
    f'<a style="color:#8cf" href="{u}">{n}</a>' for n, u in [('summary', '/')] + [(k, '/w/' + k) for k in WINDOWS])
    + '</p>')
summary = monitor.page
monitor.page = lambda: BAR + summary()
plain_get = server.Handler.do_GET


def do_GET(self):
    path, _, query = self.path.partition('?')
    draw = WINDOWS.get(path[3:]) if path.startswith('/w/') else None
    if not draw or self.client_address[0] != '127.0.0.1':
        return plain_get(self)
    try:
        body = BAR + draw()
    except Exception as e:
        body = BAR + f'<p>Could not draw this window: {html.escape(repr(e))}</p>'
    if query:
        return self.reply(200, body, 'text/html')
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<noscript><meta http-equiv=refresh content=20></noscript>'
               f'<body style="{STYLE}">{body}<script>async function u(){{try{{const r=await fetch("{path}?live");'
               'if(r.ok){const y=scrollY;document.body.innerHTML=await r.text();scrollTo(0,y)}}catch(e){}'
               'setTimeout(u,5000)}setTimeout(u,5000)</script>', 'text/html')


server.Handler.do_GET = do_GET

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running. Open the forexapp app.')
    for name, (job, _) in JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
