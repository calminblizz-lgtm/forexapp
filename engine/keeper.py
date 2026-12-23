"""Backs up data.db to phone storage, restores it, and remembers strategies.

Import and call restore() before importing server, which opens the database.
"""
import glob
import os
import shutil
import sqlite3
import time

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data.db')
SHARED = os.path.expanduser('~/storage/shared')
FOLDER = os.path.join(SHARED, 'forexapp_backup')
STATUS = ['no backup yet']


def healthy(path):
    if not os.path.exists(path):
        return False
    try:
        db = sqlite3.connect(path)
        ok = db.execute('pragma quick_check').fetchone()[0] == 'ok'
        ok = ok and db.execute('select count(*) from state').fetchone()[0] > 0
        db.close()
        return ok
    except sqlite3.Error:
        return False


def restore():
    if healthy(DB):
        return
    for path in sorted(glob.glob(FOLDER + '/*.db'), key=os.path.getmtime, reverse=True):
        if healthy(path):
            if os.path.exists(DB):
                os.replace(DB, DB + '.damaged')
            shutil.copy(path, DB)
            print('Learning restored from', path)
            return


def backup():
    if not os.path.isdir(SHARED):
        STATUS[0] = 'NOT backing up: run termux-setup-storage'
        return
    if not healthy(DB):
        return
    os.makedirs(FOLDER, exist_ok=True)
    temp = DB + '.tmp'
    source, target = sqlite3.connect(DB), sqlite3.connect(temp)
    source.backup(target)
    source.close()
    target.close()
    for name in ('latest.db', time.strftime('day-%a.db')):
        shutil.copy(temp, os.path.join(FOLDER, name + '.part'))
        os.replace(os.path.join(FOLDER, name + '.part'), os.path.join(FOLDER, name))
    os.remove(temp)
    STATUS[0] = 'last backup ' + time.strftime('%d %b %H:%M')


def run():
    while True:
        time.sleep(120)
        try:
            backup()
        except Exception as e:
            STATUS[0] = f'backup failed: {e}'


def learn():
    """Same hourly learning, but a strategy that stops passing is kept and evolved again."""
    import brain
    import server
    done = {}
    while True:
        time.sleep(60)
        for sym, spread in list(server.SPREAD.items()):
            if time.time() - done.get(sym, 0) < 3600:
                continue
            with server.LOCK:
                c = server.candles(sym, 6000)
                s = server.load(sym)
            seed = s['strategy'] or s.get('memory')
            found = brain.invent(c, spread, seed)
            done[sym] = time.time()
            with server.LOCK:
                s = server.load(sym)
                s['strategy'] = found
                if found or seed:
                    s['memory'] = found or seed
                server.save(sym, s)
