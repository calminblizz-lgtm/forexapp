"""M15 structure trend as a direction guide for M5 scalpers. Starts the factory."""
import bisect
import threading

import lab
import keeper
import server
import structure

M15 = len(lab.NAMES)  # position of the extra input
lab.NAMES.append('M15 trend')
CURRENT = threading.local()
TRENDS = {}  # (chart, M15 candle time): trend
plain_inputs, plain_history, plain_tick, plain_invent = lab.inputs, lab.history, lab.tick, lab.invent


def name15(sym):
    return sym.rsplit('_', 1)[0] + '_900'


def trend(key, c, times, moment):
    """1 up, -1 down, 0 unknown, using only M15 candles closed by that moment."""
    i = bisect.bisect_right(times, moment - 900) - 1
    if i < 30 or moment - times[i] > 2700:
        return 0
    if (key, times[i]) not in TRENDS:
        TRENDS[key, times[i]] = structure.analyse(c[max(0, i - 100):i + 1])['trend']
    return TRENDS[key, times[i]]


def inputs(c):
    x, atr = plain_inputs(c)
    sym = getattr(CURRENT, 'sym', None)
    if sym:  # live entry
        value = 0
        if sym.endswith('_300'):
            h = list(server.candles(name15(sym), 200))
            value = trend(name15(sym), h, [r[0] for r in h], c[-1][0] + 300)
        x = x + [value]
    return x, atr


def history(sym):
    CURRENT.sym = None
    rows = plain_history(sym)
    with server.LOCK:
        h = list(server.candles(name15(sym), 3000)) if sym.endswith('_300') else []
    times = [r[0] for r in h]
    return [((x + [trend(name15(sym), h, times, k[0] + 300)], atr), k) for (x, atr), k in rows]


def tick(sym, f_time, bid, ask):
    if sym.endswith('_900'):  # direction only, never trades
        return 'NONE'
    CURRENT.sym = sym
    return plain_tick(sym, f_time, bid, ask)


def invent(sym):
    if sym.endswith('_900'):
        return
    plain_invent(sym)
    if not sym.endswith('_300'):
        return
    rows = history(sym)
    if len(rows) < 500:
        return
    spread, cut = server.SPREAD.get(sym, 0), int(len(rows) * 0.7)
    with server.LOCK:
        s = lab.state(sym)
    results = {side: lab.outcomes(rows, side, spread) for side in (1, -1)}
    better = []
    for p in s['pool']:
        if p['live'] or p['open'] or any(r[0] == M15 for r in p['rules']):
            continue
        rules = p['rules'] + [[M15, p['side'] > 0, 0.5 if p['side'] > 0 else -0.5]]
        past, n = lab.test(rules, rows, results[p['side']], 0, cut)
        unseen, m = lab.test(rules, rows, results[p['side']], cut, len(rows))
        if n >= 30 and m >= 15 and past >= 0.62 and unseen > p['unseen']:
            better.append((p['rules'], rules, past, unseen))
    with server.LOCK:
        s = lab.state(sym)
        for p in s['pool']:
            for old, rules, past, unseen in better:
                if p['rules'] == old and not p['live'] and not p['open']:
                    p.update(rules=rules, past=past, unseen=unseen)
        server.save('lab:' + sym, s)


lab.inputs, lab.history, lab.tick, lab.invent = inputs, history, tick, invent

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Scalper factory running with M15 direction. Open the forexapp app.')
    for job in (lab.factory, keeper.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
