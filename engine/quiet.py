"""Hides the harmless error from a page closed early. Starts the engine."""
import sys
import threading

import learned  # installs everything else
import server
import windows

plain_error = server.ThreadingHTTPServer.handle_error


def handle_error(self, request, client_address):
    if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
        plain_error(self, request, client_address)  # real errors still show


server.ThreadingHTTPServer.handle_error = handle_error

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
