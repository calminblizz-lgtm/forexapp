"""Quantitative features from the latest candles (needs at least 101)."""
import math

NAMES = ['Volatility ratio (Garman-Klass)', 'Hurst exponent', 'Kalman trend gap',
         'Mean reversion speed (OU)', 'Regression trend t-stat', 'Return skew']


def mean(a):
    return sum(a) / len(a)


def var(a):
    m = mean(a)
    return sum((x - m) ** 2 for x in a) / len(a)


def slope(x, y):
    mx, my = mean(x), mean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (var(x) * len(x) or 1e-12)


def gk(c):
    k = 2 * math.log(2) - 1
    return math.sqrt(max(1e-12, mean([0.5 * math.log(h / l) ** 2 - k * math.log(cl / o) ** 2
                                      for _, o, h, l, cl, _ in c])))


def values(c):
    p = [math.log(x[4]) for x in c[-101:]]
    r = [b - a for a, b in zip(p, p[1:])]
    sd = math.sqrt(var(r)) or 1e-9

    lags = [2, 4, 8, 16]
    spread = [math.log(var([p[i] - p[i - n] for i in range(n, len(p))]) or 1e-18) for n in lags]
    hurst = slope([math.log(n) for n in lags], spread) / 2

    est, err, noise = p[0], 1.0, sd * sd
    for z in p[1:]:
        err += noise * 0.1
        gain = err / (err + noise)
        est += gain * (z - est)
        err *= 1 - gain

    speed = -slope(p[:-1], r)

    y, x = p[-50:], list(range(50))
    b = slope(x, y)
    a = mean(y) - b * mean(x)
    resid = sum((v - a - b * i) ** 2 for i, v in zip(x, y))
    t = b / (math.sqrt(resid / 48 / (var(x) * 50)) or 1e-12)

    m = mean(r)
    skew = mean([((v - m) / sd) ** 3 for v in r])
    return [gk(c[-20:]) / gk(c[-100:]), hurst, (p[-1] - est) / sd, speed, t, skew]


def features(c):
    """The same values scaled to roughly -1..1 for the model."""
    v = values(c)
    scaled = [v[0] - 1, (v[1] - 0.5) * 2, v[2] / 3, v[3] * 10, v[4] / 10, v[5] / 3]
    return [max(-1, min(1, s)) for s in scaled]
