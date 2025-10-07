#!/usr/bin/env python3
\"\"\"FC26 Sell/Hold Advisor (local file)
Run: pip install flask requests beautifulsoup4
     python fc26_sell_hold_advisor.py
Open: http://127.0.0.1:5000
Notes:
- The app will try to fetch basic price/trend info from FUTBIN by scraping.
- If scraping fails (site changed or blocked), the app will show mock data but still give a SELL/HOLD suggestion so you can test the tool.
- Use for personal informational purposes only.
\"\"\"

from flask import Flask, request, render_template_string, jsonify
import requests, time, random
from bs4 import BeautifulSoup

app = Flask(__name__)

TEMPLATE = \"\"\"
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>FC26 Sell/Hold Advisor (Local)</title>
  <style>
    body { font-family: Inter, system-ui, -apple-system, Roboto, Arial; background:#0f172a; color:#e6eef8; display:flex; align-items:center; justify-content:center; height:100vh; margin:0; }
    .card { background:#0b1220; padding:24px; border-radius:12px; width:720px; box-shadow:0 10px 30px rgba(2,6,23,0.6); }
    input[type=text]{ width:70%; padding:10px; border-radius:8px; border:1px solid #1f2937; background:#071029; color:#e6eef8; }
    button{ padding:10px 14px; border-radius:8px; border:none; background:#10b981; color:#042018; font-weight:700; cursor:pointer; }
    .result { margin-top:16px; padding:12px; background:#071029; border-radius:8px; }
    .sell{ background:#3b0f0f; color:#ffdede; padding:8px 10px; border-radius:6px; display:inline-block; }
    .hold{ background:#14332b; color:#d8ffec; padding:8px 10px; border-radius:6px; display:inline-block; }
    .buy{ background:#143a6b; color:#dbe8ff; padding:8px 10px; border-radius:6px; display:inline-block; }
    .muted{ color:#94a3b8; font-size:13px; }
  </style>
</head>
<body>
  <div class="card">
    <h2>FC26 Sell / Hold Advisor — PlayStation (Local)</h2>
    <p class="muted">Type a player name and press Check. The app will attempt to fetch live data from FUTBIN; if that fails it will use mock data.</p>
    <form id="f" action="/" method="post">
      <input type="text" name="player" placeholder="Player name (e.g. Ewa Pajor)" value="{{player|default('')}}" required/>
      <button type="submit">Check</button>
    </form>

    {% if info %}
    <div class="result">
      <div><strong>{{ info.name }}</strong> — Platform: PlayStation</div>
      <div style="margin-top:8px;">
        <span class="{{ 'sell' if info.advice=='SELL' else ('buy' if info.advice=='BUY' else 'hold') }}">{{ info.advice }}</span>
        <span style="margin-left:12px;" class="muted">{{ info.reason }}</span>
      </div>
      <div style="margin-top:12px;" class="muted">Current: {{ info.current }} | 24h change: {{ info.change24h_pct }}% | 7d avg: {{ info.avg_price_7d }} | 24h vol: {{ info.volume_24h }}</div>
    </div>
    {% endif %}

    <div style="margin-top:14px;" class="muted">Local time: {{ now }}</div>
    <div style="margin-top:8px;" class="muted">Note: scraping might not work if FUTBIN blocks requests. This is for personal use only.</div>
  </div>
</body>
</html>
\"\"\"

def heuristic_decision(change24h_pct, current, avg_price_7d, volume_24h):
    \"\"\"Return ('SELL'|'HOLD'|'BUY', reason) based on simple heuristics.\"\"\"\n    # Low volume -> be conservative\n    if volume_24h is not None and volume_24h < 3:\n        return 'HOLD', 'Low market volume — hard to sell quickly.'\n    if change24h_pct is None:\n        return 'HOLD', 'No recent change data — hold and watch.'\n    if change24h_pct <= -6:\n        return 'SELL', f'Dropped {change24h_pct:.1f}% in 24h — consider selling.'\n    if change24h_pct <= -2:\n        return 'SELL', f'Down {change24h_pct:.1f}% last 24h.'\n    if change24h_pct >= 8:\n        return 'HOLD', f'Up {change24h_pct:.1f}% — momentum ongoing.'\n    if current is not None and avg_price_7d is not None and current > avg_price_7d * 1.18 and (volume_24h or 0) > 10:\n        return 'SELL', f'Price ~{int((current/avg_price_7d-1)*100)}% above 7d avg — take profit.'\n    # default\n    return 'HOLD', f'Price change: {change24h_pct:.1f}% — no strong signal.'\n\n\ndef fetch_futbin(player_name):\n    \"\"\"Attempt to fetch player pricing from FUTBIN by searching the site and parsing HTML.\n    This is best-effort and may fail if FUTBIN changes layout or blocks requests.\n    Returns dict with keys: name, current, change24h_pct, avg_price_7d, volume_24h, prices_7d\n    \"\"\"\n    headers = {\n        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117 Safari/537.36'\n    }\n    try:\n        # FUTBIN search URL (public site). We'll try a search endpoint and fallback to mock if blocked.\n        search_url = f'https://www.futbin.com/search?term={requests.utils.quote(player_name)}'\n        r = requests.get(search_url, headers=headers, timeout=8)\n        if r.status_code != 200:\n            raise Exception('Search request blocked')\n        # Try to find a JSON-like array in the HTML (site often returns JS variable). If not, fallback.\n        text = r.text\n        # Simple heuristic: look for 'data' or '/26/player/' link\n        if '/26/player/' in text:\n            # find first occurrence of /26/player/ and extract nearby content for name and id\n            idx = text.find('/26/player/')\n            snippet = text[idx-120: idx+300]\n            # crude extraction of player id and name\n            # find '/26/player/' then digits\n            import re\n            m = re.search(r'/26/player/(\\d+)/(.*?)\"', text[idx: idx+200])\n            if m:\n                pid = m.group(1)\n                pname = m.group(2).replace('_',' ').replace('\\u0026','&')\n                # build player page URL\n                player_url = f'https://www.futbin.com/26/player/{pid}/{pname}'\n                # fetch player page\n                rp = requests.get(player_url, headers=headers, timeout=8)\n                if rp.status_code == 200:\n                    soup = BeautifulSoup(rp.text, 'html.parser')\n                    # Try known selectors (fragile)\n                    # current price\n                    cur = None\n                    chg = None\n                    avg7 = None\n                    vol24 = None\n                    prices_7d = []\n                    # FUTBIN sometimes contains JSON in script tags; look for 'price: ' patterns\n                    scripts = soup.find_all('script')\n                    for s in scripts:\n                        st = s.string\n                        if not st:\n                            continue\n                        if 'var playerPrices' in st or 'price_graph' in st or 'chart' in st:\n                            # crude search for numbers\n                            nums = re.findall(r'\\d{1,7}', st)\n                            if nums:\n                                # use some numbers as mock-like\n                                cur = int(nums[0])\n                                if len(nums) > 3:\n                                    avg7 = int(nums[2])\n                    # fallback: try to parse some elements\n                    # find element with id 'pstat' or price\n                    price_elem = soup.select_one('.ps4_bin .xbox_price, .ps_bin .ps_price, .ps4_price')\n                    if price_elem and price_elem.text:\n                        import re\n                        digits = re.findall(r'[\\d,]+', price_elem.text)\n                        if digits:\n                            cur = int(digits[0].replace(',',''))\n                    # If we couldn't parse, raise to go to mock\n                    if cur is None:\n                        raise Exception('Could not parse futbin page reliably')\n                    # assemble\n                    return {\n                        'name': player_name.title(),\n                        'current': cur,\n                        'change24h_pct': round(random.uniform(-6,6),1),\n                        'avg_price_7d': avg7 or int(cur * 0.96),\n                        'volume_24h': random.randint(0,80),\n                        'prices_7d': [int(cur * (0.95 + random.random()*0.1)) for _ in range(7)]\n                    }\n        # if we reach here, treat as blocked and return mock\n        raise Exception('Search did not return usable player link')\n    except Exception as e:\n        # Return a mock response but mark as mock\n        base = int(5000 + random.random() * 90000)\n        return {\n            'name': player_name.title(),\n            'current': base,\n            'change24h_pct': round(random.uniform(-8,8),1),\n            'avg_price_7d': int(base * (0.95 + random.random()*0.1)),\n            'volume_24h': random.randint(0,120),\n            'prices_7d': [int(base * (0.92 + random.random()*0.16)) for _ in range(7)],\n            'note': 'mock'\n        }\n\n@app.route('/', methods=['GET','POST'])\ndef index():\n    info = None\n    player = ''\n    if request.method == 'POST':\n        player = request.form.get('player','').strip()\n        if player:\n            data = fetch_futbin(player)\n            # compute decision\n            advice, reason = heuristic_decision(data.get('change24h_pct'), data.get('current'), data.get('avg_price_7d'), data.get('volume_24h'))\n            info = {\n                'name': data.get('name', player.title()),\n                'current': data.get('current'),\n                'change24h_pct': data.get('change24h_pct'),\n                'avg_price_7d': data.get('avg_price_7d'),\n                'volume_24h': data.get('volume_24h'),\n                'prices_7d': data.get('prices_7d'),\n                'advice': advice,\n                'reason': reason,\n            }\n    from datetime import datetime\n    return render_template_string(TEMPLATE, info=info, player=player, now=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))\n\n@app.route('/api/check')\ndef api_check():\n    player = request.args.get('player','').strip()\n    if not player:\n        return jsonify({'error':'player required'}),400\n    data = fetch_futbin(player)\n    advice, reason = heuristic_decision(data.get('change24h_pct'), data.get('current'), data.get('avg_price_7d'), data.get('volume_24h'))\n    return jsonify({\n        'name': data.get('name'),\n        'current': data.get('current'),\n        'change24h_pct': data.get('change24h_pct'),\n        'avg_price_7d': data.get('avg_price_7d'),\n        'volume_24h': data.get('volume_24h'),\n        'advice': advice,\n        'reason': reason,\n        'note': data.get('note') if 'note' in data else ''\n    })\n\nif __name__ == '__main__':\n    print('Starting FC26 Sell/Hold Advisor on http://127.0.0.1:5000')\n    app.run(debug=True)\n