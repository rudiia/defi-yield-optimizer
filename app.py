#!/usr/bin/env python3
"""DeFi Yield Optimizer - Auto-rebalancing portfolio based on real-time APY"""
import http.server
import json
import time
import random
import threading
from urllib.request import urlopen, Request
from urllib.parse import urlparse

PORT = 8080

# Simulated DeFi protocol APYs (in production, fetch from DeFiLlama, etc.)
PROTOCOLS = {
    "aave_v3": {"name": "Aave V3", "chain": "Ethereum", "category": "Lending"},
    "compound_v3": {"name": "Compound V3", "chain": "Ethereum", "category": "Lending"},
    "lido": {"name": "Lido", "chain": "Ethereum", "category": "Staking"},
    "rocket_pool": {"name": "Rocket Pool", "chain": "Ethereum", "category": "Staking"},
    "curve_3pool": {"name": "Curve 3pool", "chain": "Ethereum", "category": "DEX LP"},
    "uniswap_v3": {"name": "Uniswap V3 ETH/USDC", "chain": "Ethereum", "category": "DEX LP"},
    "pancakeswap": {"name": "PancakeSwap", "chain": "BSC", "category": "DEX LP"},
    "venus": {"name": "Venus", "chain": "BSC", "category": "Lending"},
    "benqi": {"name": "BENQI", "chain": "Avalanche", "category": "Lending"},
    "trader_joe": {"name": "Trader Joe", "chain": "Avalanche", "category": "DEX LP"},
    "aave_v3_arb": {"name": "Aave V3", "chain": "Arbitrum", "category": "Lending"},
    "gmx": {"name": "GMX", "chain": "Arbitrum", "category": "Perp DEX"},
    "radiant": {"name": "Radiant", "chain": "Arbitrum", "category": "Lending"},
    "aave_v3_opt": {"name": "Aave V3", "chain": "Optimism", "category": "Lending"},
    "velodrome": {"name": "Velodrome", "chain": "Optimism", "category": "DEX LP"},
    "morpho": {"name": "Morpho", "chain": "Ethereum", "category": "Lending"},
    "spark": {"name": "Spark", "chain": "Ethereum", "category": "Lending"},
    "eigenlayer": {"name": "EigenLayer", "chain": "Ethereum", "category": "Restaking"},
    "pendle": {"name": "Pendle", "chain": "Ethereum", "category": "Yield"},
    "yearn_v3": {"name": "Yearn V3", "chain": "Ethereum", "category": "Vault"},
}

# Base APY ranges by category (realistic DeFi ranges)
APY_RANGES = {
    "Lending": (2.5, 12.0),
    "Staking": (3.0, 6.5),
    "DEX LP": (5.0, 25.0),
    "Perp DEX": (8.0, 30.0),
    "Restaking": (4.0, 15.0),
    "Yield": (6.0, 40.0),
    "Vault": (4.0, 18.0),
}

# Simulated TVL ranges by protocol size
TVL_RANGES = {
    "aave_v3": (8e9, 12e9),
    "compound_v3": (2e9, 4e9),
    "lido": (15e9, 25e9),
    "rocket_pool": (3e9, 5e9),
    "curve_3pool": (1e9, 3e9),
    "uniswap_v3": (4e9, 8e9),
    "pancakeswap": (2e9, 4e9),
    "venus": (1e9, 2e9),
    "benqi": (0.5e9, 1.5e9),
    "trader_joe": (0.5e9, 1.5e9),
    "aave_v3_arb": (2e9, 5e9),
    "gmx": (0.5e9, 1.5e9),
    "radiant": (0.2e9, 0.8e9),
    "aave_v3_opt": (1e9, 3e9),
    "velodrome": (0.3e9, 1e9),
    "morpho": (1e9, 3e9),
    "spark": (2e9, 5e9),
    "eigenlayer": (10e9, 20e9),
    "pendle": (1e9, 4e9),
    "yearn_v3": (0.5e9, 2e9),
}

# Risk scores (1-10, lower = safer)
RISK_SCORES = {
    "Lending": 2,
    "Staking": 2,
    "DEX LP": 5,
    "Perp DEX": 7,
    "Restaking": 4,
    "Yield": 6,
    "Vault": 3,
}

# Portfolio state
portfolio = {
    "total_value": 50000,
    "allocations": {},
    "last_rebalance": None,
    "rebalance_count": 0,
    "history": []
}

# Cache for APY data
apy_cache = {}
cache_time = 0
CACHE_DURATION = 30  # seconds

