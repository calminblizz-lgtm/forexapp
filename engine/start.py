"""Starts the engine, dashboard and data fetcher once."""
import os
import socket
import subprocess
import sys

HOME = os.path.dirname(os.path.abspath(__file__))
with socket.socket() as s:
    if s.connect_ex(('127.0.0.1', 8000)) == 0:
        sys.exit('Engine is already running')
subprocess.Popen([sys.executable, os.path.join(HOME, 'sources.py')])
os.execv(sys.executable, [sys.executable, os.path.join(HOME, 'reversal.py')])
