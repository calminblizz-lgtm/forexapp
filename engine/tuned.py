"""Remembers moving averages so tuning runs fast. Starts the engine."""
import threading

import robots  # installs everything else
import keeper
import lab
import server

plain_ema = robots.ema
CACHE = {}


def ema(values, n):
    key = (id(values), n)
    hit = CACHE.get(key)
    if hit and hit[0] is values:
        return hit[1]
    out = plain_ema(values, n)
    if len(CACHE) > 200:
        CACHE.clear()
    CACHE[key] = (values, out)
    return out


robots.ema = ema

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Five robots are being tuned; files go to Download. Open the forexapp app.')
    for job in (lab.factory, keeper.run, robots.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
