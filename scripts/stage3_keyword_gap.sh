#!/usr/bin/env bash
# Stage3 — 竞品关键词缺口（竞品排到、你没排到的词）+ 相关性过滤（通用，不写死品类）
# 用法：bash stage3_keyword_gap.sh <session_id> <your_domain> <comp1> [comp2...] [--loc=2840] [--seed="kw1,kw2"]
#   --seed：Stage0 的核心目标词（逗号分隔），作为相关性锚点之一（可选但强烈建议）
#
# 相关性逻辑（见 SKILL Stage3）：从 站点已排名词 + 关键页title/h1 + seed 自动建"站点词汇画像"，
# 给每个缺口词按 词汇重叠 + 多竞品频次 打分，剔竞品品牌词；分两视图：on_niche(对路) / raw(全量)。
# 脚本只做"粗筛+打分"，最终语义精筛由跑 skill 的 Claude 做（词汇重叠抓不到的离题词）。

set +e
if [ $# -lt 3 ]; then echo "Usage: stage3_keyword_gap.sh <session_id> <your_domain> <comp1> [comp2...] [--loc=2840] [--seed=\"kw1,kw2\"]" >&2; exit 1; fi
SID="$1"; YOU="$2"; shift 2
LOC=2840; SEED=""; COMPS=()
for a in "$@"; do case "$a" in --loc=*) LOC="${a#--loc=}";; --seed=*) SEED="${a#--seed=}";; *) COMPS+=("$a");; esac; done
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
L=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_LOGIN',''))")
P=$(python3 -c "import json;print(json.load(open('$HOME/.claude/settings.json')).get('env',{}).get('DATAFORSEO_PASSWORD',''))")
if [ -z "$L" ]; then echo "❌ DataforSEO 未配置"; python3 "$SK/scripts/state_helpers.py" record "$SID" stage_3 keyword_gap skipped "DataforSEO 未配置"; exit 1; fi

echo "🔍 Stage3 竞品缺口 + 相关性过滤：你=$YOU vs ${COMPS[*]} (loc=$LOC)"
TMP=$(mktemp -d)
for c in "${COMPS[@]}"; do
  curl -s --max-time 90 -u "$L:$P" -X POST "https://api.dataforseo.com/v3/dataforseo_labs/google/domain_intersection/live" \
    -H "Content-Type: application/json" \
    -d "[{\"target1\":\"$c\",\"target2\":\"$YOU\",\"intersections\":false,\"location_code\":$LOC,\"language_code\":\"en\",\"limit\":200,\"order_by\":[\"keyword_data.keyword_info.search_volume,desc\"]}]" > "$TMP/$c.json" 2>&1
done

python3 - "$SID" "$SK" "$TMP" "$YOU" "$SEED" "${COMPS[@]}" << 'PY'
import json,sys,os,re
sid,sk,tmp,you,seed=sys.argv[1:6]; comps=sys.argv[6:]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers

STOP=set("a an the for of and or with to in on at your my our you we is are be best how much vs cheap buy shop online sale near me top good great new 2024 2025 2026 com www".split())
def toks(s):
    return [t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if len(t)>=3 and t not in STOP]

# 1) 建站点相关性画像：自排名词 + 关键页 title/h1 + seed
st=state_helpers.get_state(sid) or {}
so=st.get("stage_outputs",{})
profile={}
def add(text,w=1):
    for t in toks(text): profile[t]=profile.get(t,0)+w
for it in (so.get("stage_2",{}).get("ranked_keywords",{}) or {}).get("keywords",[]) or []:
    add(it.get("keyword"),1)
for p in (so.get("stage_1",{}).get("onpage_tech",{}) or {}).get("pages",[]) or []:
    add(p.get("title"),2); add(" ".join(p.get("h1") or []) if isinstance(p.get("h1"),list) else p.get("h1"),2)
for s in [x.strip() for x in (seed or "").split(",") if x.strip()]:
    add(s,3)
profile_tokens=set(profile.keys())

# 竞品品牌 token（域名 label，用于剔品牌词）
brand=set()
for c in comps:
    label=c.split(".")[0].lower()
    brand.add(label)