def generate_apy_data():
    """Generate realistic APY data with fluctuations"""
    global apy_cache, cache_time
    
    if time.time() - cache_time < CACHE_DURATION and apy_cache:
        return apy_cache
    
    data = {}
    for pid, proto in PROTOCOLS.items():
        category = proto["category"]
        min_apy, max_apy = APY_RANGES[category]
        tvl_min, tvl_max = TVL_RANGES.get(pid, (0.1e9, 1e9))
        
        # Add some randomness to simulate real-time changes
        base_apy = random.uniform(min_apy, max_apy)
        tvl = random.uniform(tvl_min, tvl_max)
        
        # APY change from last cache
        prev = apy_cache.get(pid, {})
        prev_apy = prev.get("apy", base_apy)
        apy_change = (base_apy - prev_apy) / max(prev_apy, 0.01) * 100
        
        data[pid] = {
            "id": pid,
            "name": proto["name"],
            "chain": proto["chain"],
            "category": category,
            "apy": round(base_apy, 2),
            "apy_change_24h": round(apy_change, 2),
            "tvl": round(tvl, 0),
            "risk_score": RISK_SCORES[category],
            "risk_label": ["Very Low", "Low", "Medium", "Medium-High", "High", "Very High"][min(RISK_SCORES[category] // 2, 5)],
            "last_updated": int(time.time())
        }
    
    apy_cache = data
    cache_time = time.time()
    return data

def optimize_portfolio(risk_tolerance=5, target_apy=10):
    """Optimize portfolio allocation based on risk tolerance and target APY"""
    data = generate_apy_data()
    
    # Filter by risk tolerance
    eligible = {k: v for k, v in data.items() if v["risk_score"] <= risk_tolerance + 2}
    
    if not eligible:
        eligible = data
    
    # Sort by APY/Risk ratio
    scored = []
    for pid, info in eligible.items():
        # Sharpe-like ratio: APY / Risk
        score = info["apy"] / max(info["risk_score"], 1)
        scored.append((pid, score, info))
    
    scored.sort(key=lambda x: x[1], reverse=True)
    
    # Allocate to top 5 protocols
    top_n = min(5, len(scored))
    allocations = {}
    total_score = sum(s[1] for s in scored[:top_n])
    
    for pid, score, info in scored[:top_n]:
        weight = (score / total_score) * 100
        allocations[pid] = {
            "weight": round(weight, 1),
            "apy": info["apy"],
            "chain": info["chain"],
            "name": info["name"],
            "category": info["category"],
            "risk_score": info["risk_score"],
            "expected_yield": round(portfolio["total_value"] * weight / 100 * info["apy"] / 100, 2)
        }
    
    return allocations

def get_rebalance_signal():
    """Check if portfolio needs rebalancing"""
    if not portfolio["allocations"]:
        return {"needed": True, "reason": "No allocations yet"}
    
    data = generate_apy_data()
    signals = []
    
    for pid, alloc in portfolio["allocations"].items():
        current = data.get(pid)
        if current:
            apy_diff = abs(current["apy"] - alloc["apy"])
            if apy_diff > 2.0:
                signals.append({
                    "protocol": alloc["name"],
                    "old_apy": alloc["apy"],
                    "new_apy": current["apy"],
                    "change": round(current["apy"] - alloc["apy"], 2)
                })
    
    if signals:
        return {"needed": True, "signals": signals}
    
    return {"needed": False, "reason": "Portfolio is balanced"}

class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress logs
    
    def do_GET(self):
        path = self.path
        
        if path == "/" or path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            with open("templates/index.html", "rb") as f:
                self.wfile.write(f.read())
        
        elif path == "/api/protocols":
            data = generate_apy_data()
            self.send_json(data)
        
        elif path == "/api/portfolio":
            self.send_json(portfolio)
        
        elif path.startswith("/api/optimize"):
            from urllib.parse import parse_qs, urlparse
            qs = parse_qs(urlparse(path).query)
            risk = int(qs.get("risk", [5])[0])
            target = int(qs.get("target", [10])[0])
            alloc = optimize_portfolio(risk, target)
            self.send_json(alloc)
        
        elif path == "/api/rebalance-check":
            signal = get_rebalance_signal()
            self.send_json(signal)
        
        elif path.startswith("/api/top"):
            data = generate_apy_data()
            sorted_data = sorted(data.values(), key=lambda x: x["apy"], reverse=True)[:10]
            self.send_json(sorted_data)
        
        elif path == "/api/chains":
            data = generate_apy_data()
            chains = {}
            for p in data.values():
                chain = p["chain"]
                if chain not in chains:
                    chains[chain] = {"protocols": 0, "total_apy": 0, "total_tvl": 0}
                chains[chain]["protocols"] += 1
                chains[chain]["total_apy"] += p["apy"]
                chains[chain]["total_tvl"] += p["tvl"]
            for c in chains:
                chains[c]["avg_apy"] = round(chains[c]["total_apy"] / chains[c]["protocols"], 2)
            self.send_json(chains)
        
        else:
            self.send_response(404)
            self.end_headers()
    
    def do_POST(self):
        path = self.path
        
        if path == "/api/rebalance":
            content_len = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_len)) if content_len else {}
            
            risk = body.get("risk_tolerance", 5)
            target = body.get("target_apy", 10)
            
            new_alloc = optimize_portfolio(risk, target)
            
            portfolio["allocations"] = new_alloc
            portfolio["last_rebalance"] = int(time.time())
            portfolio["rebalance_count"] += 1
            portfolio["history"].append({
                "timestamp": int(time.time()),
                "allocations": new_alloc,
                "risk_tolerance": risk
            })
            
            self.send_json({"status": "rebalanced", "portfolio": portfolio})
        
        else:
            self.send_response(404)
            self.end_headers()
    
    def send_json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

if __name__ == "__main__":
    server = http.server.HTTPServer(("0.0.0.0", PORT), Handler)
    print(f"DeFi Yield Optimizer running on port {PORT}")
    server.serve_forever()
