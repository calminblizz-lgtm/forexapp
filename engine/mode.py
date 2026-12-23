"""Aggressive trading mode. Starts the engine."""
import threading

import account  # installs everything else
import ai
import noise
import server
import windows

account.RISK = 0.05          # virtual account: 5% per trade (was 1%)
ai.SURE = 0.1                # acts on weaker opinions (was 0.2)
noise.MIN_EFFICIENCY = 0.15  # trades in choppier markets (was 0.3)

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Engine running in AGGRESSIVE mode. Open the forexapp app.')
    for name, (job, _) in windows.JOBS.items():
        threading.Thread(target=job, name=name, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
