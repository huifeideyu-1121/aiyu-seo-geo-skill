#!/usr/bin/env bash
# Stage1+4 — 技术体检 + on-page（零-key 纯自抓，免费层核心）
# 用法：bash stage1_onpage_tech.sh <session_id> <url1> [url2] ...
#   建议：首页 + 1 爆款产品页 + 1 集合/类目页 + 1 篇博客（覆盖各模板）
# 全部 curl 自抓 HTML/robots/sitemap 解析，不需要任何 API key、不花钱。
# 写入 state.stage_outputs.stage_1.onpage_tech
# 说明：纯自抓拿不到 JS 渲染后内容和真实 CWV；若用户配了 DataForSEO，可另跑 on_page 增强（pro 可选）。

set +e
if [ $# -lt 2 ]; then echo "Usage: stage1_onpage_tech.sh <session_id> <url1> [url2] ..." >&2; exit 1; fi
SID="$1"; shift; URLS=("$@"); SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST=$(python3 -c "import sys;from urllib.parse import urlparse;print(urlparse(sys.argv[1]).netloc)" "${URLS[0]}")
ROBOTS=$(curl -s --max-time 15 -A "Mozilla/5.0" -o /dev/null -w "%{http_code}" "https://$HOST/robots.txt")
SMAP=$(curl -s --max-time 15 -A "Mozilla/5.0" -o /dev/null -w "%{http_code}" "https://$HOST/sitemap.xml")
RHS=$(curl -s --max-time 15 -A "Mozilla/5.0" "https://$HOST/robots.txt" | grep -ci "sitemap:")
echo "🔍 Stage1 技术+on-page（零-key 自抓）：$HOST（${#URLS[@]} 个 URL）"
echo "   robots.txt HTTP=$ROBOTS | sitemap.xml HTTP=$SMAP | robots 内声明 sitemap: $RHS 处"

TMP=$(mktemp -d); i=0
for u in "${URLS[@]}"; do
  i=$((i+1))
  curl -s --max-time 25 -A "Mozilla/5.0" -L "$u" -o "$TMP/p$i.html" \
    -w "%{http_code} %{time_total} %{url_effective}" > "$TMP/p$i.meta" 2>/dev/null
  echo "$u" >> "$TMP/urls.txt"
done

python3 - "$SID" "$SK" "$TMP" "$HOST" "$ROBOTS" "$SMAP" "$RHS" << 'PY'
import sys,os,re
sid,sk,tmp,host,robots,smap,rhs=sys.argv[1:8]
sys.path.insert(0,f"{sk}/scripts"); import state_helpers
urls=open(os.path.join(tmp,"urls.txt")).read().split()
def textify(h):
    h=re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>"," ",h,flags=re.S|re.I)
    return re.sub(r"<[^>]+>"," ",h)
pages=[]
for i,u in enumerate(urls,1):
    try: h=open(os.path.join(tmp,f"p{i}.html"),encoding="utf-8",errors="ignore").read()
    except Exception: h=""
    meta=open(os.path.join(tmp,f"p{i}.meta")).read().split() if os.path.exists(os.path.join(tmp,f"p{i}.meta")) else []
    code=meta[0] if meta else "?"; ttot=float(meta[1]) if len(meta)>1 else 0; final=meta[2] if len(meta)>2 else u
    title=""; m=re.search(r"<title[^>]*>(.*?)</title>",h,re.S|re.I)
    if m: title=re.sub(r"\s+"," ",m.group(1)).strip()
    desc=""; m=re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)',h,re.I) or re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*name=["\']description',h,re.I)
    if m: desc=m.group(1).strip()
    h1=[re.sub(r"<[^>]+>","",x).strip() for x in re.findall(r"<h1[^>]*>(.*?)</h1>",h,re.S|re.I)]
    canonical=""; m=re.search(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)',h,re.I)
    if m: canonical=m.group(1)
    metarobots=""; m=re.search(r'<meta[^>]+name=["\']robots["\'][^>]*content=["\']([^"\']*)',h,re.I)
    if m: metarobots=m.group(1).lower()
    text=textify(h); words=len(re.findall(r"[A-Za-z一-鿿]+",text))
    internal=len(re.findall(r'href=["\'](?:https?://'+re.escape(host)+r'|/)[^"\']*',h))
    imgs=re.findall(r"<img\b[^>]*>",h,re.I); no_alt=sum(1 for im in imgs if not re.search(r'\balt=["\'][^"\']',im))
    tl=len(title)
    issues=[]
    if not title: issues.append("no_title")
    elif tl>60: issues.append("title_too_long")
    elif tl<30: issues.append("title_too_short")
    if not desc: issues.append("no_description")
    if not h1: issues.append("no_h1")
    elif len(h1)>1: issues.append("multiple_h1")
    if imgs and no_alt: issues.append(f"no_image_alt({no_alt}/{len(imgs)})")
    if "noindex" in metarobots: issues.append("noindex")
    if not final.startswith("https://"): issues.append("not_https")
    if str(code).startswith(("4","5")): issues.append(f"http_{code}")
    if words < 200: issues.append("low_content")
    pages.append({"url":u,"final_url":final,"status":code,"title":title,"title_len":tl,
                  "description":desc,"desc_len":len(desc),"h1":h1,"internal_links":internal,
                  "word_count":words,"load_ms":int(ttot*1000),"canonical":canonical,
                  "meta_robots":metarobots,"images":len(imgs),"images_no_alt":no_alt,"issues":issues})
data={"host":host,"robots_http":robots,"sitemap_http":smap,"robots_declares_sitemap":int(rhs),
      "method":"self_fetch_zero_key","pages":pages}
state_helpers.record_api_call(sid,"stage_1","onpage_tech","success",data=data,cost_usd=0.0,cost_note="免费自抓")
print(f"✅ 体检 {len(pages)} 个页面（零成本自抓）")
for p in pages:
    print(f"   {str(p['url'])[:52]}  [{p['status']}]")
    print(f"     title({p['title_len']}) h1={p['h1'][:1]} 内链~{p['internal_links']} 字数{p['word_count']} 加载{p['load_ms']}ms")
    if p["issues"]: print(f"     ⚠️ {', '.join(p['issues'])}")
PY
rm -rf "$TMP"
