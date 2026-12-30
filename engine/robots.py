"""Builds five MT5 robots, tunes them on M5 gold candles and saves them to Download. Starts the engine.

Goal: 80% wins AND a profit after spread. Win rate alone is easy to fake with a small target and a
wide stop. Tuning uses the oldest 70% of candles; the newest 30% are only used to check.
"""
import os
import random
import threading
import time

import export  # installs the earlier scalpers
import keeper
import lab
import server

NAMES = ['1_Straddle_Trailing', '2_Trend_Pullback', '3_Channel_Breakout', '4_RSI_Reversal', '5_Session_Breakout']


def params(k):
    u = random.uniform
    p = {'sl': round(u(0.5, 5), 1), 'tp': round(u(0.4, 3), 1), 'a': 0, 'b': 0}
    if k == 0:
        p.update(a=round(u(0.3, 2), 1), b=round(u(0.5, 3), 1))
    elif k == 1:
        p.update(a=random.randint(5, 30), b=random.randint(40, 100))
    elif k == 2:
        p['a'] = random.randint(5, 60)
    elif k == 3:
        p['a'] = random.randint(3, 25)
    else:
        a = random.randint(5, 9)
        p.update(a=a, b=a + random.randint(2, 8))
    return p


def ema(v, n):
    out = [v[0]]
    for x in v[1:]:
        out.append(out[-1] + 2 / (n + 1) * (x - out[-1]))
    return out


def prepare(c):
    close = [r[4] for r in c]
    tr = [c[0][2] - c[0][3]] + [max(r[2], q[4]) - min(r[3], q[4]) for q, r in zip(c, c[1:])]
    atr = [sum(tr[max(0, i - 13):i + 1]) / 14 for i in range(len(c))]
    up = down = 0
    rsi = [50]
    for q, r in zip(close, close[1:]):
        up, down = (up + max(r - q, 0)) / 2, (down + max(q - r, 0)) / 2
        rsi.append(100 * up / ((up + down) or 1e-9))
    return {'c': c, 'close': close, 'atr': atr, 'rsi': rsi, 'trend': ema(close, 200), 'ema': {}}


