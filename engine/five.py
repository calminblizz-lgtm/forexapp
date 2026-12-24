"""Five scalpers improved side by side. One trades once it wins 80% of its historical trades.

Starts the factory.
"""
import random
import threading

import higher  # M15 direction, on top of the factory
import keeper
import lab
import server

SLOTS, TARGET, MIN_TRADES, TRIES = 5, 0.80, 30, 400


def shape(side, rules):
    """Two scalpers must differ in direction or in what they look at."""
    return side, tuple(sorted(r[0] for r in rules))


def change(rows, side, rules):
    rules = [list(r) for r in rules]
    pick = random.random()
    if pick < 0.1:
        side = -side
    elif pick < 0.3 and len(rules) < 3:
        rules.append(lab.rule(rows))
    elif pick < 0.4 and len(rules) > 1:
        rules.pop(random.randrange(len(rules)))
    elif pick < 0.7:
        r = random.choice(rules)
        r[2] = random.choice(rows)[0][0][r[0]]
    else:
        rules[random.randrange(len(rules))] = lab.rule(rows)
    return side, rules


def invent(sym):
    if sym.endswith('_900'):
        return
    rows = lab.history(sym)
    if len(rows) < 500:
        return
    spread, cut = server.SPREAD.get(sym, 0), int(len(rows) * 0.7)
    results = {side: lab.outcomes(rows, side, spread) for side in (1, -1)}

    def score(side, rules):
        rate, n = lab.test(rules, rows, results[side], 0, len(rows))
        return (rate if n >= MIN_TRADES else n / MIN_TRADES - 1), n

    with server.LOCK:
        old = lab.state(sym)['pool'][:SLOTS]
    slots = []
    for k in range(SLOTS):
        if k < len(old):
            side, rules = old[k]['side'], old[k]['rules']
        else:
            side, rules = random.choice((1, -1)), [lab.rule(rows)]
        best = score(side, rules)
        taken = [shape(s, r) for s, r in slots]
        for _ in range(TRIES):
            s, r = change(rows, side, rules)
            value = score(s, r)
            if value > best and shape(s, r) not in taken:
                side, rules, best = s, r, value
        slots.append((side, rules))

    with server.LOCK:
        s = lab.state(sym)
        pool = []
        for side, rules in slots:
            same = [p for p in s['pool'] if p['side'] == side and p['rules'] == rules]
            p = same[0] if same else {'side': side, 'rules': rules, 'live': [], 'open': None}
            p['past'], p['n'] = lab.test(rules, rows, results[side], 0, len(rows))
            p['unseen'] = lab.test(rules, rows, results[side], cut, len(rows))[0]  # recent 30%, shown only
            pool.append(p)
        s['pool'] = pool
        s['tried'] += SLOTS * TRIES
        server.save('lab:' + sym, s)


def proven(p):
    return p.get('n', 0) >= MIN_TRADES and p.get('past', 0) >= TARGET


plain_page = lab.page


def page():
    return plain_page().replace('Goal: 70% of the last 30 live tests',
                                'Five scalpers. Orders start at 80% on history (30 trades or more). '
                                '"Unseen" here means the newest 30% of that history.')


lab.invent, lab.proven, lab.page = invent, proven, page

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Five scalpers running. Open the forexapp app.')
    for job in (lab.factory, keeper.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
