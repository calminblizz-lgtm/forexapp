"""A plain live gold chart drawn only from MT5's candles. Starts the engine."""
import threading
import time

import gold  # installs everything else
import account
import predict
import server
import windows

SHOW = 60


def draw():
    live = [(seen[1], sym) for sym, seen in list(account.SEEN.items()) if 'XAU' in sym]
    if not live:
        return '<p>Waiting for the EA on the gold chart.</p>'
    received, sym = max(live)  # the gold chart MT5 sent most recently
    f = predict.LIVE[sym]
    with server.LOCK:
        c = [r for r in server.candles(sym, SHOW) if r[0] < f['t']]
    c = c[-SHOW + 1:] + [(f['t'], f['o'], f['h'], f['l'], f['c'], f['v'])]
    top, bottom = max(r[2] for r in c), min(r[3] for r in c)
    step = 305 / SHOW

    def y(p):
        return 10 + (top - p) / ((top - bottom) or 1) * 400

    out = ['<svg viewBox="0 0 360 430" style="width:100%;background:#000">']
    for n in range(9):
        p = bottom + (top - bottom) * n / 8
        out.append(f'<path d="M0 {y(p):.1f}H308" stroke="#333" stroke-dasharray="2"/>'
                   f'<text x="311" y="{y(p) + 3:.1f}" fill="#ccc" font-size="8">{p:.2f}</text>')
    for i, (t, o, h, l, cl, _) in enumerate(c):
        x = i * step + step / 2
        colour = '#00ff00' if cl >= o else '#ff3333'
        out.append(f'<path d="M{x:.1f} {y(h):.1f}V{y(l):.1f}" stroke="{colour}"/>'
                   f'<rect x="{x - step * 0.35:.1f}" y="{y(max(o, cl)):.1f}" width="{step * 0.7:.1f}" '
                   f'height="{max(0.8, abs(y(o) - y(cl))):.1f}" fill="{colour}"/>')
        if i % 15 == 0:  # gmtime shows the broker's clock, as MT5 does
            out.append(f'<text x="{x:.1f}" y="424" fill="#999" font-size="8">'
                       f'{time.strftime("%H:%M", time.gmtime(t))}</text>')
    last = c[-1][4]
    out.append(f'<path d="M0 {y(last):.1f}H308" stroke="#aaa"/>'
               f'<rect x="308" y="{y(last) - 6:.1f}" width="52" height="12" fill="#ddd"/>'
               f'<text x="311" y="{y(last) + 3:.1f}" fill="#000" font-size="9">{last:.2f}</text></svg>')
    age = time.time() - received
    state = '<b style="color:#00e676">LIVE</b>' if age < 5 else '<b style="color:#ff5252">STOPPED</b>'
    name, seconds = sym.rsplit('_', 1)
    return f'<p>{name} M{int(seconds) // 60} {state}, last price {age:.1f}s ago</p>' + ''.join(out)


plain_get = server.Handler.do_GET


def do_GET(self):
    if self.path.split('?')[0] != '/w/mirror' or self.client_address[0] != '127.0.0.1':
        return plain_get(self)
    body = windows.BAR + draw()
    if '?' in self.path:
        return self.reply(200, body, 'text/html')
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<noscript><meta http-equiv=refresh content=1></noscript>'
               f'<body style="{windows.STYLE}">{body}<script>async function u(){{try{{const r=await '
               'fetch("/w/mirror?live");if(r.ok)document.body.innerHTML=await r.text()}catch(e){}'
               'setTimeout(u,300)}setTimeout(u,300)</script>', 'text/html')


server.Handler.do_GET = do_GET
windows.BAR += '<a class=b style="background:#fff" href="/w/mirror">live gold</a>'

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
