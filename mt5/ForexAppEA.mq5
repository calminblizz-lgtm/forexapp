#include <Trade/Trade.mqh>
input string Url = "http://192.168.1.10:8000/candles";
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

int OnInit() { trade.SetExpertMagicNumber(Magic); return INIT_SUCCEEDED; }

void OnTick()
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

   char data[], result[]; string headers;
   StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
   int code = WebRequest("POST", Url, "X-Token: " + Token + "\r\n", 10000, data, result, headers);
   if(code != 200) { Print("Engine not reached: ", code, " ", GetLastError()); return; }
   lastBar = bar; historySent = true;
   Execute(CharArrayToString(result));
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
