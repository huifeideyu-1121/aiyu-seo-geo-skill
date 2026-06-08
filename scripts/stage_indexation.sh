#!/usr/bin/env bash
# 维度：收录与覆盖 — sitemap URL 数 vs 谷歌实际收录数（SerpApi site:）+ 收录率
# 用法：bash stage_indexation.sh <session_id> <domain>
# 写入 state.stage_outputs.stage_idx.indexation
# 注：site: 收录数是谷歌的粗略估计；owned 站可另跑 gsc_pull / URL Inspection 拿精确覆盖态。

set +e
if [ $# -lt 2 ]; then echo "Usage: stage_indexation.sh <session_id> <domain>" >&2; exit 1; fi
SID="$1"; DOMAIN="$2"; SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERP=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('SERPAPI_KEY',''))")

echo "🔍 收录与覆盖：$DOMAIN"
# 1) sitemap URL 总数（处理 sitemap index → 子图）
SMAP_COUNT=$(python3 - "$DOMAIN" << 'PY'
import sys,urllib.request,re
dom=sys.argv[1]
def fetch(u):
    try:
        req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
        return urllib.request.urlopen(req,timeout=20).read().decode("utf-8","ignore")
    except Exception: return ""
root=fetch(f"https://{dom}/sitemap.xml")
locs=re.findall(r"<loc>([^<]+)</loc>",root)
total=0
if "<sitemapindex" in root:
    for child in locs[:25]:
        x=fetch(child.replace("&amp;","&")); total+=len(re.findall(r"<loc>",x))
else:
    total=len(locs)
print(total)
PY
)
# 2) 谷歌实际收录数（SerpApi site:）
INDEXED="N/A"
if [ -n "$SERP" ]; then
  INDEXED=$(curl -s --max-time 40 "https://serpapi.com/search.json?engine=google&q=site:$DOMAIN&num=10&api_key=$SERP" | python3 -c "import json,sys;d=json.load(sys.stdin);print((d.get('search_information') or {}).get('total_results','N/A'))" 2>/dev/null)
fi

python3 - "$SID" "$SK" "$DOMAIN" "$SMAP_COUNT" "$INDEXED" << 'PY'
import sys
sid,sk,dom,smap,idx=sys.argv[1:6]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
smap=int(smap) if str(smap).isdigit() else None
try: idxn=int(idx)
except Exception: idxn=None
ratio=None
if smap and idxn: ratio=round(idxn/smap,2)
data={"sitemap_urls":smap,"google_indexed_est":idxn,"indexed_ratio":ratio}
state_helpers.record_api_call(sid,"stage_idx","indexation","success",data=data,cost_usd=0.005)
print(f"✅ sitemap 列出 {smap} 个 URL；谷歌约收录 {idxn}；收录率 {ratio}")
if ratio is not None and ratio<0.6: print("   🔴 收录率偏低(<60%)：大量页面没被谷歌收录，查 robots/canonical/内链/sitemap 提交")
elif idxn and smap and idxn>smap*1.5: print("   🟡 收录数远多于 sitemap：可能有参数页/重复页被收(索引膨胀)")
PY
