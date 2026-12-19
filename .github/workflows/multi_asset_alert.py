
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ASSETS = [
    ("XAUUSD", "BiQuote"),
    ("USDJPY", "BiQuote"),
    ("EURUSD", "BiQuote"),
    ("US30", "BiQuote"),
    ("AUDJPY", "BiQuote"),
    ("BTCUSDT", "Binance"),
]

STATE = Path("multi_asset_last_bars.json")

def get_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def send_telegram(message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    payload = json.dumps({
        "chat_id": chat_id,
        "text": message
    }).encode()

    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(req, timeout=20) as r:
        result = json.loads(r.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError("Telegram notification failed")

def ema(values, period):
    alpha = 2 / (period + 1)
    result = values[0]

    for value in values[1:]:
        result = alpha * value + (1 - alpha) * result

    return result

def get_biquote(symbol):
    url = (
        f"https://biquote.io/api/{symbol}/ohlc"
        "?interval=5m&limit=288"
    )

    data = get_json(url)
    candles = data.get("bars", [])

    if not candles:
        candles = data if isinstance(data, list) else []

    candles = [
        c for c in candles
        if isinstance(c, dict)
        and "close" in c
        and "openTime" in c
        and not c.get("isOpen", False)
    ]

    candles.sort(key=lambda c: c["openTime"])

    return [
        (c["openTime"], float(c["close"]))
        for c in candles
    ]

def get_binance():
    url = (
        "https://data-api.binance.vision/api/v3/klines"
        "?symbol=BTCUSDT&interval=5m&limit=100"
    )

    candles = get_json(url)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    result = []

    for c in candles:
        if int(c[6]) < now_ms:
            bar_time = datetime.fromtimestamp(
                int(c[0]) / 1000,
                timezone.utc
            ).isoformat()

            result.append((bar_time, float(c[4])))

    return result

def main():
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")

    if not os.environ.get("TELEGRAM_CHAT_ID"):
        raise RuntimeError("TELEGRAM_CHAT_ID is missing")

    if STATE.exists():
        state = json.loads(STATE.read_text())
    else:
        state = {}

    print("===== 6銘柄 EMA20/50 CHECK =====")

    for symbol, source in ASSETS:
        print(f"\n--- {symbol} ---")

        try:
            if source == "Binance":
                candles = get_binance()
            else:
                candles = get_biquote(symbol)

            if len(candles) < 60:
                print("確定足不足:", len(candles))
                continue

            bar_time, latest_close = candles[-1]

            print("最新確定足:", bar_time)

            if state.get(symbol) == bar_time:
                print("この足は確認済み")
                continue

            closes = [c[1] for c in candles]

            fast_prev = ema(closes[:-1], 20)
            slow_prev = ema(closes[:-1], 50)
            fast_now = ema(closes, 20)
            slow_now = ema(closes, 50)

            signal = None

            if fast_prev <= slow_prev and fast_now > slow_now:
                signal = "GOLDEN"

            elif fast_prev >= slow_prev and fast_now < slow_now:
                signal = "DEAD"

            if signal:
                if signal == "GOLDEN":
                    title = "🟢 ゴールデンクロス"
                    direction = "上昇方向"
                else:
                    title = "🔴 デッドクロス"
                    direction = "下降方向"

                message = (
                    f"{symbol} 5分足\n"
                    f"{title}\n"
                    f"EMA20 / EMA50\n"
                    f"方向：{direction}\n"
                    f"確定足：{bar_time}\n"
                    f"終値：{latest_close}"
                )

                send_telegram(message)
                print("Telegram通知送信:", signal)

            else:
                print("クロスなし")

            state[symbol] = bar_time

        except Exception as e:
            print("取得・判定エラー:", repr(e))

    STATE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2)
    )

    print("\n===== CHECK COMPLETE =====")

if __name__ == "__main__":
    main()
