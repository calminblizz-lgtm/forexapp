#include <Trade/Trade.mqh>
input string Host = "127.0.0.1";
input int Port = 8000;
input string Token = "";
input bool AllowLive = false;
input double MaxLot = 0.10;
input double MaxDailyLossPct = 3.0;
input ulong Magic = 260001;

CTrade trade;
datetime lastBar = 0;
bool historySent = false;
int day = -1;
double dayEquity = 0;
uint lastLive = 0;

int OnInit() { trade.SetExpertMagicNumber(Magic); EventSetMillisecondTimer(200); return INIT_SUCCEEDED; }
void OnDeinit(const int reason) { EventKillTimer(); }
void OnTimer() { Sync(); Live(); }
void OnTick() { Sync(); Live(); }

bool Post(const string path, const string body, string &answer)
{
   uchar payload[], packet[], buf[];
   int len = StringToCharArray(body, payload, 0, WHOLE_ARRAY, CP_UTF8) - 1;
   string head = "POST " + path + " HTTP/1.0\r\nHost: " + Host + "\r\nX-Token: " + Token +
                 "\r\nContent-Length: " + IntegerToString(len) + "\r\n\r\n";
   int h = StringToCharArray(head, packet, 0, WHOLE_ARRAY, CP_UTF8) - 1;
   ArrayResize(packet, h + len);
   ArrayCopy(packet, payload, h, 0, len);

   int s = SocketCreate();
   if(s == INVALID_HANDLE) return false;
   if(!SocketConnect(s, Host, Port, 5000) || SocketSend(s, packet, h + len) != h + len)
   { SocketClose(s); return false; }

   string response = "";
   uint start = GetTickCount();
   while(GetTickCount() - start < 15000 && !IsStopped())
   {
      uint ready = SocketIsReadable(s);
      if(ready > 0)
      {
         int n = SocketRead(s, buf, ready, 1000);
         if(n > 0) response += CharArrayToString(buf, 0, n);
      }
      else if(!SocketIsConnected(s)) break;
      else Sleep(5);
   }
   SocketClose(s);
   int split = StringFind(response, "\r\n\r\n");
   if(split < 0 || StringFind(response, " 200 ") < 0) return false;
   answer = StringSubstr(response, split + 4);
   return true;
}

// the candle still forming, on each price change, at most 5 times a second
void Live()
{
   if(!historySent || GetTickCount() - lastLive < 200) return;
   lastLive = GetTickCount();
   MqlRates r[];
   if(CopyRates(_Symbol, _Period, 0, 1, r) != 1) return;
   string body = _Symbol + "," + IntegerToString(PeriodSeconds()) + "\n" +
      StringFormat("%I64d,%.*f,%.*f,%.*f,%.*f,%I64d,%.*f,%.*f", (long)r[0].time,
                   _Digits, r[0].open, _Digits, r[0].high, _Digits, r[0].low, _Digits, r[0].close, r[0].tick_volume,
                   _Digits, SymbolInfoDouble(_Symbol, SYMBOL_BID), _Digits, SymbolInfoDouble(_Symbol, SYMBOL_ASK));
   string answer;
   if(Post("/live", body, answer)) Execute(answer);
}

void Sync()
{
   MqlDateTime now; TimeToStruct(TimeCurrent(), now);
   if(now.day_of_year != day) { day = now.day_of_year; dayEquity = AccountInfoDouble(ACCOUNT_EQUITY); }
   datetime bar = iTime(_Symbol, _Period, 0);
   if(bar == lastBar) return;

   MqlRates r[];
   int n = CopyRates(_Symbol, _Period, 1, historySent ? 5 : 5000, r);
   if(n <= 0) return;
   double spread = SymbolInfoDouble(_Symbol, SYMBOL_ASK) - SymbolInfoDouble(_Symbol, SYMBOL_BID);
   string body = _Symbol + "," + IntegerToString(PeriodSeconds()) + "," + DoubleToString(spread, _Digits) + "\n";
   for(int i = 0; i < n; i++)
      StringAdd(body, StringFormat("%I64d,%.*f,%.*f,%.*f,%.*f,%I64d\n", (long)r[i].time,
                _Digits, r[i].open, _Digits, r[i].high, _Digits, r[i].low, _Digits, r[i].close, r[i].tick_volume));

   string answer;
   if(!Post("/candles", body, answer)) { Print("Engine not reached, error ", GetLastError()); return; }
   if(!historySent) Print("Sent ", n, " candles to engine");
   lastBar = bar; historySent = true;
   Execute(answer);
}

void Execute(string signal)
{
   string p[];
   if(StringSplit(signal, ',', p) != 4) return;
   if(!AllowLive && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO) return;
   if(AccountInfoDouble(ACCOUNT_EQUITY) <= dayEquity * (1 - MaxDailyLossPct / 100)) return;
   if(PositionSelect(_Symbol)) return;

   double slDist = StringToDouble(p[1]), tpDist = StringToDouble(p[2]);
   double riskPct = MathMin(StringToDouble(p[3]), 1.0);
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(slDist <= 0 || tickValue <= 0 || tickSize <= 0) return;
   double lot = AccountInfoDouble(ACCOUNT_EQUITY) * riskPct / 100 / (slDist / tickSize * tickValue);
   lot = MathFloor(MathMin(lot, MaxLot) / step) * step;
   if(lot < SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN)) return;

   trade.SetTypeFillingBySymbol(_Symbol);
   if(p[0] == "BUY")
   {
      double a = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      trade.Buy(lot, _Symbol, a, NormalizeDouble(a - slDist, _Digits), NormalizeDouble(a + tpDist, _Digits));
   }
   else if(p[0] == "SELL")
   {
      double b = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      trade.Sell(lot, _Symbol, b, NormalizeDouble(b + slDist, _Digits), NormalizeDouble(b - tpDist, _Digits));
   }
}
