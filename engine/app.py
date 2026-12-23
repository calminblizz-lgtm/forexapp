"""The dashboard plus the live predictor, options data, noise filter and backups."""
import threading

import keeper

keeper.restore()  # must run before the database is opened

import monitor
import noise
import options
import predict
import server

plain_view = monitor.symbol_view
plain_signal = server.signal
plain_trade = predict.trade


def view(sym):
    with server.LOCK:
        text = noise.check(sym)[1]
    return plain_view(sym) + predict.view(sym) + f'<p>Noise filter: {text}<br>Learning: {keeper.STATUS[0]}</p>'


def signal(sym):
    """Evolved strategies: paper trades still close as before; noisy entries are cancelled."""
    out = plain_signal(sym)
    if out != 'NONE' and noise.check(sym)[0]:
        s = server.load(sym)
        s['open'] = None
        server.save(sym, s)
        return 'NONE'
    return out


def trade(sym, spread):
    return 'NONE' if noise.check(sym)[0] else plain_trade(sym, spread)


monitor.symbol_view = view
server.signal = signal
predict.trade = trade

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    for job in (keeper.learn, keeper.run, monitor.deriv, predict.run, options.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
