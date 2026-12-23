"""The dashboard plus the live predictor and options data."""
import threading

import monitor
import options
import predict
import server

plain_view = monitor.symbol_view
monitor.symbol_view = lambda sym: plain_view(sym) + predict.view(sym)

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    for job in (server.learn, monitor.deriv, predict.run, options.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