# 2) 合并各竞品缺口 + 打分
gap={}; per_comp={}; cost=0.0
for c in comps:
    try: d=json.load(open(os.path.join(tmp,f"{c}.json"))); res=d["tasks"][0]["result"][0]; cost+=d.get("cost",0) or 0
    except Exception: per_comp[c]={"error":True}; continue
    items=res.get("items") or []; per_comp[c]={"total":res.get("total_count"),"sample":len(items),"on_niche":0}
    for it in items:
        try: kw=it["keyword_data"]["keyword"]; v=(it["keyword_data"].get("keyword_info") or {}).get("search_volume") or 0
        except Exception: continue
        kt=toks(kw)
        is_brand=any(b in "".join(kt) for b in brand) or any(b in kw.lower().replace(" ","") for b in brand)
        overlap=sum(1 for t in set(kt) if t in profile_tokens)
        if kw not in gap:
            gap[kw]={"keyword":kw,"volume":v,"from":[c],"overlap":overlap,"brand":is_brand}
        else:
            gap[kw]["volume"]=max(gap[kw]["volume"],v)
            if c not in gap[kw]["from"]: gap[kw]["from"].append(c)
# 多竞品频次加权 + on_niche 判定
for kw,g in gap.items():
    g["multi"]=len(g["from"]); g["score"]=g["overlap"]+(1 if g["multi"]>=2 else 0)
    # 语法垃圾守卫（通用，不写死品类）：多词但去重(去尾s归一)后只剩单一词根，如 "pets and pet" → 无新概念，剔除
    mt=toks(kw); _stem=lambda t:(t[:-1] if t.endswith("s") and len(t)>3 else t)
    dup_junk=(len(mt)>=2 and len({_stem(x) for x in mt})<=1)
    g["on_niche"]=(not g["brand"]) and g["overlap"]>=1 and not dup_junk
for c in comps:
    if "error" in per_comp.get(c,{}): continue
    on=sum(1 for g in gap.values() if c in g["from"] and g["on_niche"]); tot=sum(1 for g in gap.values() if c in g["from"])
    per_comp[c]["on_niche"]=on; per_comp[c]["on_niche_ratio"]=round(on/tot,2) if tot else 0
    per_comp[c]["off_niche_warning"]= (per_comp[c]["on_niche_ratio"]<0.3)

raw=sorted(gap.values(),key=lambda r:-r["volume"])
on_niche=sorted([g for g in gap.values() if g["on_niche"]],key=lambda r:(-r["score"],-r["volume"]))
data={"your_domain":you,"competitors":comps,"per_competitor":per_comp,
      "profile_tokens":sorted(profile_tokens),"seed":seed,
      "unique_gap_count":len(raw),"on_niche_count":len(on_niche),
      "on_niche_gap":[{k:g[k] for k in ("keyword","volume","from","overlap","score")} for g in on_niche[:60]],
      "raw_top_gap":[{"keyword":g["keyword"],"volume":g["volume"],"from":g["from"],"on_niche":g["on_niche"]} for g in raw[:80]]}
state_helpers.record_api_call(sid,"stage_3","keyword_gap","success",data=data,cost_usd=round(cost,4))

print(f"✅ 缺口 {len(raw)} 词 → 相关过滤后「对路」{len(on_niche)} 词")
if not profile_tokens:
    print("   ⚠️ 站点画像为空（Stage1/2 未先跑或无数据 + 无 seed）→ 相关性过滤降级，只给原始全量。建议先跑 Stage1/2 或传 --seed。")
print("   站点画像词样例:", ", ".join(sorted(profile_tokens))[:120] or "(空)")
for c,info in per_comp.items():
    w=" ⚠️竞品可能选偏" if info.get("off_niche_warning") else ""
    print(f"   {c}: 缺口{info.get('total','?')} 对路率{info.get('on_niche_ratio','?')}{w}")
print("   ✅ 对路缺口 TOP（=优先内容选题，按相关性+量排）:")
for g in on_niche[:12]:
    print(f"     vol {g['volume']:<7} score{g['score']} {g['keyword'][:45]} ({'+'.join(g['from'])})")
PY
rm -rf "$TMP"
