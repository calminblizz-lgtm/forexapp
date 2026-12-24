"""Starts the scalper factory once, holding a wakelock so it keeps running in the background."""
import os
import socket
import subprocess
import sys

HOME = os.path.dirname(os.path.abspath(__file__))
try:
    subprocess.call(['termux-wake-lock'])
except OSError:
    print('Could not take the wakelock: tap Acquire wakelock in the Termux notification')
with socket.socket() as s:
    if s.connect_ex(('127.0.0.1', 8000)) == 0:
        sys.exit('Engine is already running')
os.execv(sys.executable, [sys.executable, os.path.join(HOME, 'higher.py')])
