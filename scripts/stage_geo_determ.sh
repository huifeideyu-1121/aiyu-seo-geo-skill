#!/usr/bin/env bash
# 维度：GEO 确定性审计（全自抓，零 key，免费层核心）
# 三件套：① llms.txt 检测 ② AI 引用爬虫可访问性(robots) ③ 内容可抽取性/Citability 量化
# 用法：bash stage_geo_determ.sh <session_id> <domain> <url1> [url2] ...
# 写入 state.stage_outputs.stage_geo.determ
# 依据：Princeton GEO / AutoGEO —— AI 答案引擎能否「抓取→理解→引用」你的内容。

set +e
if [ $# -lt 3 ]; then echo "Usage: stage_geo_determ.sh <session_id> <domain> <url1> [url2] ..." >&2; exit 1; fi
SID="$1"; DOMAIN="$2"; shift 2; URLS=("$@"); SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "🔍 GEO 确定性审计：$DOMAIN（llms.txt + AI-bot + 可抽取性，全自抓）"
TMP=$(mktemp -d)
curl -s --max-time 20 -A "Mozilla/5.0" "https://$DOMAIN/llms.txt" -o "$TMP/llms.txt" -w "%{http_code}" > "$TMP/llms.code" 2>/dev/null
curl -s --max-time 20 -A "Mozilla/5.0" "https://$DOMAIN/llms-full.txt" -o /dev/null -w "%{http_code}" > "$TMP/llmsfull.code" 2>/dev/null
curl -s --max-time 20 -A "Mozilla/5.0" "https://$DOMAIN/robots.txt" -o "$TMP/robots.txt" 2>/dev/null
i=0; for u in "${URLS[@]}"; do i=$((i+1)); curl -s --max-time 25 -A "Mozilla/5.0" "$u" -o "$TMP/p$i.html" 2>/dev/null; echo "$u">>"$TMP/urls.txt"; done

python3 - "$SID" "$SK" "$TMP" "$DOMAIN" << 'PY'
import sys,os,re,json
sid,sk,tmp,dom=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers

# ① llms.txt
llms_code=open(os.path.join(tmp,"llms.code")).read().strip()
llmsfull_code=open(os.path.join(tmp,"llmsfull.code")).read().strip()
llms_txt=""
try: llms_txt=open(os.path.join(tmp,"llms.txt"),encoding="utf-8",errors="ignore").read()
except Exception: pass
has_llms = llms_code=="200" and ("# " in llms_txt or "## " in llms_txt) and len(llms_txt)>50
llms={"exists":has_llms,"http":llms_code,"has_full":llmsfull_code=="200",
      "sections":llms_txt.count("\n## "),"links":llms_txt.count("](")}

# ② AI 引用爬虫可访问性（robots.txt）
robots=""
try: robots=open(os.path.join(tmp,"robots.txt"),encoding="utf-8",errors="ignore").read()
except Exception: pass
CITE_BOTS=["GPTBot","OAI-SearchBot","ChatGPT-User","ClaudeBot","Claude-Web","anthropic-ai",
"PerplexityBot","Perplexity-User","Google-Extended","CCBot","Applebot-Extended","Bytespider",
"Amazonbot","Meta-ExternalAgent","cohere-ai","Diffbot","YouBot","Timpibot"]
# 解析 robots：按 User-agent 分组，看每个 bot（或 *）是否 Disallow: /
def blocked(ua):
    # 找该 UA 的组
    lines=robots.splitlines(); cur=[]; groups={}; agents=[]
    for ln in lines:
        s=ln.split("#")[0].strip()
        if not s: continue
        if s.lower().startswith("user-agent:"):
            a=s.split(":",1)[1].strip()
            agents.append(a); groups.setdefault(a,[])
        elif agents and (s.lower().startswith("disallow:") or s.lower().startswith("allow:")):
            for a in agents: groups[a].append(s)
        else:
            agents=[]
    rules=groups.get(ua) or groups.get("*") or []
    return any(r.lower()=="disallow: /" for r in rules)
blocked_bots=[b for b in CITE_BOTS if blocked(b)]
ai_access={"checked":len(CITE_BOTS),"blocked":blocked_bots,"blocked_count":len(blocked_bots),
           "all_open":len(blocked_bots)==0}

# ③ 可抽取性 / Citability（抽样页内容）
def textify(h):
    h=re.sub(r"<(script|style)[^>]*>.*?</\1>"," ",h,flags=re.S|re.I)
    return re.sub(r"<[^>]+>"," ",h)
def analyze(h):
    body=textify(h); words=re.findall(r"[A-Za-z一-鿿]+",body)
    paras=[p.strip() for p in re.split(r"\n{2,}|</p>|<br",h) if len(p.strip())>0]
    # 段落词数命中 40-160（RAG 友好 chunk）
    pw=[len(re.findall(r"[A-Za-z一-鿿]+",textify(p))) for p in paras]
    good_chunks=sum(1 for n in pw if 30<=n<=170)
    h2=len(re.findall(r"<h2",h,re.I)); h3=len(re.findall(r"<h3",h,re.I))
    qa=len(re.findall(r"<h[23][^>]*>[^<]*\?",h,re.I))      # 问句式小标题
    # 收紧"统计/数据"：只数百分比、货币、4位以上大数、"N million/billion"，不再数裸 x/k
    stats=len(re.findall(r"\d+(?:\.\d+)?%",body))+len(re.findall(r"\$\s?\d",body))+len(re.findall(r"\b\d{4,}\b",body))+len(re.findall(r"\b\d+(?:\.\d+)?\s?(?:million|billion)\b",body,re.I))
    cites=len(re.findall(r'href="https?://(?!'+re.escape(dom)+r')',h))  # 外链引用
    dates=1 if re.search(r"(20\d{2}[-/]\d{1,2})|datemodified|updated",h,re.I) else 0
    lists=len(re.findall(r"<(ul|ol|table)",h,re.I))
    # 0-100 Citability（归一化，避免人人满分；各项按目标值占比给分）
    def cap(v,t,pts): return min(v,t)/t*pts
    score=round(cap(good_chunks,15,25)+cap(qa,4,15)+cap(h2,8,10)+cap(stats,12,15)+cap(cites,8,15)+(10 if dates else 0)+cap(lists,5,10))
    return {"words":len(words),"good_chunks":good_chunks,"h2":h2,"qa_headings":qa,"stats":stats,
            "ext_citations":cites,"has_date":bool(dates),"lists":lists,"citability":int(score)}
urls=open(os.path.join(tmp,"urls.txt")).read().split() if os.path.exists(os.path.join(tmp,"urls.txt")) else []
pages=[]
for i,u in enumerate(urls,1):
    try: h=open(os.path.join(tmp,f"p{i}.html"),encoding="utf-8",errors="ignore").read()
    except Exception: continue
    a=analyze(h); a["url"]=u; pages.append(a)
avg_cite=round(sum(p["citability"] for p in pages)/len(pages)) if pages else 0

data={"llms_txt":llms,"ai_bot_access":ai_access,"extractability":{"pages":pages,"avg_citability":avg_cite}}
state_helpers.record_api_call(sid,"stage_geo","determ","success",data=data,cost_usd=0.0,cost_note="免费自抓")
print(f"① llms.txt: {'✅ 有' if has_llms else '⚠️ 无'}（{dom}/llms.txt http={llms_code}，full={'有' if llms['has_full'] else '无'}）")
print(f"② AI引用爬虫: 查{len(CITE_BOTS)}个，被robots拦 {len(blocked_bots)} 个 {blocked_bots or '（全放行✅）'}")
print(f"③ 可抽取性 Citability(抽样均): {avg_cite}/100")
for p in pages: print(f"   {p['url'][:48]} → {p['citability']}/100 (好chunk{p['good_chunks']} 问句标题{p['qa_headings']} 统计{p['stats']} 外引{p['ext_citations']})")
PY
rm -rf "$TMP"