def signal(k, p, d, i, used):
    c, close = d['c'], d['close']
    if k == 1:
        f, s = [d['ema'].setdefault(n, ema(close, n)) for n in (p['a'], p['b'])]
        if f[i - 1] > s[i - 1] and close[i - 2] < f[i - 2] and close[i - 1] > f[i - 1]:
            return 1
        return -1 if f[i - 1] < s[i - 1] and close[i - 2] > f[i - 2] and close[i - 1] < f[i - 1] else 0
    if k == 2:
        past = c[i - p['a'] - 1:i - 1]
        return 1 if close[i - 1] > max(r[2] for r in past) else -1 if close[i - 1] < min(r[3] for r in past) else 0
    if k == 3:
        if close[i - 1] > d['trend'][i - 1] and d['rsi'][i - 1] < p['a']:
            return 1
        return -1 if close[i - 1] < d['trend'][i - 1] and d['rsi'][i - 1] > 100 - p['a'] else 0
    day, hour = c[i][0] // 86400, c[i][0] % 86400 // 3600
    if not p['a'] <= hour < p['b'] or day in used:
        return 0
    early = [r for r in c[max(0, i - 200):i] if r[0] // 86400 == day and r[0] % 86400 // 3600 < p['a']]
    if len(early) < p['a'] * 8:
        return 0
    side = 1 if close[i - 1] > max(r[2] for r in early) else -1 if close[i - 1] < min(r[3] for r in early) else 0
    if side:
        used.add(day)
    return side


def manage(c, i, side, entry, risk, target, trail, spread):
    """(result in R, exit index). The stop is checked first."""
    stop, goal = entry - side * risk, entry + side * target
    for j in range(i, len(c)):
        add = spread if side < 0 else 0
        high, low, close = c[j][2] + add, c[j][3] + add, c[j][4] + add
        if (low <= stop) if side > 0 else (high >= stop):
            return (stop - entry) * side / risk, j
        if (high >= goal) if side > 0 else (low <= goal):
            return target / risk, j
        if trail and (close - entry) * side >= trail:
            stop = max(stop, close - trail) if side > 0 else min(stop, close + trail)
    return None, len(c)


def backtest(k, p, d, start, end, spread):
    c, results, i, used = d['c'], [], max(start, 201), set()
    while i < end:
        atr, open_ = d['atr'][i - 1], c[i][1]
        side, entry, trail = 0, 0, 0
        if atr >= 3 * spread and atr > 0:
            if k == 0:
                up, down = open_ + spread + p['a'] * atr, open_ - p['a'] * atr
                bought, sold = c[i][2] + spread >= up, c[i][3] <= down
                if bought and sold:
                    results.append(-1)  # unknown order within the candle: count a loss
                elif bought or sold:
                    side, entry, trail = (1, up, p['b'] * atr) if bought else (-1, down, p['b'] * atr)
            else:
                side = signal(k, p, d, i, used)
                entry = open_ + (spread if side > 0 else 0)
        if side:
            r, j = manage(c, i, side, entry, p['sl'] * atr, p['tp'] * atr, trail, spread)
            if r is None or j >= end:
                break
            results.append(r)
            i = j
        i += 1
    n = len(results)
    return (sum(r > 0 for r in results) / n if n else 0), sum(results), n


def score(result):
    rate, net, n = result
    return (min(rate, 0.8), net) if n >= 30 and net > 0 else (-1, net + min(n, 30))


HEAD = r'''// __NAME__. __ABOUT__
#include <Trade/Trade.mqh>
input double Lot = 0.01;
input bool AllowLive = false;
input long Magic = __MAGIC__;
input double SL_ATR = __SL__;
input double TP_ATR = __TP__;
input double A = __A__;
input double B = __B__;
CTrade trade;
int hAtr, h1, h2, doneDay = -1;
datetime lastBar = 0;
double V(int h, int shift) { double v[1]; if(CopyBuffer(h, 0, shift, 1, v) != 1) return 0; return v[0]; }
double Px(double p) { double t = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE); return NormalizeDouble(MathRound(p / t) * t, _Digits); }
double Ask() { return SymbolInfoDouble(_Symbol, SYMBOL_ASK); }
double Bid() { return SymbolInfoDouble(_Symbol, SYMBOL_BID); }
bool Allowed(double atr)
{
   if(!AllowLive && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO) return false;
   return atr > 0 && atr >= 3 * (Ask() - Bid());
}
ulong Mine()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(PositionGetString(POSITION_SYMBOL) == _Symbol && PositionGetInteger(POSITION_MAGIC) == Magic) return t;
   }
   return 0;
}
void Open(int side, double atr)
{
   double p = side > 0 ? Ask() : Bid();
   if(side > 0) trade.Buy(Lot, _Symbol, p, Px(p - SL_ATR * atr), Px(p + TP_ATR * atr));
   else trade.Sell(Lot, _Symbol, p, Px(p + SL_ATR * atr), Px(p - TP_ATR * atr));
}
int OnInit()
{
   trade.SetExpertMagicNumber(Magic);
   trade.SetTypeFillingBySymbol(_Symbol);
   hAtr = iATR(_Symbol, PERIOD_M5, 14);
   __SETUP__
   return INIT_SUCCEEDED;
}
'''

SIMPLE = r'''void OnTick()
{
   datetime bar = iTime(_Symbol, PERIOD_M5, 0);
   if(bar == lastBar) return;
   lastBar = bar;
   double atr = V(hAtr, 1);
   if(Mine() > 0 || !Allowed(atr)) return;
   double c1 = iClose(_Symbol, PERIOD_M5, 1), c2 = iClose(_Symbol, PERIOD_M5, 2);
__RULE__
}
'''

STRADDLE = r'''void Cancel()
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong t = OrderGetTicket(i);
      if(OrderGetString(ORDER_SYMBOL) == _Symbol && OrderGetInteger(ORDER_MAGIC) == Magic) trade.OrderDelete(t);
   }
}
void OnTick()
{
   datetime bar = iTime(_Symbol, PERIOD_M5, 0);
   bool fresh = bar != lastBar;
   lastBar = bar;
   double atr = V(hAtr, 1);
   ulong pos = Mine();
   if(pos > 0)
   {
      Cancel();
      if(!fresh || !PositionSelectByTicket(pos)) return;
      bool buy = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY;
      double entry = PositionGetDouble(POSITION_PRICE_OPEN), sl = PositionGetDouble(POSITION_SL);
      double gap = B * atr, c1 = iClose(_Symbol, PERIOD_M5, 1);
      double next = Px(buy ? c1 - gap : c1 + gap);
      if(buy && c1 - entry >= gap && next > sl && next < Bid()) trade.PositionModify(pos, next, PositionGetDouble(POSITION_TP));
      if(!buy && entry - c1 >= gap && next < sl && next > Ask()) trade.PositionModify(pos, next, PositionGetDouble(POSITION_TP));
      return;
   }
   if(!fresh) return;
   Cancel();
   if(!Allowed(atr)) return;
   double up = Px(Ask() + A * atr), down = Px(Bid() - A * atr);
   trade.BuyStop(Lot, up, _Symbol, Px(up - SL_ATR * atr), Px(up + TP_ATR * atr));
   trade.SellStop(Lot, down, _Symbol, Px(down + SL_ATR * atr), Px(down - TP_ATR * atr));
}
'''

SETUP = ['', 'h1 = iMA(_Symbol, PERIOD_M5, (int)A, 0, MODE_EMA, PRICE_CLOSE); '
             'h2 = iMA(_Symbol, PERIOD_M5, (int)B, 0, MODE_EMA, PRICE_CLOSE);', '',
         'h1 = iRSI(_Symbol, PERIOD_M5, 2, PRICE_CLOSE); h2 = iMA(_Symbol, PERIOD_M5, 200, 0, MODE_EMA, PRICE_CLOSE);', '']

RULES = [None, '''   double f1 = V(h1, 1), f2 = V(h1, 2), s = V(h2, 1);
   if(f1 > s && c2 < f2 && c1 > f1) Open(1, atr);
   if(f1 < s && c2 > f2 && c1 < f1) Open(-1, atr);''',
         '''   if(c1 > iHigh(_Symbol, PERIOD_M5, iHighest(_Symbol, PERIOD_M5, MODE_HIGH, (int)A, 2))) Open(1, atr);
   if(c1 < iLow(_Symbol, PERIOD_M5, iLowest(_Symbol, PERIOD_M5, MODE_LOW, (int)A, 2))) Open(-1, atr);''',
         '''   double rsi = V(h1, 1), trend = V(h2, 1);
   if(c1 > trend && rsi < A) Open(1, atr);
   if(c1 < trend && rsi > 100 - A) Open(-1, atr);''',
         '''   MqlDateTime now; TimeToStruct(TimeCurrent(), now);
   if(now.hour < (int)A || now.hour >= (int)B || now.day_of_year == doneDay) return;
   datetime start = iTime(_Symbol, PERIOD_D1, 0);
   double h[], l[];
   int n = CopyHigh(_Symbol, PERIOD_M5, start, start + (int)A * 3600 - 1, h);
   if(n < (int)A * 8 || CopyLow(_Symbol, PERIOD_M5, start, start + (int)A * 3600 - 1, l) != n) return;
   int side = c1 > h[ArrayMaximum(h)] ? 1 : c1 < l[ArrayMinimum(l)] ? -1 : 0;
   if(side != 0) { Open(side, atr); doneDay = now.day_of_year; }''']


def save(k, best):
    p = best['p']
    body = STRADDLE if k == 0 else SIMPLE.replace('__RULE__', RULES[k])
    text = HEAD + body
    for key, value in (('NAME', NAMES[k]), ('ABOUT', words(best)), ('MAGIC', 880001 + k), ('SL', p['sl']),
                       ('TP', p['tp']), ('A', p['a']), ('B', p['b']), ('SETUP', SETUP[k])):
        text = text.replace(f'__{key}__', str(value))
    if os.path.isdir(export.FOLDER):
        with open(os.path.join(export.FOLDER, NAMES[k] + '.mq5'), 'w') as fh:
            fh.write(text)


def words(b):
    (rate, net, n), (rate2, net2, n2) = b['past'], b['unseen']
    return (f'Tuned: {100 * rate:.0f}% of {n} trades, {net:+.1f}R. '
            f'Unseen: {100 * rate2:.0f}% of {n2} trades, {net2:+.1f}R')


def ready(b):
    rate, net, n = b['past']
    return n >= 30 and rate >= 0.8 and net > 0 and b['unseen'][1] > 0


def run():
    while True:
        for sym in [s for s in list(server.SPREAD) if 'XAU' in s and s.endswith('_300')]:
            try:
                with server.LOCK:
                    c = list(server.candles(sym, 5000))
                    state = server.load('robots')
                if len(c) < 1000:
                    continue
                d, cut, spread = prepare(c), int(len(c) * 0.7), server.SPREAD[sym]
                robots = state.get('robots', {})
                for k, name in enumerate(NAMES):
                    old = robots.get(name)
                    best = old['p'] if old else params(k)
                    value = score(backtest(k, best, d, 0, cut, spread))
                    for _ in range(60):
                        p = params(k)
                        if random.random() < 0.6:  # small change to the best one
                            key = random.choice(['sl', 'tp', 'a', 'b'])
                            p = dict(best, **{key: p[key]})
                        if k == 4 and p['b'] <= p['a']:
                            continue
                        new = score(backtest(k, p, d, 0, cut, spread))
                        if new > value:
                            best, value = p, new
                    robots[name] = {'p': best, 'past': backtest(k, best, d, 0, cut, spread),
                                    'unseen': backtest(k, best, d, cut, len(c), spread)}
                    save(k, robots[name])
                    with server.LOCK:
                        server.save('robots', {'robots': robots})
            except Exception as e:
                print('robot tuning error:', e)
        time.sleep(60)


plain_page = lab.page


def page():
    with server.LOCK:
        robots = server.load('robots').get('robots', {})
    out = '<h3 style="color:#ffd740">Five robots</h3><p>Ready: 80% wins, profit, and profit on unseen candles.</p>'
    for name, b in robots.items():
        mark = '<b style="color:#00e676">READY</b>' if ready(b) else '<b style="color:#ffab40">IMPROVING</b>'
        out += f'<p>{mark} {name}<br>{words(b)}</p>'
    return out + ('' if robots else '<p>Waiting for M5 gold candles.</p>') + plain_page()


lab.page = page

if __name__ == '__main__':
    print('EA token:', server.TOKEN)
    print('Five robots are being tuned; files go to Download. Open the forexapp app.')
    for job in (lab.factory, keeper.run, run):
        threading.Thread(target=job, daemon=True).start()
    server.ThreadingHTTPServer(('0.0.0.0', 8000), server.Handler).serve_forever()
