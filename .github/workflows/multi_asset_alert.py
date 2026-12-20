
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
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
STATE_VERSION = 2
MIGRATION_LOOKBACK_HOURS = 24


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


def ema_series(values, period):
    alpha = 2 / (period + 1)
    result = [values[0]]

    for value in values[1:]:
        result.append(
            alpha * value + (1 - alpha) * result[-1]
        )

    return result


def get_biquote(symbol):
    url = (
        f"https://biquote.io/api/{symbol}/ohlc"
        "?interval=5m&limit=288"
    )

    candles = find_candles(get_json(url))
    result = []

    for candle in candles:
        if "close" not in candle:
            continue

        if str(
            candle.get("isOpen", "false")
        ).lower() in ("true", "1"):
            continue

        bar_time = candle.get(
            "openTime",
            candle.get("time", candle.get("timestamp"))
        )

        if bar_time is not None:
            result.append((
                str(bar_time),
                float(candle["close"])
            ))

    result.sort(key=lambda item: item[0])
    return result


def get_binance():
    url = (
        "https://data-api.binance.vision/api/v3/klines"
        "?symbol=BTCUSDT&interval=5m&limit=1000"
    )

    candles = get_json(url)
    now_ms = int(
        datetime.now(timezone.utc).timestamp() * 1000
    )

    result = []

    for candle in candles:
        if int(candle[6]) < now_ms:
            bar_time = datetime.fromtimestamp(
                int(candle[0]) / 1000,
                timezone.utc
            ).isoformat()

            result.append((
                bar_time,
                float(candle[4])
            ))

    return result


def parse_time(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def find_crosses(candles):
    closes = [item[1] for item in candles]

    fast = ema_series(closes, 20)
    slow = ema_series(closes, 50)

    events = []

    for i in range(1, len(candles)):
        signal = None

        if fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]:
            signal = "GOLDEN"

        elif fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]:
            signal = "DEAD"

        if signal:
            events.append({
                "time": candles[i][0],
                "signal": signal,
                "close": candles[i][1]
            })

    return events


def send_cross(symbol, event):
    title = (
        "🟢 ゴールデンクロス"
        if event["signal"] == "GOLDEN"
        else "🔴 デッドクロス"
    )

    send_telegram(
        f"{symbol} 5分足\n"
        f"{title}\n"
        f"EMA20 / EMA50\n"
        f"確定足: {event['time']}\n"
        f"終値: {event['close']}"
    )


def save_state(state):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(state, ensure_ascii=False, indent=2)
    )
    temp.replace(STATE)


def main():
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")

    if not os.environ.get("TELEGRAM_CHAT_ID"):
        raise RuntimeError("TELEGRAM_CHAT_ID is missing")

    old_state = (
        json.loads(STATE.read_text())
        if STATE.exists()
        else {}
    )

    migrating = old_state.get("version") != STATE_VERSION

    old_assets = (
        old_state
        if migrating
        else old_state.get("assets", {})
    )

    state = {
        "version": STATE_VERSION,
        "assets": {}
    }

    print("===== 6銘柄 EMA20/50 CHECK =====")

    now = datetime.now(timezone.utc)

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

                if not migrating and symbol in old_assets:
                    state["assets"][symbol] = old_assets[symbol]

                continue

            latest_time = candles[-1][0]

            print("確定足数:", len(candles))
            print("最新確定足:", latest_time)

            events = find_crosses(candles)

            if migrating:
                recent = [
                    event for event in events
                    if (
                        now - timedelta(
                            hours=MIGRATION_LOOKBACK_HOURS
                        )
                        <= parse_time(event["time"]) <= now
                    )
                ]

                if recent:
                    event = recent[-1]

                    print(
                        "移行時の直近クロス:",
                        event["signal"],
                        event["time"]
                    )

                    send_cross(symbol, event)
                    print("Telegram通知送信:", event["signal"])

                else:
                    print("移行時の直近24時間にクロスなし")

                state["assets"][symbol] = {
                    "last_bar": latest_time,
                    "notified_crosses": [
                        event["time"] for event in events
                    ]
                }

                save_state(state)
                continue

            previous = old_assets.get(symbol, {})

            last_bar = previous.get("last_bar")

            notified = set(
                previous.get("notified_crosses", [])
            )

            new_events = [
                event for event in events
                if (
                    last_bar is not None
                    and parse_time(event["time"]) > parse_time(last_bar)
                    and event["time"] not in notified
                )
            ]

            for event in new_events:
                send_cross(symbol, event)

                notified.add(event["time"])

                state["assets"][symbol] = {
                    "last_bar": last_bar,
                    "notified_crosses": sorted(notified)
                }
                save_state(state)

                print(
                    "Telegram通知送信:",
                    event["signal"],
                    event["time"]
                )

            if not new_events:
                print("新しいクロスなし")

            state["assets"][symbol] = {
                "last_bar": latest_time,
                "notified_crosses": sorted(
                    notified.union(
                        event["time"] for event in events
                    )
                )[-100:]
            }

            save_state(state)

        except Exception as error:
            print("取得・判定エラー:", repr(error))

            if symbol not in state["assets"]:
                if not migrating and symbol in old_assets:
                    state["assets"][symbol] = old_assets[symbol]

    print("===== CHECK COMPLETE =====")
    save_state(state)


if __name__ == "__main__":
    main()
