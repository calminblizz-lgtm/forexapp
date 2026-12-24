"""Aggressive scalping from live predictions. The EA only places these on a demo account
unless AllowLive is switched on. Starts the engine."""
import threading

import quiet  # installs everything else
import account
import app
import predict
import server
import windows

STRENGTH = 0.05  # how sure the model must be, from 0 to 1
RISK = 1.0       # percent per trade; the EA also caps the lot size
LAST = {}        # one order per candle on each chart


def scalp(sym, spread):
    """Called with server.LOCK held, for each live price."""
    f = predict.LIVE[sym]
    if LAST.get(sym) == f['t']:
        return 'NONE'
    q, dist = account.opinion(sym, f)
    stop = dist / 1.5  # one average candle range: short scalping target and stop
    if abs(q) <= STRENGTH or stop <= 0 or stop < 3 * spread:
        return 'NONE'
    LAST[sym] = f['t']
    side = 'BUY' if q > 0 else 'SELL'
    print(f'{sym}: {side} sent to MT5 (strength {abs(q):.2f}, stop and target {stop:.5g})')
    return f'{side},{stop:.6f},{stop:.6f},{RISK:.2f}'


app.plain_trade = scalp  # the noise filter still runs first

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running as an AGGRESSIVE SCALPER. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
