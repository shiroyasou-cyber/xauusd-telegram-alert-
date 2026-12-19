
import json
import urllib.request
import urllib.error
from datetime import datetime, timezone

ASSETS = [
    ("XAUUSD", "BiQuote"),
    ("USDJPY", "BiQuote"),
    ("EURUSD", "BiQuote"),
    ("US30", "BiQuote"),
    ("AUDJPY", "BiQuote"),
    ("BTCUSDT", "Bybit"),
]

def get_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

def find_candles(data):
    if isinstance(data, list):
        if data and isinstance(data[0], dict):
            if any(k in data[0] for k in ("openTime", "time", "timestamp")):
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

def test_biquote(symbol):
    url = (
        f"https://biquote.io/api/{symbol}/ohlc"
        "?interval=5m&limit=288"
    )
    data = get_json(url)
    candles = find_candles(data)

    closed = [
        c for c in candles
        if str(c.get("isOpen", "")).lower() not in ("true", "1")
    ]

    print(f"取得本数: {len(candles)}")
    print(f"確定足: {len(closed)}")

    if closed:
        print("最新足:", closed[-1])

    return len(closed)

def test_bybit():
    endpoints = [
        "https://api.bybit.com",
        "https://api.bytick.com",
    ]

    last_error = None

    for endpoint in endpoints:
        try:
            print("接続先:", endpoint)

            url = (
                endpoint
                + "/v5/market/kline"
                + "?category=spot&symbol=BTCUSDT"
                + "&interval=5&limit=10"
            )

            data = get_json(url)

            if data.get("retCode") != 0:
                raise Exception(str(data))

            candles = data["result"]["list"]
            now_ms = int(
                datetime.now(timezone.utc).timestamp() * 1000
            )

            closed = [
                c for c in candles
                if int(c[0]) + 5 * 60 * 1000 <= now_ms
            ]

            print(f"取得本数: {len(candles)}")
            print(f"確定足: {len(closed)}")

            if closed:
                print("最新確定足:", closed[0])

            return len(closed)

        except Exception as e:
            last_error = e
            print("この接続先は失敗:", repr(e))

    raise Exception(f"全接続先で失敗: {last_error}")

print("===== 6銘柄 5分足データ取得テスト =====")

for symbol, source in ASSETS:
    print(f"\n--- {symbol} ({source}) ---")

    try:
        if source == "Bybit":
            count = test_bybit()
        else:
            count = test_biquote(symbol)

        print("結果:", "取得成功" if count > 0 else "確定足なし")

    except Exception as e:
        print("取得エラー:", repr(e))

print("\n===== テスト終了 =====")
