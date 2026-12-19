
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


def find_candles(data):
    if isinstance(data, list):
        if data and isinstance(data[0], dict):
            if any(
                k in data[0]
                for k in ("openTime", "time", "timestamp")
            ):
                return data

        for item in data:
            result = find_candles(item)
            if result:
                return result

    if isinstance(data, dict):
        for value in data.values():
            result = find_candles(value)
            if result:
                return result

    return []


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

    candles = find_candles(get_json(url))
    result = []

    for c in candles:
        if "close" not in c:
            continue

        if str(c.get("isOpen", "false")).lower() in ("true", "1"):
            continue

        bar_time = c.get(
            "openTime",
            c.get("time", c.get("timestamp"))
        )

        if bar_time is not None:
            result.append((str(bar_time), float(c["close"])))

    result.sort(key=lambda x: x[0])
    return result


def get_binance():
    url = (
        "https://data-api.binance.vision/api/v3/klines"
        "?symbol=BTCUSDT&interval=5m&limit=200"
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


def save_state(state):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    temp.replace(STATE)


def main():
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")

    if not os.environ.get("TELEGRAM_CHAT_ID"):
        raise RuntimeError("TELEGRAM_CHAT_ID is missing")

    # 起動確認のテスト通知
    send_telegram(
        "✅ 6銘柄 EMAアラート稼働テスト\n"
        "Telegram通知が正常に動作しています。\n"
        "対象: XAUUSD / USDJPY / EURUSD / US30 / AUDJPY / BTCUSDT"
    )

    print("Telegram test notification sent.")

    if STATE.exists():
        state = json.loads(STATE.read_text())
    else:
        state = {}

    print("===== 6銘柄 EMA20/50 CHECK =====")

    for symbol, source in ASSETS:
        print(f"\n--- {symbol} ---")

        try:
            candles = (
                get_binance()
                if source == "Binance"
                else get_biquote(symbol)
            )

            if len(candles) < 60:
                print("確定足不足:", len(candles))
                continue

            bar_time, latest_close = candles[-1]
            print("確定足数:", len(candles))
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
                title = (
                    "🟢 ゴールデンクロス"
                    if signal == "GOLDEN"
                    else "🔴 デッドクロス"
                )

                send_telegram(
                    f"{symbol} 5分足\n"
                    f"{title}\n"
                    f"EMA20 / EMA50\n"
                    f"確定足: {bar_time}\n"
                    f"終値: {latest_close}"
                )

                print("Telegram通知送信:", signal)
            else:
                print("クロスなし")

            state[symbol] = bar_time
            save_state(state)

        except Exception as e:
            print("取得・判定エラー:", repr(e))

    print("===== CHECK COMPLETE =====")


if __name__ == "__main__":
    main()
