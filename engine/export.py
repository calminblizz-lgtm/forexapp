"""Writes each M5 scalper as a standalone MT5 expert advisor into Download. Starts the engine."""
import os
import threading

import five  # installs the five scalpers
import keeper
import lab
import server

FOLDER = os.path.expanduser('~/storage/shared/Download')

TEMPLATE = r'''// __ABOUT__
#include <Trade/Trade.mqh>
input double Lot = 0.01;
input bool AllowLive = false;
input long Magic = __MAGIC__;
const int Side = __SIDE__;
const int RI[] = {__RI__};
const int RA[] = {__RA__};
const double RV[] = {__RV__};
CTrade trade;
datetime lastBar = 0;

double Clip(double v) { return MathMax(-1.0, MathMin(1.0, v)); }

void Analyse(const MqlRates &c[], int n, int &trend, double &hi, double &lo, int &bu, int &bd, int &sw)
{
   trend = 0; hi = 0; lo = 0; bu = 0; bd = 0; sw = 0;
   for(int i = 6; i < n; i++)
   {
      int j = i - 3;
      double top = c[j - 3].high, low = c[j - 3].low;
      for(int k = j - 3; k <= i; k++) { top = MathMax(top, c[k].high); low = MathMin(low, c[k].low); }
      if(c[j].high == top) hi = c[j].high;
      if(c[j].low == low) lo = c[j].low;
      if(hi > 0)
      {
         if(c[i].close > hi) { if(i >= n - 3) bu = 1; trend = 1; hi = 0; }
         else if(c[i].high > hi && i >= n - 3) sw = -1;
      }
      if(lo > 0)
      {
         if(c[i].close < lo) { if(i >= n - 3) bd = 1; trend = -1; lo = 0; }
         else if(c[i].low < lo && i >= n - 3) sw = 1;
      }
   }
}

double Slope(const double &x[], const double &y[], int n)
{
   double mx = 0, my = 0, top = 0, bottom = 0;
   for(int i = 0; i < n; i++) { mx += x[i] / n; my += y[i] / n; }
   for(int i = 0; i < n; i++) { top += (x[i] - mx) * (y[i] - my); bottom += (x[i] - mx) * (x[i] - mx); }
   return top / (bottom == 0 ? 1e-12 : bottom);
}

double Var(const double &a[], int n)
{
   double m = 0, s = 0;
   for(int i = 0; i < n; i++) m += a[i] / n;
   for(int i = 0; i < n; i++) s += (a[i] - m) * (a[i] - m) / n;
   return s;
}

double GK(const MqlRates &c[], int from)
{
   double s = 0;
   for(int i = from; i < 101; i++)
      s += 0.5 * MathPow(MathLog(c[i].high / c[i].low), 2) - (2 * MathLog(2) - 1) * MathPow(MathLog(c[i].close / c[i].open), 2);
   return MathSqrt(MathMax(1e-12, s / (101 - from)));
}

bool Inputs(double &x[], double &atr)
{
   MqlRates c[], h[];
   if(CopyRates(_Symbol, PERIOD_M5, 1, 101, c) != 101) return false;
   atr = 0;
   for(int i = 87; i < 101; i++) atr += (c[i].high - c[i].low) / 14;
   if(atr <= 0) return false;
   double close = c[100].close;

   int trend, bu, bd, sw; double hi, lo;
   Analyse(c, 101, trend, hi, lo, bu, bd, sw);
   x[0] = trend; x[1] = bu; x[2] = bd;
   x[3] = hi > 0 ? Clip((hi - close) / atr / 5) : 0;
   x[4] = lo > 0 ? Clip((lo - close) / atr / 5) : 0;
   x[5] = sw;

   double p[101], r[100], prev[100];
   for(int i = 0; i < 101; i++) p[i] = MathLog(c[i].close);
   for(int i = 0; i < 100; i++) { r[i] = p[i + 1] - p[i]; prev[i] = p[i]; }
   double sd = MathSqrt(Var(r, 100)); if(sd == 0) sd = 1e-9;

   double lx[4], ly[4];
   int lags[4] = {2, 4, 8, 16};
   for(int k = 0; k < 4; k++)
   {
      double d[]; ArrayResize(d, 101 - lags[k]);
      for(int i = lags[k]; i < 101; i++) d[i - lags[k]] = p[i] - p[i - lags[k]];
      double v = Var(d, 101 - lags[k]);
      lx[k] = MathLog((double)lags[k]); ly[k] = MathLog(v == 0 ? 1e-18 : v);
   }
   double hurst = Slope(lx, ly, 4) / 2;

   double est = p[0], err = 1, noise = sd * sd;
   for(int i = 1; i < 101; i++)
   {
      err += noise * 0.1;
      double gain = err / (err + noise);
      est += gain * (p[i] - est);
      err *= 1 - gain;
   }

   double tx[50], ty[50], mx = 24.5, my = 0, resid = 0;
   for(int i = 0; i < 50; i++) { tx[i] = i; ty[i] = p[51 + i]; my += ty[i] / 50; }
   double b = Slope(tx, ty, 50), a = my - b * mx;
   for(int i = 0; i < 50; i++) resid += MathPow(ty[i] - a - b * i, 2);
   double se = MathSqrt(resid / 48 / (Var(tx, 50) * 50)); if(se == 0) se = 1e-12;

   double mean = 0, skew = 0;
   for(int i = 0; i < 100; i++) mean += r[i] / 100;
   for(int i = 0; i < 100; i++) skew += MathPow((r[i] - mean) / sd, 3) / 100;

   x[6] = Clip(GK(c, 81) / GK(c, 1) - 1);
   x[7] = Clip((hurst - 0.5) * 2);
   x[8] = Clip((p[100] - est) / sd / 3);
   x[9] = Clip(-Slope(prev, r, 100) * 10);
   x[10] = Clip(b / se / 10);
   x[11] = Clip(skew / 3);

   double size = c[100].high - c[100].low; if(size == 0) size = 1e-9;
   double volume = 0;
   for(int i = 0; i < 101; i++) volume += (double)c[i].tick_volume / 101;
   if(volume == 0) volume = 1;
   x[12] = (close - c[97].close) / atr;
   x[13] = (close - c[90].close) / atr;
   x[14] = (c[100].high - MathMax(c[100].open, close)) / size;
   x[15] = (MathMin(c[100].open, close) - c[100].low) / size;
   x[16] = (close - c[100].open) / atr;
   x[17] = c[100].tick_volume / volume;

   x[18] = 0;
   int n = CopyRates(_Symbol, PERIOD_M15, 1, 101, h);
   if(n > 30 && c[100].time + 300 - h[n - 1].time <= 2700)
   {
      int t15, u, d, s; double a15, b15;
      Analyse(h, n, t15, a15, b15, u, d, s);
      x[18] = t15;
   }
   for(int i = 0; i < 19; i++) x[i] = NormalizeDouble(x[i], 3);
   return true;
}

int OnInit() { trade.SetExpertMagicNumber(Magic); trade.SetTypeFillingBySymbol(_Symbol); return INIT_SUCCEEDED; }

void OnTick()
{
   bool open = false;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != Magic) continue;
      open = true;
      if(TimeCurrent() - PositionGetInteger(POSITION_TIME) >= 20 * 300) trade.PositionClose(ticket);
   }
   datetime bar = iTime(_Symbol, PERIOD_M5, 0);
   if(bar == lastBar) return;
   double x[19], atr;
   if(!Inputs(x, atr)) return;
   lastBar = bar;
   if(open) return;
   if(!AllowLive && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO) return;
   for(int k = 0; k < ArraySize(RI); k++)
      if((x[RI[k]] > RV[k]) != (RA[k] == 1)) return;
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if(atr < 3 * (ask - bid)) return;
   if(Side > 0) trade.Buy(Lot, _Symbol, ask, NormalizeDouble(ask - atr, _Digits), NormalizeDouble(ask + atr, _Digits));
   else trade.Sell(Lot, _Symbol, bid, NormalizeDouble(bid + atr, _Digits), NormalizeDouble(bid - atr, _Digits));
}
'''


