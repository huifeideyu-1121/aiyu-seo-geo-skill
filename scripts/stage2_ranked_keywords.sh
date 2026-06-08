#!/usr/bin/env bash
# Stage2 — 站点当前关键词足迹（你现在排到哪些词、什么名次）
# 用法：bash stage2_ranked_keywords.sh <session_id> <domain> [location_code]
#   默认 location_code=2840 (US)
# 写入 state.stage_outputs.stage_2.ranked_keywords

set +e
if [ $# -lt 2 ]; then echo "Usage: stage2_ranked_keywords.sh <session_id> <domain> [location_code]" >&2; exit 1; fi
SID="$1"; DOMAIN="$2"; LOC="${3:-2840}"
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
L=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_LOGIN',''))")
P=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_PASSWORD',''))")
if [ -z "$L" ]; then echo "❌ DataforSEO 未配置"; python3 "$SK/scripts/state_helpers.py" record "$SID" stage_2 ranked_keywords skipped "DataforSEO 未配置"; exit 1; fi

echo "🔍 Stage2 抓 $DOMAIN 当前排名词（DataforSEO ranked_keywords, loc=$LOC）..."
RF=$(mktemp)
curl -s --max-time 90 -u "$L:$P" -X POST "https://api.dataforseo.com/v3/dataforseo_labs/google/ranked_keywords/live" \
  -H "Content-Type: application/json" \
  -d "[{\"target\":\"$DOMAIN\",\"location_code\":$LOC,\"language_code\":\"en\",\"limit\":200,\"order_by\":[\"ranked_serp_element.serp_item.rank_absolute,asc\"]}]" > "$RF" 2>&1

python3 - "$RF" "$SID" "$SK" << 'PY'
import json,sys
rf,sid,sk=sys.argv[1],sys.argv[2],sys.argv[3]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
try:
    d=json.load(open(rf)); res=d["tasks"][0]["result"][0]
except Exception as e:
    print("❌ 解析失败:",e); state_helpers.record_api_call(sid,"stage_2","ranked_keywords","failed",error="解析失败"); sys.exit(1)
items=res.get("items") or []
rows=[]
for it in items:
    try:
        kd=it["keyword_data"]; se=it["ranked_serp_element"]["serp_item"]
        rows.append({"keyword":kd["keyword"],"position":se.get("rank_absolute"),
                     "volume":(kd.get("keyword_info") or {}).get("search_volume") or 0,
                     "url":se.get("url","")})
    except Exception: continue
# 分桶
p1=[r for r in rows if r["position"] and r["position"]<=10]
strike=[r for r in rows if r["position"] and 11<=r["position"]<=20]
rows.sort(key=lambda r:(r["position"] or 999))
data={"domain":d["tasks"][0]["data"].get("target"),"total_count":res.get("total_count"),
      "fetched":len(rows),"page1_count":len(p1),"striking_distance_count":len(strike),
      "keywords":rows,"striking_distance":sorted(strike,key=lambda r:-r["volume"])[:30]}
state_helpers.record_api_call(sid,"stage_2","ranked_keywords","success",data=data,cost_usd=d.get("cost",0.011))
print(f"✅ 排名词总数 {res.get('total_count')}，抓回 {len(rows)}")
print(f"   首页(≤10名): {len(p1)} 个 | 临门一脚(11-20名): {len(strike)} 个 ← 最高 ROI 优化对象")
print("   首页词样例:")
for r in p1[:8]: print(f"     {r['position']:>3}  vol {r['volume']:<6} {r['keyword'][:45]}")
PY
rm -f "$RF"
