#!/usr/bin/env bash
# Stage5+6 数据 — SimilarWeb 全量（Apify radeance/similarweb-scraper）
# 一次拿到：总访问、渠道拆分、★AI 引荐流量占比(ChatGPT/Claude/Perplexity/Gemini)、引用域(外链代理)、top竞品、全球排名
# 用法：bash stage_similarweb.sh <session_id> <domain1> [domain2] ...（建议带 2-3 个竞品做对比）
# 写入 state.stage_outputs.shared.similarweb（Stage5 权重 + Stage6 GEO 都读它）

set +e
if [ $# -lt 2 ]; then echo "Usage: stage_similarweb.sh <session_id> <domain1> [domain2] ..." >&2; exit 1; fi
SID="$1"; shift; DOMAINS=("$@")
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APIFY=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('APIFY_TOKEN',''))")
if [ -z "$APIFY" ]; then echo "❌ APIFY_TOKEN 未配置"; python3 "$SK/scripts/state_helpers.py" record "$SID" shared similarweb skipped "APIFY_TOKEN 未配置"; exit 1; fi

echo "🔍 SimilarWeb 全量（${#DOMAINS[@]} 域名，含 AI 流量 + 引用域）..."
IN=$(python3 -c "import json,sys;print(json.dumps({'urls':sys.argv[1:]}))" "${DOMAINS[@]}")
RF=$(mktemp)
curl -s --max-time 280 -X POST "https://api.apify.com/v2/acts/radeance~similarweb-scraper/run-sync-get-dataset-items?token=$APIFY" \
  -H "Content-Type: application/json" -d "$IN" > "$RF" 2>&1

python3 - "$RF" "$SID" "$SK" << 'PY'
import json,sys
rf,sid,sk=sys.argv[1],sys.argv[2],sys.argv[3]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
try: raw=json.load(open(rf))
except Exception as e: print("❌ 解析失败",e); state_helpers.record_api_call(sid,"shared","similarweb","failed",error="解析失败"); sys.exit(1)
if isinstance(raw,dict) and raw.get("error"):
    print("❌ Apify 错误:",raw["error"].get("type")); state_helpers.record_api_call(sid,"shared","similarweb","failed",error=str(raw["error"].get("type"))); sys.exit(1)
if not isinstance(raw,list) or not raw:
    print("❌ 空返回"); state_helpers.record_api_call(sid,"shared","similarweb","failed",error="空返回"); sys.exit(1)
def pct(v): return round((v or 0)*100,1)
sites=[]
for it in raw:
    ai={"chatgpt":it.get("aiTrafficShareChatgpt"),"claude":it.get("aiTrafficShareClaude"),
        "perplexity":it.get("aiTrafficSharePerplexity"),"gemini":it.get("aiTrafficShareGemini"),
        "copilot":it.get("aiTrafficShareCopilot")}
    ai_total=sum(v for v in ai.values() if isinstance(v,(int,float)))
    sites.append({
        "domain":it.get("domain"),"total_visits":it.get("totalVisits") or 0,
        "global_rank":it.get("rankGlobal"),
        "channels":{"direct":pct(it.get("directTraffic")),"search":pct(it.get("searchTraffic")),
                    "social":pct(it.get("socialTraffic")),"referral":pct(it.get("referralTraffic")),
                    "mail":pct(it.get("mailTraffic")),"paid_search":pct(it.get("searchPaidTraffic"))},
        "referring_domains":it.get("total_incoming_referring_domains"),
        "top_referring":(it.get("top_incoming_referring_domains") or [])[:8],
        "ai_traffic_share_pct":round(ai_total*100,3),"ai_breakdown":{k:pct(v) for k,v in ai.items()},
        "top_competitors":(it.get("top_competitors") or [])[:6],
    })
sites.sort(key=lambda s:-(s["total_visits"] or 0))
state_helpers.record_api_call(sid,"shared","similarweb","success",data={"sites":sites},cost_usd=0.15)
print(f"✅ {len(sites)} 域名")
print(f"{'域名':<26}{'总访问/月':>12}{'引用域':>8}{'AI流量%':>9}")
for s in sites:
    print(f"{str(s['domain']):<26}{s['total_visits']:>12,.0f}{str(s['referring_domains'] or '-'):>8}{s['ai_traffic_share_pct']:>9}")
PY
rm -f "$RF"
