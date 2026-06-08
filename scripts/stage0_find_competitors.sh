#!/usr/bin/env bash
# Stage0 辅助 — 自动发现 SEO 竞品（当网站主不确定竞品时用；知道就直接传给 Stage3，不用跑这个）
# 按"共同排名词交集"找真实竞争对手，并过滤掉大平台（youtube/amazon/etsy/pinterest...非 DTC 同类）。
# 用法：bash stage0_find_competitors.sh <session_id> <domain> [location_code]
# 写入 state.stage_outputs.stage_0.competitors_found（供你挑选；最终用哪些由你/用户定）

set +e
if [ $# -lt 2 ]; then echo "Usage: stage0_find_competitors.sh <session_id> <domain> [loc]" >&2; exit 1; fi
SID="$1"; DOMAIN="$2"; LOC="${3:-2840}"
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
L=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_LOGIN',''))")
P=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_PASSWORD',''))")
if [ -z "$L" ]; then echo "❌ DataforSEO 未配置"; python3 "$SK/scripts/state_helpers.py" record "$SID" stage_0 competitors_found skipped "DataforSEO 未配置"; exit 1; fi

echo "🔍 Stage0 自动发现竞品：$DOMAIN（按共同排名词交集，已滤大平台）"
RF=$(mktemp)
curl -s --max-time 60 -u "$L:$P" -X POST "https://api.dataforseo.com/v3/dataforseo_labs/google/competitors_domain/live" \
  -H "Content-Type: application/json" \
  -d "[{\"target\":\"$DOMAIN\",\"location_code\":$LOC,\"language_code\":\"en\",\"limit\":30,\"order_by\":[\"intersections,desc\"]}]" > "$RF" 2>&1

python3 - "$RF" "$SID" "$SK" "$DOMAIN" << 'PY'
import json,sys
rf,sid,sk,dom=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
PLATFORMS={"youtube.com","amazon.com","etsy.com","pinterest.com","facebook.com","reddit.com","ebay.com",
"instagram.com","walmart.com","tiktok.com","instructables.com","wikipedia.org","google.com","aliexpress.com",
"temu.com","target.com","yelp.com","quora.com","linkedin.com","x.com","twitter.com"}
try:
    d=json.load(open(rf)); items=d["tasks"][0]["result"][0].get("items") or []; cost=d.get("cost",0)
except Exception as e:
    print("❌ 解析失败",e); state_helpers.record_api_call(sid,"stage_0","competitors_found","failed",error="解析失败"); sys.exit(1)
peers=[]; platforms=[]
for it in items:
    dd=it.get("domain","")
    if dd==dom: continue
    row={"domain":dd,"intersections":it.get("intersections")}
    (platforms if dd in PLATFORMS else peers).append(row)
state_helpers.record_api_call(sid,"stage_0","competitors_found","success",
    data={"peers":peers[:15],"platforms_filtered":[p["domain"] for p in platforms]},cost_usd=cost)
print(f"✅ 候选同类竞品（已滤掉 {len(platforms)} 个大平台）：")
for p in peers[:12]:
    print(f"   {p['domain']:<34} 共同词 {p['intersections']}")
print("\n⚠️ 这些是按算法找的候选。请把清单给网站主确认——他最清楚谁是真竞品。")
print("   选定后传给 Stage3：stage3_keyword_gap.sh <session> <你的域名> <竞品1> <竞品2> --seed=...")
PY
rm -f "$RF"