def code(sym, number, p):
    rules = p['rules']
    values = {
        '__ABOUT__': f"forexapp scalper {number} for {sym.rsplit('_', 1)[0]} M5. "
                     f"Past {100 * p['past']:.0f}% of {p['n']} trades, newest 30%: {100 * p['unseen']:.0f}%",
        '__MAGIC__': str(270000 + number), '__SIDE__': str(p['side']),
        '__RI__': ', '.join(str(r[0]) for r in rules),
        '__RA__': ', '.join(str(int(r[1])) for r in rules),
        '__RV__': ', '.join(repr(float(r[2])) for r in rules)}
    text = TEMPLATE
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def export(sym):
    with server.LOCK:
        pool = lab.state(sym)['pool']
    if not os.path.isdir(FOLDER):
        print('Cannot reach Download: run termux-setup-storage')
        return
    for number, p in enumerate(pool, 1):
        if 'n' in p:
            path = os.path.join(FOLDER, f"forexapp_{sym.rsplit('_', 1)[0]}_M5_{number}.mq5")
            with open(path, 'w') as fh:
                fh.write(code(sym, number, p))


plain_invent = lab.invent


def invent(sym):
    plain_invent(sym)
    if sym.endswith('_300'):
        export(sym)
        print('Saved advisors for', sym, 'to Download')


lab.invent = invent

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Five scalpers running; advisors are saved to Download. Open the forexapp app.')
    for job in (lab.factory, keeper.run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
