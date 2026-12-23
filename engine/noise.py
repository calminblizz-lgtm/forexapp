"""Blocks new trades in choppy or spiking markets."""
import server

MIN_EFFICIENCY = 0.3  # net move / total path over 20 candles
MAX_SPIKE = 3.0       # last candle range / average range


def check(sym):
    """Returns (noisy, description)."""
    c = server.candles(sym, 21)
    if len(c) < 21:
        return True, 'not enough candles'
    closes = [x[4] for x in c]
    path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
    efficiency = abs(closes[-1] - closes[0]) / path if path else 0
    average = sum(x[2] - x[3] for x in c[:-1]) / 20
    spike = (c[-1][2] - c[-1][3]) / average if average else 0
    noisy = efficiency < MIN_EFFICIENCY or spike > MAX_SPIKE
    return noisy, f"{'noisy, no new trades' if noisy else 'clean'} (efficiency {efficiency:.2f}, spike {spike:.1f}x)"
