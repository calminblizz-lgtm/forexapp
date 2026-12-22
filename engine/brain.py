"""200 price-action/volume signals and an evolutionary strategy inventor."""
import random

PERIODS = [3, 5, 8, 10, 14, 20, 30, 50, 100, 200]
WARMUP = 201


def features(c):
    """c: list of (time, o, h, l, c, v). Returns 200 values for the last candle."""
    out = []
    _, o, h, l, cl, v = c[-1]
    for n in PERIODS:
        w = c[-n - 1:]
        p, prev = w[1:], w[:-1]
        closes = [x[4] for x in p]
        hi = max(x[2] for x in p)
        lo = min(x[3] for x in p)
        ph = max(x[2] for x in prev)
        pl = min(x[3] for x in prev)
        rng = (hi - lo) or 1e-9
        atr = sum(x[2] - x[3] for x in p) / n or 1e-9
        mean = sum(closes) / n
        sd = (sum((x - mean) ** 2 for x in closes) / n) ** 0.5 or 1e-9
        ema = prev[0][4]
        for x in closes:
            ema += 2 / (n + 1) * (x - ema)
        d = [b[4] - a[4] for a, b in zip(prev, p)]
        up = sum(x for x in d if x > 0)
        path = sum(abs(x) for x in d) or 1e-9
        vol = sum(x[5] for x in p) or 1e-9
        # tick-volume delta is a proxy, not true order flow
        delta = sum(x[5] * (x[4] - x[1]) / ((x[2] - x[3]) or 1e-9) for x in p)
        bull = bear = 0
        for i in range(2, len(w)):
            bull += w[i][3] > w[i - 2][2]
            bear += w[i][2] < w[i - 2][3]
        out += [
            (cl - mean) / atr,
            (cl - ema) / atr,
            up / path,
            (cl - w[0][4]) / atr,
            (cl - lo) / rng,
            (cl - ph) / atr,                    # break of structure up
            (pl - cl) / atr,                    # break of structure down
            (h - ph) / atr if cl < ph else 0,   # buy-side liquidity sweep
            (pl - l) / atr if cl > pl else 0,   # sell-side liquidity sweep
            v * n / vol,
            delta / vol,
            (cl - mean) / sd,
            (h - l) / atr,
            (cl - w[0][4]) / path,
            sum(x[4] - x[1] for x in p) / (atr * n),
            bull / n,                           # bullish fair value gaps
            bear / n,                           # bearish fair value gaps
            (cl - (hi + lo) / 2) / rng,         # premium / discount
            sum(x > 0 for x in d) / n,
            (cl - sum(x[4] * x[5] for x in p) / vol) / atr,  # VWAP distance
        ]
    return out


def atr14(c, i):
    return sum(x[2] - x[3] for x in c[i - 13:i + 1]) / 14


def matches(s, row):
    return all((row[k] > t) == above for k, above, t in s['rules'])


def backtest(s, c, f, start, end, spread):
    """R results. Enter next open; stop counts first."""
    res, i = [], start
    while i < end - 1:
        if not matches(s, f[i]):
            i += 1
            continue
        side = s['side']
        risk = atr14(c, i) * s['sl'] or 1e-9
        entry = c[i + 1][1]
        j = i + 1
        while j < end:
            _, _, h, l, _, _ = c[j]
            if (l <= entry - risk) if side > 0 else (h >= entry + risk):
                res.append(-1 - spread / risk)
                break
            if (h >= entry + risk * s['rr']) if side > 0 else (l <= entry - risk * s['rr']):
                res.append(s['rr'] - spread / risk)
                break
            j += 1
        i = j + 1
    return res


def score(r):
    if len(r) < 30:
        return -99
    m = sum(r) / len(r)
    sd = (sum((x - m) ** 2 for x in r) / len(r)) ** 0.5 or 1e-9
    return m / sd * len(r) ** 0.5


def invent(c, spread, old=None, generations=15, size=120):
    """Evolve on 70% of data; keep only if it survives the unseen 30%."""
    if len(c) < 1500:
        return None
    f = [None] * WARMUP + [features(c[i - WARMUP:i + 1]) for i in range(WARMUP, len(c))]
    cut = int(len(c) * 0.7)

    def rule():
        k = random.randrange(200)
        return [k, random.random() < 0.5, f[random.randrange(WARMUP, cut)][k]]

    def new():
        return {'side': random.choice([1, -1]), 'sl': random.choice([1, 1.5, 2, 3]),
                'rr': random.choice([1, 1.5, 2, 3]), 'rules': [rule(), rule()]}

    pop = ([old] if old else []) + [new() for _ in range(size)]
    for _ in range(generations):
        pop.sort(key=lambda s: score(backtest(s, c, f, WARMUP, cut, spread)), reverse=True)
        best = pop[:size // 5]
        kids = []
        while len(best) + len(kids) < size:
            a, b = random.sample(best, 2)
            child = dict(a, rules=[random.choice(a['rules']), random.choice(b['rules'])])
            if random.random() < 0.5:
                child['rules'][random.randrange(2)] = rule()
            kids.append(child if random.random() < 0.8 else new())
        pop = best + kids
    champ = pop[0]
    r = backtest(champ, c, f, cut, len(c), spread)
    if len(r) < 30 or sum(r) / len(r) <= 0.05:
        return None
    return dict(champ, edge=sum(r) / len(r), trades=len(r))
