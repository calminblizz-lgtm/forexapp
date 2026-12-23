"""Gold and USDJPY: fixed summary screen, predictor, options data, noise filter and backups."""
import threading

import keeper

keeper.restore()  # must run before the database is opened

import monitor
import noise
import options
import predict
import server

ALLOWED = ('XAUUSD', 'USDJPY')


def allowed(sym):
    return any(pair in sym for pair in ALLOWED)


# only these two get live ticks and options data
monitor.SYMBOLS[:] = ['frxXAUUSD', 'frxUSDJPY']
for name in list(monitor.TICKS):
    if name not in monitor.SYMBOLS:
        del monitor.TICKS[name]
for name in ('EURUSD', 'GBPUSD'):
    options.MAP.pop(name, None)

plain_view = monitor.symbol_view
plain_signal = server.signal
plain_trade = predict.trade
full_page = monitor.page


def view(sym):
    with server.LOCK:
        text = noise.check(sym)[1]
    return plain_view(sym) + predict.view(sym) + f'<p>Noise filter: {text}</p>'


def summary():
    """One screen that stays in place; only the numbers change."""
    ticks = [('Symbol', 'Live price')]
    ticks += [(s[3:], q[0][1] if q else 'waiting') for s, q in monitor.TICKS.items()]
    rows = [('Chart', 'Price', 'Up', 'Hit', 'Paper', 'Market')]
    for sym in list(server.SPREAD):
        with server.LOCK:
            s = server.load(sym)
            m = server.load(predict.KEY + sym)
            c = server.candles(sym, 1)
            noisy = noise.check(sym)[0]
        live, hits, p = predict.LIVE.get(sym), m.get('hits', []), s['open']
        rows.append((sym.replace('YAHOO_', 'Y:'),
                     live['c'] if live else (c[-1][4] if c else '-'),
                     f"{100 * m['p']:.0f}%" if 'p' in m else '-',
                     f'{100 * sum(hits) / len(hits):.0f}%' if hits else '-',
                     ('BUY' if p['side'] > 0 else 'SELL') if p else 'none',
                     'noisy' if noisy else 'clean'))
    charts = monitor.table(rows) if len(rows) > 1 else '<p>Waiting for candles.</p>'
    return ('<div style="font-size:13px"><h3>forexapp</h3>' + monitor.table(ticks) + '<br>' + charts +
            f'<p>{keeper.STATUS[0]}</p><p><a style="color:#8cf" href="/details">Full workings</a></p></div>')


def do_GET(self):
    if self.path != '/details' or self.client_address[0] != '127.0.0.1':
        return plain_get(self)
    self.reply(200, '<meta name=viewport content="width=device-width">'
               '<body style="font-family:sans-serif;background:#111;color:#eee">'
               '<p><a style="color:#8cf" href="/">Back</a> | <a style="color:#8cf" href="/details">Refresh</a></p>'
               + full_page(), 'text/html')


def signal(sym):
    """Other charts are ignored; noisy entries are cancelled."""
    if not allowed(sym):
        server.SPREAD.pop(sym, None)
        return 'NONE'
    out = plain_signal(sym)
    if out != 'NONE' and noise.check(sym)[0]:
        s = server.load(sym)
        s['open'] = None
        server.save(sym, s)
        return 'NONE'
    return out


def trade(sym, spread):
    if not allowed(sym) or noise.check(sym)[0]:
        return 'NONE'
    return plain_trade(sym, spread)


plain_get = server.Handler.do_GET
server.Handler.do_GET = do_GET
server.Handler.log_message = lambda *args: None  # no request lines in Termux
monitor.symbol_view = view
monitor.page = summary
server.signal = signal
predict.trade = trade

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running. Open the forexapp app.')
    for job in (keeper.learn, keeper.run, monitor.deriv, predict.run, options.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
