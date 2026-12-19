
import json
import urllib.request
from datetime import datetime, timezone

ASSETS = [
    ("XAUUSD", "BiQuote"),
    ("USDJPY", "BiQuote"),
    ("EURUSD", "BiQuote"),
    ("US30", "BiQuote"),
    ("AUDJPY", "BiQuote"),
    ("BTCUSDT", "Binance Spot"),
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

def test_binance():
    url = (
        "https://data-api.binance.vision/api/v3/klines"
        "?symbol=BTCUSDT&interval=5m&limit=10"
    )

    candles = get_json(url)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    closed = [
        c for c in candles
        if int(c[6]) < now_ms
    ]

    print(f"取得本数: {len(candles)}")
    print(f"確定足: {len(closed)}")

    if closed:
        latest = closed[-1]
        print("最新確定足:")
        print({
            "openTime": datetime.fromtimestamp(
                int(latest[0]) / 1000,
                timezone.utc
            ).isoformat(),
            "open": latest[1],
            "high": latest[2],
            "low": latest[3],
            "close": latest[4],
            "volume": latest[5],
        })

    return len(closed)

print("===== 6銘柄 5分足データ取得テスト =====")

for symbol, source in ASSETS:
    print(f"\n--- {symbol} ({source}) ---")

    try:
        if source == "Binance Spot":
            count = test_binance()
        else:
            count = test_biquote(symbol)

        print("結果:", "取得成功" if count > 0 else "確定足なし")

    except Exception as e:
        print("取得エラー:", repr(e))

print("\n===== テスト終了 =====")
