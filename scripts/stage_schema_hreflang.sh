#!/usr/bin/env bash
# 维度：结构化数据(Schema) + 国际化(hreflang) — 逐个关键 URL 检 JSON-LD 类型 + hreflang 标签
# 用法：bash stage_schema_hreflang.sh <session_id> <url1> [url2] ...
# 写入 state.stage_outputs.stage_schema.schema_hreflang
# ⚠️ 抓静态 HTML：server 端渲染的 JSON-LD(Shopify 多数如此)能检到；纯 JS 注入的检不到，
#    那种要用 web-access 浏览器渲染或 Google Rich Results Test 复核。

set +e
if [ $# -lt 2 ]; then echo "Usage: stage_schema_hreflang.sh <session_id> <url1> [url2] ..." >&2; exit 1; fi
SID="$1"; shift; URLS=("$@"); SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "🔍 Schema + hreflang 检测（${#URLS[@]} 个 URL，静态 HTML）"
TMP=$(mktemp -d); i=0
for u in "${URLS[@]}"; do i=$((i+1)); curl -s --max-time 25 -A "Mozilla/5.0" "$u" > "$TMP/p$i.html" 2>/dev/null; echo "$u" >> "$TMP/urls.txt"; done

python3 - "$SID" "$SK" "$TMP" << 'PY'
import sys,os,re,json
sid,sk,tmp=sys.argv[1],sys.argv[2],sys.argv[3]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
urls=open(os.path.join(tmp,"urls.txt")).read().split()
pages=[]
for i,u in enumerate(urls,1):
    try: h=open(os.path.join(tmp,f"p{i}.html"),encoding="utf-8",errors="ignore").read()
    except Exception: h=""
    # JSON-LD 类型
    types=[]
    for m in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', h, re.S|re.I):
        for t in re.findall(r'"@type"\s*:\s*"([^"]+)"', m): types.append(t)
    # hreflang
    hl=re.findall(r'<link[^>]+hreflang=["\']([^"\']+)["\']', h, re.I)
    pages.append({"url":u,"schema_types":sorted(set(types)),"schema_count":len(types),
                  "hreflang":sorted(set(hl)),"hreflang_count":len(set(hl))})
all_types=sorted({t for p in pages for t in p["schema_types"]})
any_hl=any(p["hreflang"] for p in pages)
data={"pages":pages,"all_schema_types":all_types,"has_hreflang":any_hl}
state_helpers.record_api_call(sid,"stage_schema","schema_hreflang","success",data=data,cost_usd=0.0,cost_note="免费(curl)")
print(f"✅ 检测 {len(pages)} 页")
print(f"   全站出现的 Schema 类型: {all_types or '⚠️ 未检到(可能 JS 注入,需浏览器复核)'}")
print(f"   hreflang(多语言/多国): {'有' if any_hl else '⚠️ 无'}")
for p in pages:
    print(f"   {p['url'][:50]} → schema:{p['schema_types'] or '无'} hreflang:{p['hreflang_count']}")
# 常见关键 schema 缺失提示
KEY={"Product","FAQPage","Organization","BreadcrumbList","Review","AggregateRating"}
miss=KEY-set(all_types)
if miss: print(f"   💡 常见关键 schema 缺失: {sorted(miss)}（电商/内容站建议补 Product/FAQPage/Organization）")
PY
rm -rf "$TMP"
