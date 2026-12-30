"""Tunes and tests all five robots by itself on stored candles, with or without internet.

Starts the engine.
"""
import os
import random
import shutil
import threading
import time

import replay  # installs everything else
import export
import keeper
import lab
import robots
import server

BARS, TRIES, TURNS = 10000, 10, 6
STATUS = {'round': 0, 'tried': 0, 'note': 'starting'}


def stored():
    """Gold M5 charts already saved on the phone."""
    with server.LOCK:
        rows = server.DB.execute('select distinct sym from candles').fetchall()
    return [r[0] for r in rows if 'XAU' in r[0] and r[0].endswith('_300')]


def restore_spreads():
    """So testing works after a restart before MT5 has connected."""
    syms = stored()
    with server.LOCK:
        saved = server.load('spread').get('v', {})
    for sym in syms:
        server.SPREAD.setdefault(sym, saved.get(sym, 0.16))


def tune(k, old, d, cut, spread):
    best = old['p'] if old else robots.params(k)
    value = robots.score(robots.backtest(k, best, d, 0, cut, spread))
    for _ in range(TRIES):
        p = robots.params(k)
        if random.random() < 0.6:
            key = random.choice(['sl', 'tp', 'a', 'b'])
            p = dict(best, **{key: p[key]})
        if k == 4 and p['b'] <= p['a']:
            continue
        new = robots.score(robots.backtest(k, p, d, 0, cut, spread))
        STATUS['tried'] += 1
        if new > value:
            best, value = p, new
    return best


def one_round(sym):
    with server.LOCK:
        c = list(server.candles(sym, BARS))
        found = server.load('robots').get('robots', {})
        server.save('spread', {'v': dict(server.SPREAD)})
    if len(c) < 1000:
        STATUS['note'] = f'only {len(c)} candles stored; run SendHistory in MT5 once'
        return False
    d, cut, spread = robots.prepare(c), int(len(c) * 0.7), server.SPREAD[sym]
    for turn in range(TURNS):  # the robots take turns, so all of them progress together
        for k, name in enumerate(robots.NAMES):
            old = found.get(name)
            if turn and old and robots.ready(old):
                continue
            # a passing robot is only re-checked on the latest candles
            p = old['p'] if old and robots.ready(old) else tune(k, old, d, cut, spread)
            found[name] = {'p': p, 'past': robots.backtest(k, p, d, 0, cut, spread),
                           'unseen': robots.backtest(k, p, d, cut, len(c), spread)}
            with server.LOCK:
                server.save('robots', {'robots': found})
            STATUS['note'] = f'testing {name} on {len(c)} candles'
    passed = 0
    for k, name in enumerate(robots.NAMES):
        robots.save(k, found[name])
        path = os.path.join(export.FOLDER, name + '.mq5')
        if robots.ready(found[name]) and os.path.exists(path):
            passed += 1
            shutil.copy(path, os.path.join(export.FOLDER, 'READY_' + name + '.mq5'))
    STATUS['round'] += 1
    STATUS['note'] = f'{passed} of 5 meet the requirements'
    return passed == 5


def run():
    while True:
        done = False
        try:
            restore_spreads()
            for sym in stored()[:1]:
                done = one_round(sym)
        except Exception as e:
            STATUS['note'] = f'error: {e}'
            print('auto tuning error:', e)
        time.sleep(600 if done else 5)


plain_page = lab.page


def page():
    return (f'<p style="color:#80d8ff">Automatic testing: round {STATUS["round"]}, {STATUS["tried"]} versions '
            f'tried. {STATUS["note"]}</p>') + plain_page()


lab.page = page

if __name__ == '__main__':
    restore_spreads()
    print('EA token:', server.TOKEN)
    print('Automatic testing is running. Open the forexapp app.')
    for job in (lab.factory, keeper.run, run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
