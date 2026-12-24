"""Shows what the model has learnt, in words. Starts the engine."""
import threading

import mirror  # installs everything else
import account
import ai
import mathfx
import reversal
import server
import windows

# same order as the model's inputs
NAMES = (['uptrend', 'fresh upward break', 'fresh downward break', 'room to swing high', 'room to swing low',
          'liquidity sweep', 'height above demand zone', 'height above supply zone', 'upper wick', 'lower wick',
          'bullish candle body', '10-candle rise', 'high volume', 'buying order flow',
          'IV skew', 'IV level', 'positive gamma', 'net delta', 'theta/vega', 'total delta']
         + mathfx.NAMES + [None, 'room to call wall', 'height above put wall', 'put/call ratio', 'rising IV',
                           'rising skew', 'rising put/call'])
TITLES = ('A break above the swing high', 'A break below the swing low', 'A reversal')


def lessons(weights):
    pairs = [(w, n) for w, n in zip(weights, NAMES) if n and abs(w) > 0.001]
    top = sorted(pairs, key=lambda p: -abs(p[0]))[:5]
    return windows.T([('When there is', 'Chance goes', 'Strength')] + [
        (n, 'up' if w > 0 else 'down', f'{abs(w):.3f}') for w, n in top])


def learned():
    out = '<p>These are tendencies it has found so far, not proven rules. They change as it learns.</p>'
    for sym in list(server.SPREAD):
        with server.LOCK:
            m = server.load(reversal.KEY + sym)
        out += f'<h3>{sym}</h3>'
        if 'heads' not in m:
            out += '<p>Nothing learnt yet.</p>'
            continue
        for k, title in enumerate(TITLES):
            seen, right = m['seen'][k], m['right'][k]
            usual = 100 * sum(seen) / len(seen) if seen else 0
            hit = 100 * sum(right) / len(right) if right else 0
            if len(right) < 30:
                verdict = 'too few confident calls to judge'
            elif hit > usual + 10:
                verdict = 'some sign of skill'
            else:
                verdict = 'no clear skill yet'
            out += (f'<h4>{title}</h4><p>Happens {usual:.0f}% of the time ({len(seen)} cases). Its confident calls: '
                    f'{hit:.0f}% right of {len(right)}. <b>{verdict}</b></p>' + lessons(m['heads'][k]))
        out += (f"<p>Trade calls: {ai.average(m):+.3f}R average over {len(m['scores'])}. "
                f"Proven enough for demo: {'yes' if ai.proven(m) else 'no'}</p>")
    with server.LOCK:
        a = account.load()
    return out + f"<h3>$ account</h3><p>Balance ${a['balance']:.2f} after {len(a['history'])} closed trades</p>"


windows.WINDOWS['learned'] = learned
windows.BAR += '<a class=b style="background:#f48fb1" href="/w/learned">learned</a>'

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
