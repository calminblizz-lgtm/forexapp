// Run once on the XAUUSD M5 chart: sends 10000 closed candles to the engine.
#property script_show_inputs
input string Token = "";
input int Candles = 10000;

void OnStart()
{
   if(PeriodSeconds() != 300) { Print("Wrong chart: run this on M5"); return; }
   string key = Token;
   StringTrimLeft(key);
   StringTrimRight(key);
   if(key == "") { Print("Token is empty: paste the one Termux prints"); return; }
   MqlRates r[];
   int n = CopyRates(_Symbol, _Period, 1, Candles, r);
   if(n <= 0) { Print("No history, error ", GetLastError()); return; }
   double spread = SymbolInfoDouble(_Symbol, SYMBOL_ASK) - SymbolInfoDouble(_Symbol, SYMBOL_BID);
   string body = _Symbol + "," + IntegerToString(PeriodSeconds()) + "," + DoubleToString(spread, _Digits) + "\n";
   for(int i = 0; i < n; i++)
      StringAdd(body, StringFormat("%I64d,%.*f,%.*f,%.*f,%.*f,%I64d\n", (long)r[i].time,
                _Digits, r[i].open, _Digits, r[i].high, _Digits, r[i].low, _Digits, r[i].close, r[i].tick_volume));

   uchar payload[], packet[], part[], buf[];
   int len = StringToCharArray(body, payload, 0, WHOLE_ARRAY, CP_UTF8) - 1;
   string head = "POST /candles HTTP/1.0\r\nHost: 127.0.0.1\r\nX-Token: " + key +
                 "\r\nContent-Length: " + IntegerToString(len) + "\r\n\r\n";
   int h = StringToCharArray(head, packet, 0, WHOLE_ARRAY, CP_UTF8) - 1;
   ArrayResize(packet, h + len);
   ArrayCopy(packet, payload, h, 0, len);

   int s = SocketCreate();
   if(!SocketConnect(s, "127.0.0.1", 8000, 5000)) { Print("Engine not reached, error ", GetLastError()); SocketClose(s); return; }
   int sent = 0, total = h + len;
   while(sent < total)
   {
      ArrayResize(part, 0);
      ArrayCopy(part, packet, 0, sent, MathMin(32768, total - sent));
      int k = SocketSend(s, part, ArraySize(part));
      if(k <= 0) break;
      sent += k;
   }

   string reply = "";
   uint start = GetTickCount();
   while(GetTickCount() - start < 30000 && !IsStopped())
   {
      uint ready = SocketIsReadable(s);
      if(ready > 0)
      {
         int got = SocketRead(s, buf, ready, 1000);
         if(got > 0) reply += CharArrayToString(buf, 0, got);
      }
      else if(!SocketIsConnected(s)) break;
      else Sleep(20);
   }
   SocketClose(s);
   if(StringFind(reply, " 200 ") >= 0) Print("Sent ", n, " candles to the engine");
   else if(StringFind(reply, " 403 ") >= 0) Print("Wrong token: copy it again from Termux");
   else Print("No clear reply. Sent ", sent, " of ", total, " bytes. Check the count in the app tester");
}
