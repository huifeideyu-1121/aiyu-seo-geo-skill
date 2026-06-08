#!/usr/bin/env python3
"""维度：内容质量 + 站内结构（纯分析已抓数据，不调 API）。
从 state 的 Stage1(抽样页) + Stage2(排名词) 算：薄内容/重复title、内链分布。
蚕食(cannibalization)需 query×page，最可靠来自 GSC（见 gsc_pull 的 cannibalization 字段）；
无 GSC 时这里给一个基于排名词 URL 的弱信号并标注"需 GSC 确认"。

用法：python3 stage_analysis.py <session_id>
写入 state.stage_outputs.stage_analysis.{content_quality, internal_structure, cannibalization}
"""
import sys, json
from pathlib import Path
from collections import Counter

SK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SK / "scripts"))
import state_helpers


def main():
    if len(sys.argv) < 2:
        print("Usage: stage_analysis.py <session_id>", file=sys.stderr); sys.exit(1)
    sid = sys.argv[1]
    th = json.loads((SK / "references" / "thresholds.json").read_text())
    st = state_helpers.get_state(sid) or {}
    so = st.get("stage_outputs", {})
    pages = (so.get("stage_1", {}).get("onpage_tech", {}) or {}).get("pages", []) or []
    idx = (so.get("stage_idx", {}).get("indexation", {}) or {})

    # 内容质量（抽样页）
    minw = th["technical"]["min_word_count_product"]
    thin = [p["url"] for p in pages if (p.get("word_count") or 0) < minw]
    titles = [p.get("title") for p in pages if p.get("title")]
    dup_titles = [t for t, c in Counter(titles).items() if c > 1]
    avg_w = round(sum((p.get("word_count") or 0) for p in pages) / len(pages)) if pages else 0
    content = {"sampled": len(pages), "avg_word_count": avg_w, "thin_pages": thin,
               "thin_count": len(thin), "duplicate_titles": dup_titles}

    # 站内结构（抽样页内链）
    il = [p.get("internal_links") or 0 for p in pages]
    low_il = [p["url"] for p in pages if (p.get("internal_links") or 0) < th["technical"]["min_internal_links"]]
    structure = {"sampled": len(pages), "avg_internal_links": round(sum(il) / len(il)) if il else 0,
                 "min_internal_links": min(il) if il else 0, "low_internal_link_pages": low_il,
                 "sitemap_urls": idx.get("sitemap_urls"),
                 "note": "孤儿页/点击深度需全站爬虫(可选深度模式)，此处为抽样页内链信号"}

    # 蚕食弱信号（无 GSC 时）：排名词的 ranking URL 分布
    canni_gsc = (so.get("stage_2", {}).get("gsc", {}) or {}).get("cannibalization")
    if canni_gsc:
        cannibal = {"source": "GSC(可靠)", "cases": canni_gsc}
    else:
        kws = (so.get("stage_2", {}).get("ranked_keywords", {}) or {}).get("keywords", []) or []
        url_counts = Counter(k.get("url") for k in kws if k.get("url"))
        cannibal = {"source": "弱信号(需GSC确认)",
                    "note": "第三方排名词每词只给一个 URL，无法直接判蚕食；真蚕食需 GSC query×page。",
                    "top_ranking_urls": url_counts.most_common(8)}

    state_helpers.record_api_call(sid, "stage_analysis", "content_quality", "success", data=content, cost_usd=0.0)
    state_helpers.record_api_call(sid, "stage_analysis", "internal_structure", "success", data=structure, cost_usd=0.0)
    state_helpers.record_api_call(sid, "stage_analysis", "cannibalization", "success", data=cannibal, cost_usd=0.0)
    print(f"✅ 内容质量：抽样{content['sampled']}页 均{avg_w}字 薄内容{content['thin_count']}页 重复title{len(dup_titles)}")
    print(f"✅ 站内结构：均内链{structure['avg_internal_links']} 低内链页{len(low_il)}")
    print(f"✅ 蚕食：{cannibal['source']}")


if __name__ == "__main__":
    main()
