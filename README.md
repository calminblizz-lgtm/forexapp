# forexapp

Self-learning forex engine (Termux) + MT5 EA (PC) + Android dashboard (APK). Experimental and untested: use a demo account.

## Setup
1. Termux: `pkg install python git`, then `git clone https://github.com/calminblizz-lgtm/forexapp ~/forexapp`
2. Run `python ~/forexapp/engine/server.py`. Note the token it prints. Run `termux-wake-lock` to keep it alive.
3. PC: copy `mt5/ForexAppEA.mq5` into `MQL5/Experts` and compile it. In MT5 Tools > Options > Expert Advisors, allow WebRequest for `http://PHONE_IP:8000`.
4. Attach the EA to a chart. Set `Url` to `http://PHONE_IP:8000/candles` and `Token`. Keep phone and PC on the same trusted Wi-Fi.
5. APK: needs `.github/workflows/build-apk.yml` (not added yet).
6. For the app's Start button: add `allow-external-apps=true` to `~/.termux/termux.properties`, restart Termux, and grant the app "Run commands in Termux" in Android settings.

## Safety limits
Demo accounts only unless `AllowLive=true`, stop loss on every order, max lot, max daily loss, one position per symbol.
