#!/usr/bin/env python3
"""Stage7 — 合成 SEO/GEO 诊断报告（评分 + 路线图），出 markdown + 独立 HTML（左侧目录导航）。
用法：python3 stage7_generate_report.py <session> [--output=基名] [--domain=x] [--format=both|md|html]
不传 --output：打印 md 到 stdout。
"""
import sys, json, re, html, base64
from pathlib import Path
from datetime import datetime, timezone

SK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SK / "scripts"))
import state_helpers


def load_thresholds():
    return json.loads((SK / "references" / "thresholds.json").read_text())


def score_emoji(s):
    return "🟢" if s >= 4 else ("🟡" if s >= 3 else "🔴")


def _match_site(sites, target):
    if not sites:
        return None
    t = (target or "").lower().replace("www.", "").strip("/")
    for s in sites:
        if t and t in str(s.get("domain", "")).lower():
            return s
    return None


def _ai_pct(v):
    """radeance 的 AI 流量字段不可靠（常出现 70/100），>20 视为异常。"""
    try:
        v = float(v)
    except Exception:
        return None
    return v if v <= 20 else None  # None = 字段异常/不可信


def grade(state, th, target=None):
    out = {}
    so = state.get("stage_outputs", {})
    s1 = so.get("stage_1", {}).get("onpage_tech")
    if s1:
        pages = s1.get("pages", [])
        n_issues = sum(len(p.get("issues") or []) for p in pages)
        no_sitemap = str(s1.get("sitemap_http")) not in ("200", "301", "302")
        sc = 5 - (1 if no_sitemap else 0) - min(2, n_issues // max(1, len(pages)))
        out["technical"] = (max(1, sc), f"{len(pages)}页体检，共{n_issues}个问题，sitemap {'缺' if no_sitemap else 'OK'}")
        bad_title = sum(1 for p in pages if not p.get("title") or p.get("title_len", 0) > 60 or p.get("title_len", 0) < 30)
        no_h1 = sum(1 for p in pages if not p.get("h1"))
        out["onpage"] = (max(1, 5 - min(3, bad_title) - (1 if no_h1 else 0)), f"{bad_title}/{len(pages)}页 title 有问题，{no_h1}页缺 H1")
    idx = so.get("stage_idx", {}).get("indexation")
    if idx:
        r = idx.get("indexed_ratio")
        # 收录是"卫生项"非"优秀项"：正常最多 4 分(被收录≠SEO好)，异常才扣
        sc = 3 if r is None else (4 if 0.8 <= r <= 1.3 else (3 if 0.6 <= r < 0.8 else (2 if r < 0.6 else 3)))
        out["indexation"] = (sc, f"收录{idx.get('google_indexed_est')}/{idx.get('sitemap_urls')} 页，收录率{r}（被收录是底线，非加分）")
    s2 = so.get("stage_2", {}).get("ranked_keywords")
    if s2:
        p1 = s2.get("page1_count", 0); strike = s2.get("striking_distance_count", 0); tot = s2.get("total_count", 0)
        kws = s2.get("keywords") or []
        # 品牌词从域名自动识别：搜自己牌子排第一是"白送的"，不能算 SEO 战绩
        label = re.sub(r"[^a-z0-9]", "", ((target or s2.get("domain", "")).split(".")[0]).lower())
        core = re.sub(r"(gear|shop|store|co|inc|llc|official|usa|hq|brand|app|online|the)$", "", label) or label
        def _is_brand(kw):
            c = re.sub(r"[^a-z0-9]", "", str(kw).lower())
            return bool(c) and len(core) >= 3 and (core in c or label in c or c in label)
        nb_p1 = sum(1 for k in kws if (k.get("position") or 99) <= 10 and not _is_brand(k.get("keyword", "")))
        # 用"非品牌首页词"评分（无词表的老 session 回退用总数）
        base = nb_p1 if kws else p1
        sc = 1 if base == 0 else (2 if base < 5 else (3 if base < 15 else (4 if base < 40 else 5)))
        nb_note = f"(非品牌仅{nb_p1})" if kws and nb_p1 != p1 else ""
        out["rankings"] = (sc, f"排名词{tot}，首页{p1}{nb_note}，临门一脚{strike}")
    s3 = so.get("stage_3", {}).get("keyword_gap")
    if s3:
        on = s3.get("on_niche_count", s3.get("unique_gap_count", 0))
        sc = 5 if on < 50 else (4 if on < 300 else (3 if on < 1500 else 2))
        out["keyword_gap"] = (sc, f"对路缺口{on}词（原始{s3.get('unique_gap_count')}）")
    cq = so.get("stage_analysis", {}).get("content_quality")
    if cq:
        n = cq.get("sampled") or 1; thin = cq.get("thin_count", 0)
        # 字数仅是"质量代理"，无法证明内容好；故封顶 4，有薄/重复再扣
        sc = 4 - min(3, round(3 * thin / n)) - (1 if cq.get("duplicate_titles") else 0)
        out["content"] = (max(1, sc), f"抽样{n}页 均{cq.get('avg_word_count')}字 薄内容{thin}页（字数仅代理，真实质量需人工/付费看）")
    stc = so.get("stage_analysis", {}).get("internal_structure")
    if stc:
        n = stc.get("sampled") or 1; low = len(stc.get("low_internal_link_pages") or [])
        # 有内链是基础，全站孤儿页/点击深度需深爬；封顶 4
        sc = 4 - min(3, round(3 * low / n))
        out["structure"] = (max(1, sc), f"抽样均内链{stc.get('avg_internal_links')}，低内链页{low}/{n}（仅抽样，孤儿页需深爬）")
    sch = so.get("stage_schema", {}).get("schema_hreflang")
    if sch:
        types = set(sch.get("all_schema_types") or [])
        key = {"Product", "FAQPage", "Organization", "BreadcrumbList"}
        hit = len(key & types)
        sc = 1 if not types else (2 if hit == 0 else (3 if hit == 1 else (4 if hit == 2 else 5)))
        out["schema"] = (sc, f"检到 schema:{sorted(types) or '无'}；hreflang:{'有' if sch.get('has_hreflang') else '无'}")
    geo = so.get("stage_geo", {}).get("determ")
    if geo:
        llms = (geo.get("llms_txt") or {}).get("exists")
        bot = geo.get("ai_bot_access") or {}
        cit = (geo.get("extractability") or {}).get("avg_citability", 0)
        sc = 1 + (2 if bot.get("all_open") else 0) + (1 if llms else 0) + (1 if cit >= 60 else 0)
        out["geo_ready"] = (min(5, sc), f"llms.txt {'有' if llms else '无'}，AI爬虫拦 {bot.get('blocked_count',0)}，Citability {cit}")
    sw = so.get("shared", {}).get("similarweb", {}).get("sites", [])
    me = _match_site(sw, target)
    if me:
        rd = me.get("referring_domains") or 0
        b = th["authority"]["referring_domains"]
        sc = 1 if rd < b["weak"] else (3 if rd < b["ok"] else (4 if rd < b["strong"] else 5))
        out["authority"] = (sc, f"引用域≈{rd}，总访问{me.get('total_visits'):,}/月")
        ai = _ai_pct(me.get("ai_traffic_share_pct"))
        g = th["geo"]["ai_traffic_share_pct"]
        if ai is None:
            out["geo_traffic"] = (1, "AI引荐流量≈0%（或字段异常）")
        else:
            sc = 1 if ai < g["none"] else (2 if ai < g["emerging"] else (4 if ai < g["established"] else 5))
            out["geo_traffic"] = (sc, f"AI引荐流量占比 {ai}%")
    return out


SCORE_ORDER = ["technical", "onpage", "indexation", "rankings", "keyword_gap", "content", "structure", "schema", "geo_ready", "authority", "geo_traffic"]
LABEL = {"technical": "技术体检", "onpage": "on-page", "indexation": "收录覆盖", "rankings": "关键词排名",
         "keyword_gap": "竞品缺口", "content": "内容质量", "structure": "站内结构", "schema": "结构化数据",
         "geo_ready": "GEO就绪度", "authority": "权重/外链", "geo_traffic": "GEO·AI流量"}


def build_md(state, th, domain):
    so = state.get("stage_outputs", {})
    g = grade(state, th, target=domain)
    w = th["scoring_weights"]
    wmap = {"technical": "technical", "onpage": "onpage", "indexation": "indexation", "rankings": "rankings",
            "keyword_gap": "keyword_gap", "content": "content", "structure": "structure", "schema": "schema",
            "geo_ready": "geo_ready", "authority": "authority", "geo": "geo_traffic"}
    num = den = 0
    for wk, gk in wmap.items():
        if gk in g:
            num += g[gk][0] * w.get(wk, 1.0); den += w.get(wk, 1.0)
    total = round(num / den, 2) if den else None
    # 是否"免费模式"(无付费维度)——决定总分怎么命名,避免误导
    free_only = ("ranked_keywords" not in so.get("stage_2", {})) and ("keyword_gap" not in so.get("stage_3", {})) and (not so.get("shared", {}).get("similarweb"))
    if free_only:
        metric = "技术·内容·GEO 就绪度（免费版）"
        band = "🟢 基础就绪" if total and total >= th["verdict_bands"]["healthy"] else ("🟡 基础待完善" if total and total >= th["verdict_bands"]["needs_work"] else "🔴 基础薄弱")
    else:
        metric = "SEO/GEO 综合评分"
        band = "🟢 健康" if total and total >= th["verdict_bands"]["healthy"] else ("🟡 待改进" if total and total >= th["verdict_bands"]["needs_work"] else "🔴 急需整改")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    L = [f"# SEO / GEO 诊断报告：{domain}", "",
         f"> 诊断日期：{now}",
         f"> **{metric}：{total if total is not None else 'N/A'} / 5 → {band}**"]
    if free_only:
        L += ["> ", "> ⚠️ **这个分只衡量「网站基础做没做对」(技术/内容/结构/GEO就绪)。它【不】代表你的 SEO 有没有效果——你实际排第几名、有没有自然流量、竞品比你强多少，这份免费版都没测(需连接付费数据)。基础全绿 ≠ 有人能搜到你。真正决定生意的那几项见下方「🔒 免费版看不到的」。**"]
    L += ["", "## 维度评分卡（仅免费可测维度）" if free_only else "## 维度评分卡", "", "| 维度 | 评分 | 定调 |", "|---|---|---|"]
    for k in SCORE_ORDER:
        if k in g:
            sc, note = g[k]; L.append(f"| {LABEL[k]} | {score_emoji(sc)} {sc}/5 | {note} |")
    # 🔒 锁定维度（缺对应付费数据时，作为"连接后可见"的预览条目放进评分卡）
    LOCKED = [
        ("rankings", "关键词排名 + 临门一脚词", "DataForSEO / GSC", "你的词分别排第几名、哪些是 11-20 名「优化一把就上首页」的快赢词"),
        ("keyword_gap", "竞品关键词缺口", "DataForSEO", "对手排到、你没排到的高价值词 = 现成的内容选题清单"),
        ("similarweb", "流量·渠道·AI引荐", "SimilarWeb", "真实月访问量、各渠道占比、ChatGPT/Perplexity 等 AI 带来多少流量"),
        ("gsc", "GSC 一手数据", "Google Search Console（免费授权）", "谷歌后台真实曝光/点击/名次 + 高曝光低点击的快赢词"),
    ]
    present = {"rankings": "rankings" in g, "keyword_gap": "keyword_gap" in g,
              "similarweb": bool(so.get("shared", {}).get("similarweb")), "gsc": "gsc" in so.get("stage_2", {})}
    for key, lab, api, preview in LOCKED:
        if not present.get(key):
            L.append(f"| {lab} | 🔒LOCKED:{api} | {preview} |")
    L.append("")

    s1 = so.get("stage_1", {}).get("onpage_tech")
    if s1:
        L += ["## 1. 技术体检",
              f"- robots.txt HTTP `{s1.get('robots_http')}` · sitemap.xml HTTP `{s1.get('sitemap_http')}` · robots 声明 sitemap：{s1.get('robots_declares_sitemap')} 处", ""]
        idx = so.get("stage_idx", {}).get("indexation")
        if idx:
            L.append(f"- 收录覆盖：sitemap {idx.get('sitemap_urls')} 页 / 谷歌约收录 {idx.get('google_indexed_est')} → 收录率 **{idx.get('indexed_ratio')}**")
            L.append("  - ℹ️ 收录数为 `site:` 粗略估计(误差大)；**>1 很正常**：谷歌会收录 sitemap 没列的标签/分页/参数页。比率 >1.5 才需警惕索引膨胀(收了一堆垃圾 URL)，<0.6 则是大量页面没被收录。")
        L += ["", "| 页面 | title字符 | h1 | 内链 | 字数 | load(ms) | 问题 |", "|---|---|---|---|---|---|---|"]
        for p in s1.get("pages", []):
            L.append(f"| {str(p.get('url',''))[:46]} | {p.get('title_len')} | {str(p.get('h1'))[:18]} | {p.get('internal_links')} | {p.get('word_count')} | {p.get('load_ms')} | {', '.join(p.get('issues') or []) or '—'} |")
        L.append("")
        # Stage4 on-page 独立成节
        L += ["## 2. on-page 诊断", "",
              "针对每个关键页的 title / meta / H1 / 内链 / 内容深度（数据同上表，这里给判断）："]
        for p in s1.get("pages", []):
            probs = []
            tl = p.get("title_len", 0)
            if not p.get("title"): probs.append("缺 title")
            elif tl > 60: probs.append(f"title 过长({tl})")
            elif tl < 30: probs.append(f"title 偏短({tl})")
            if not p.get("h1"): probs.append("缺 H1")
            if (p.get("word_count") or 0) < th["technical"]["min_word_count_product"]: probs.append("内容偏薄")
            if (p.get("internal_links") or 0) < th["technical"]["min_internal_links"]: probs.append("内链过少")
            L.append(f"- `{str(p.get('url',''))[:50]}`：{('、'.join(probs)) if probs else '✅ 基本健康'}")
        L.append("")

    cq = so.get("stage_analysis", {}).get("content_quality")
    stc = so.get("stage_analysis", {}).get("internal_structure")
    if cq or stc:
        L += ["## 3. 内容质量 + 站内结构"]
        if cq:
            L.append(f"- 内容质量(抽样{cq.get('sampled')}页)：均 {cq.get('avg_word_count')} 字；薄内容页 {cq.get('thin_count')}；重复 title {cq.get('duplicate_titles') or '无'}")
            if cq.get("thin_pages"): L.append(f"  - 薄内容页：{', '.join(x[:48] for x in cq['thin_pages'][:5])}")
        if stc:
            L.append(f"- 站内结构(抽样)：均内链 {stc.get('avg_internal_links')}；低内链页 {len(stc.get('low_internal_link_pages') or [])}（{stc.get('note')}）")
        L.append("")

    sch = so.get("stage_schema", {}).get("schema_hreflang")
    if sch:
        L += ["## 4. 结构化数据（Schema）+ 国际化（hreflang）",
              f"- 全站检到 Schema 类型：**{sch.get('all_schema_types') or '⚠️ 未检到（可能 JS 注入，需浏览器/Rich Results Test 复核）'}**",
              f"- hreflang（多语言/多国）：{'✅ 有' if sch.get('has_hreflang') else '⚠️ 无（若投多国市场建议加）'}", ""]
        key = {"Product", "FAQPage", "Organization", "BreadcrumbList", "Review"}
        miss = sorted(key - set(sch.get("all_schema_types") or []))
        if miss: L.append(f"- 💡 常见关键 schema 缺失：{miss}")
        L.append("")

    geo = so.get("stage_geo", {}).get("determ")
    if geo:
        llms = geo.get("llms_txt") or {}; bot = geo.get("ai_bot_access") or {}; ext = geo.get("extractability") or {}
        L += ["## 5. GEO 就绪度（AI 答案引擎能否抓取/理解/引用你）",
              f"- **llms.txt**：{'✅ 有' if llms.get('exists') else '⚠️ 无'}（AI 友好导航文件，有=加分；可一键生成）" + (f"，llms-full.txt {'有' if llms.get('has_full') else '无'}" if llms.get('exists') else ""),
              f"- **AI 引用爬虫可访问性**：检查 {bot.get('checked',0)} 个引用爬虫(GPTBot/ClaudeBot/PerplexityBot…)，被 robots 拦 **{bot.get('blocked_count',0)}** 个" + (f" ⚠️ {bot.get('blocked')}" if bot.get('blocked') else "（全放行✅）"),
              f"- **内容可抽取性 Citability**（抽样均）：**{ext.get('avg_citability',0)}/100**（RAG 友好分段 + 问答式标题 + 统计/来源密度）", ""]
        if ext.get("pages"):
            L += ["| 页面 | Citability | 好chunk | 问句标题 | 统计 | 外链引用 |", "|---|---|---|---|---|---|"]
            for p in ext["pages"][:6]:
                L.append(f"| {str(p.get('url',''))[:42]} | {p.get('citability')} | {p.get('good_chunks')} | {p.get('qa_headings')} | {p.get('stats')} | {p.get('ext_citations')} |")
            L.append("")

    s2 = so.get("stage_2", {}).get("ranked_keywords"); gsc = so.get("stage_2", {}).get("gsc")
    if s2:
        L += ["## 6. 关键词排名足迹",
              f"- 排名词总数 **{s2.get('total_count')}**，首页(≤10) **{s2.get('page1_count')}**，临门一脚(11-20) **{s2.get('striking_distance_count')}**", "",
              "**🎯 临门一脚词（11-20名，最高 ROI）：**", "", "| 名次 | 月搜索 | 关键词 |", "|---|---|---|"]
        for r in (s2.get("striking_distance") or [])[:15]:
            L.append(f"| {r.get('position')} | {r.get('volume')} | {r.get('keyword')} |")
        L.append("")
    if gsc:
        L += ["### GSC 一手数据（最准）",
              f"- 近{gsc.get('period_days')}天：点击 **{gsc.get('total_clicks'):.0f}** / 曝光 **{gsc.get('total_impressions'):.0f}**", ""]
        if gsc.get("ctr_opportunities"):
            L += ["**CTR 机会（高曝光、进前20、点击率低 → 改 title/meta 就能涨）：**", "", "| 名次 | 曝光 | CTR% | query |", "|---|---|---|---|"]
            for r in gsc["ctr_opportunities"][:10]:
                L.append(f"| {r.get('position')} | {r.get('impressions')} | {r.get('ctr')} | {r.get('query')} |")
            L.append("")
        if gsc.get("cannibalization"):
            L += ["**关键词蚕食（同一 query 多个页面在抢，建议合并/区分）：**", "", "| query | 竞争页面数 |", "|---|---|"]
            for c in gsc["cannibalization"][:8]:
                L.append(f"| {c.get('query')} | {len(c.get('pages') or [])} |")
            L.append("")

    s3 = so.get("stage_3", {}).get("keyword_gap")
    if s3:
        L += ["## 7. 竞品关键词缺口（相关性过滤后 = 内容路线图）",
              f"- 对比竞品：{', '.join(s3.get('competitors', []))}；原始 {s3.get('unique_gap_count')} → **对路 {s3.get('on_niche_count')}** 词"]
        warns = [c for c, i in (s3.get("per_competitor") or {}).items() if i.get("off_niche_warning")]
        if warns:
            L.append(f"- ⚠️ 竞品可能选偏（对路率<30%）：{', '.join(warns)} —— 建议换更同口径竞品重跑")
        L += ["", "**✅ 对路缺口 TOP（脚本粗筛+排序；score2 行需 Claude/人工再扫离题词）：**", "",
              "| 月搜索 | 缺口关键词 | 相关分 | 来自竞品 |", "|---|---|---|---|"]
        for r in (s3.get("on_niche_gap") or [])[:25]:
            L.append(f"| {r.get('volume')} | {r.get('keyword')} | {r.get('score')} | {'+'.join(r.get('from') or [])} |")
        L += ["", f"> 上表只列了过滤后「对路」的词。竞品总共有 {s3.get('unique_gap_count')} 个你没覆盖的词，其余多为跨品类/离题词，已为你略去（完整清单已留存，可随时复核）。", ""]

    sw = so.get("shared", {}).get("similarweb", {}).get("sites", [])
    if sw:
        L += ["## 8. 流量 / 权重 / 外链 + AI 引荐（SimilarWeb）", "",
              "| 域名 | 总访问/月 | 引用域 | 渠道 直/搜/社/推/邮 | AI流量% |", "|---|---|---|---|---|"]
        for s in sw:
            c = s.get("channels", {})
            ai = _ai_pct(s.get("ai_traffic_share_pct"))
            ai_disp = f"{ai}" if ai is not None else f"{s.get('ai_traffic_share_pct')}⚠️异常"
            L.append(f"| {s.get('domain')} | {s.get('total_visits'):,.0f} | {s.get('referring_domains') or '-'} | {c.get('direct')}/{c.get('search')}/{c.get('social')}/{c.get('referral')}/{c.get('mail')} | {ai_disp} |")
        L += ["", "> AI流量% 来自 SimilarWeb 实验字段，>20 标⚠️异常不可信；本站若为 0 即真实无 AI 引荐流量。", ""]

    cite = so.get("stage_6", {}).get("ai_citation")
    if cite:
        L += ["### AI 引用测试", "| query | 提到本站 | AI 引用了谁 |", "|---|---|---|"]
        for r in cite.get("results", []):
            L.append(f"| {r.get('query')} | {'✅' if r.get('mentioned') else '❌'} | {r.get('cited','')} |")
        L.append("")

    L += ["## 优先级整改路线图", "",
          "> 按 ROI：先收割已有（临门一脚 + on-page/CTR 快修），再补内容（对路缺口），最后做 GEO。", "",
          "### 第一阶段 · 快赢（1-2 周）",
          "- [ ] 修 on-page：缺 H1、title 过长/过短、缺 meta description、薄内容（见技术体检 / on-page 表）",
          "- [ ] 优化临门一脚词页面（加内链/补内容/改 title 命中词）→ 抢首页"]
    if gsc and gsc.get("ctr_opportunities"):
        L.append("- [ ] 改高曝光低 CTR 页的 title/meta（见 CTR 机会表）→ 点击立涨")
    if gsc and gsc.get("cannibalization"):
        L.append("- [ ] 处理关键词蚕食：同 query 多页合并或明确区分主推页")
    if idx and (idx.get("indexed_ratio") or 1) < 0.6:
        L.append("- [ ] 收录率偏低：查未收录页的 robots/canonical/内链，重新提交 sitemap")
    L += ["", "### 第二阶段 · 内容飞轮",
          "- [ ] 按对路缺口词排选题产出内容；补薄内容页",
          "- [ ] 建/补 schema（Product/FAQPage/Organization/BreadcrumbList）" + ("；多国市场加 hreflang" if sch and not sch.get("has_hreflang") else ""),
          "- [ ] 优化站内结构：给低内链页加内链，降低关键页点击深度", "",
          "### 第三阶段 · GEO / AI 搜索",
          "- [ ] 内容改问答可抽取式（H2 问题 + 直接答案 + 对比表）",
          "- [ ] 强化实体/权威信号（关于页/作者/评论 schema）",
          "- [ ] 定期跑 AI 引用测试看是否被 ChatGPT/Perplexity 提及"]
    if cite is None:
        L.append("- [ ] ⚠️ 本次未跑 AI 引用测试，建议补跑（见 SKILL Stage6）")
    # 🔒 免费版看不到、但真正决定 SEO 成败的维度（治"高分误导"+建立付费意识）
    locked = []
    if "ranked_keywords" not in so.get("stage_2", {}):
        locked.append(("你到底排第几名 / 有没有被搜到", "关键词排名 footprint", "DataForSEO"))
    if "keyword_gap" not in so.get("stage_3", {}):
        locked.append(("对手靠哪些关键词在赢你（=你的内容选题清单）", "竞品关键词缺口", "DataForSEO"))
    if not so.get("shared", {}).get("similarweb"):
        locked.append(("你真实有多少流量、从哪来、AI 答案里有没有你", "流量/渠道/AI引荐", "SimilarWeb"))
    gsc_in = "gsc" in so.get("stage_2", {})
    if not gsc_in:
        locked.append(("谷歌后台真实的曝光/点击/名次 + 高曝光低点击的快赢词", "GSC 一手数据", "Google Search Console（免费，需授权）"))
    if locked:
        if free_only:
            L += ["## 🔒 这份免费版【没测】——而这几项才真正决定你的 SEO 成败",
                  "上面的就绪度分只说明「网站基础做对了」。但**有没有人能搜到你、对手凭什么赢你、AI 会不会提到你**——这些免费版看不到，恰恰是 SEO 的胜负手：", ""]
        else:
            L += ["## 🔒 还差这几项一手数据（连接后更完整）",
                  "这份诊断已覆盖**排名 / 竞品缺口 / 流量 / AI 可见度**。下面这几项还没测——不是免费版限制，而是缺对应数据源的授权：", ""]
        L += ["| 你最该知道的 | 对应维度 | 数据来源 |", "|---|---|---|"]
        for why, dim, src in locked:
            L.append(f"| {why} | {dim} | {src} |")
        if free_only:
            L += ["", "**解锁这些维度，两种方式：**",
                  "1. 自己接入对应 API 的 key（DataForSEO / SimilarWeb / GSC）重跑本 skill。",
                  "2. **更省事——加【AI与鱼】微信，领取一次免费完整版测试额度**（用我的 API 帮你把上面这些跑出来）。", ""]
        else:
            L += ["", "**补全方式：** 上面这几项多为 **GSC 一手数据**——它是你自己的谷歌后台，需你授权后用本 skill 的 `gsc_pull` 拉取（免费，仅对你验证过的站有效）。", ""]

    # CTA（引流私域 + 产品）——正文只留一句桥接，详细卖点 + 二维码全在下方卡片，避免上下重复
    cta_lead = ("这份审计大概率告诉你：**排名靠后、关键词缺口一堆、内容不够**。" if free_only
                else "这份诊断已经**实测**摆出你的家底：**排名、临门一脚词、竞品缺口、流量、AI 可见度**都明明白白在上面了。")
    L += ["## 🚀 光知道问题没用——关键是「持续产出能排名的内容」",
          cta_lead + "—— 但**知道问题 ≠ 解决问题**，难的是后面那步：把能命中关键词的内容**持续产出来**。怎么做到不靠毅力？看下面 👇", "",
          "<!--CTA-QR-->", ""]

    L += ["## 口径与不确定性",
          "- 有 GSC 时以 GSC 一手数据为准；DataforSEO/SimilarWeb 为第三方估算（小站尤其偏差大）。",
          "- 缺口已相关性过滤 + 建议 Claude/人工复核离题词。",
          "- 内容质量/站内结构为**抽样页**信号；全站孤儿页/点击深度需深度爬虫（可选）。",
          "- Schema 抓静态 HTML，JS 注入的需浏览器复核；CWV 为 lab 近似。",
          "- 引用域是外链代理（DataforSEO backlinks 未开通时）；AI流量%为实验字段。"]
    return "\n".join(L), total, band


def _inline(s):
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2" target="_blank">\1</a>', s)
    return s


def _chip(cell):
    cls = "g" if "🟢" in cell else ("y" if "🟡" in cell else ("r" if "🔴" in cell else ""))
    return f'<td class="{cls}">{_inline(cell)}</td>' if cls else f"<td>{_inline(cell)}</td>"


def _slug(t):
    return "s-" + re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def _cta_card(free_only=False):
    """品牌 CTA 卡片（内嵌微信二维码 base64，HTML 自包含可分发）。"""
    qr = SK / "assets" / "wechat-qr.jpeg"
    img = ""
    if qr.exists():
        b64 = base64.b64encode(qr.read_bytes()).decode()
        img = f'<img class="qr" src="data:image/jpeg;base64,{b64}" alt="微信二维码 AI与鱼">'
    if free_only:
        ask = '加我，即可：<strong>① 领一次免费完整版测试额度</strong>（解锁上面🔒的排名/竞品/流量维度）；<strong>② 获取自动化教程与答疑</strong>。'
    else:
        ask = '加我，即可：<strong>① 获取「自动化做关键词调研 → AI 写博客 → 一键发布」教程与答疑</strong>；<strong>② 让我帮你把诊断里挖出的内容缺口落地成文章</strong>。'
    return f"""<div class="cta">
<div class="cta-txt"><div class="cta-brand">🐟 AI与鱼 ·「SEO/GEO 自动化工作流教程」</div>
<p>找到问题只是第一步。补法只有一个——<strong>持续产出能命中关键词的优质内容</strong>。但手动做关键词调研、一篇篇写博客、再发布，太慢也坚持不下来。</p>
<p>这套教程教你自动化：<strong>① 批量调研关键词 → ② AI 起草博客 → ③ 一键发布</strong>，把"靠内容把 SEO 做上去"变成可持续的流水线。</p>
<p>👉 微信扫码，或搜 <code>Aiyuyu_2025</code>（备注 <strong>SEO诊断</strong>）{ask}</p></div>
<div class="cta-qrwrap">{img}<div class="cta-qrcap">微信扫码 · AI与鱼</div></div></div>"""


def _ring(score):
    import math
    s = score if isinstance(score, (int, float)) else 0
    color = "#16a34a" if s >= 4 else ("#ca8a04" if s >= 3 else "#dc2626")
    r = 54; circ = 2 * math.pi * r; dash = max(0, min(1, s / 5)) * circ
    return f"""<svg viewBox="0 0 120 120" class="ring">
<circle cx="60" cy="60" r="54" stroke="#e5e7eb" stroke-width="12" fill="none"/>
<circle cx="60" cy="60" r="54" stroke="{color}" stroke-width="12" fill="none" stroke-linecap="round"
 stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 60 60)"/>
<text x="60" y="56" text-anchor="middle" class="ring-n">{s}</text>
<text x="60" y="78" text-anchor="middle" class="ring-d">/ 5</text></svg>"""


def _hero(quotes):
    score_line = next((q for q in quotes if "/ 5" in q or "/5" in q), "")
    m = re.search(r"([\d.]+)\s*/\s*5", score_line)
    score = float(m.group(1)) if m else 0
    band = "🟢" if "🟢" in score_line else ("🟡" if "🟡" in score_line else ("🔴" if "🔴" in score_line else ""))
    metric = re.sub(r"[*]+", "", score_line.split("：")[0]).strip() if "：" in score_line else "评分"
    bandtxt = score_line.split("→")[-1].replace("*", "").strip() if "→" in score_line else ""
    date = next((q for q in quotes if q.startswith("诊断日期")), "")
    disc = next((q for q in quotes if "⚠️" in q), "")
    cls = "g" if score >= 4 else ("y" if score >= 3 else "r")
    disc_html = f'<div class="hero-warn">{_inline(disc)}</div>' if disc else ""
    return f"""<div class="hero {cls}">
<div class="hero-ring">{_ring(score)}</div>
<div class="hero-txt"><div class="hero-metric">{_inline(metric)}</div>
<div class="hero-band">{band} {_inline(bandtxt)}</div>
<div class="hero-date">{_inline(date)}</div>{disc_html}</div></div>"""


def _scorecard(rows):
    out = ['<div class="cards">']
    for r in rows[1:]:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        if len(cells) < 3: continue
        lab, sc_cell, note = cells[0], cells[1], cells[2]
        if sc_cell.startswith("🔒LOCKED:"):   # 锁定维度：虚化预览 + 需要哪个 API
            api = sc_cell.split(":", 1)[1]
            out.append(f'<div class="card locked"><div class="card-top"><span class="card-lab">🔒 {_inline(lab)}</span>'
                       f'<span class="card-sc lock">连接后可见</span></div>'
                       f'<div class="card-track"><div class="card-fill blur"></div></div>'
                       f'<div class="card-note"><span class="api-badge">需 {_inline(api)}</span> 连接后可见：{_inline(note)}</div></div>')
            continue
        m = re.search(r"([\d.]+)\s*/\s*5", sc_cell)
        sv = float(m.group(1)) if m else 0
        cls = "g" if sv >= 4 else ("y" if sv >= 3 else "r")
        out.append(f'<div class="card {cls}"><div class="card-top"><span class="card-lab">{_inline(lab)}</span>'
                   f'<span class="card-sc">{_inline(sc_cell)}</span></div>'
                   f'<div class="card-track"><div class="card-fill" style="width:{sv/5*100:.0f}%"></div></div>'
                   f'<div class="card-note">{_inline(note)}</div></div>')
    out.append("</div>")
    return "\n".join(out)


def md_to_html(md, domain):
    free_only = "这份免费版【没测】" in md
    lines = md.split("\n"); out = []; toc = []; i = 0; h2n = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("# ") and not ln.startswith("## "):
            out.append(f"<h1>{_inline(ln[2:])}</h1>")
            # 收集紧随其后的引用行 → Hero 卡
            q = []; j = i + 1
            while j < len(lines) and (lines[j].startswith(">") or lines[j].strip() == ""):
                if lines[j].startswith(">"): q.append(lines[j].lstrip(">").strip())
                elif q: break
                j += 1
            if q:
                out.append(_hero(q)); i = j - 1
        elif ln.startswith("## "):
            t = ln[3:]; h2n += 1; sid = f"sec{h2n}"
            toc.append((t, sid)); out.append(f'<h2 id="{sid}">{_inline(t)}</h2>')
        elif ln.startswith("### "): out.append(f"<h3>{_inline(ln[4:])}</h3>")
        elif ln.startswith("> "): out.append(f"<blockquote>{_inline(ln[2:])}</blockquote>")
        elif ln.startswith("|"):
            tbl = []
            while i < len(lines) and lines[i].startswith("|"): tbl.append(lines[i]); i += 1
            i -= 1
            rows = [r for r in tbl if not re.match(r"^\|[\s|:-]+\|?$", r)]
            hdr = [c.strip() for c in rows[0].strip().strip("|").split("|")] if rows else []
            if hdr[:2] == ["维度", "评分"]:   # 评分卡 → 渲染成可视化卡片条
                out.append(_scorecard(rows))
            else:
                out.append("<table>")
                for ri, r in enumerate(rows):
                    cells = [c.strip() for c in r.strip().strip("|").split("|")]
                    out.append("<tr>" + ("".join(f"<th>{_inline(c)}</th>" for c in cells) if ri == 0 else "".join(_chip(c) for c in cells)) + "</tr>")
                out.append("</table>")
        elif re.match(r"^- \[ \] ", ln):
            items = []
            while i < len(lines) and re.match(r"^- \[ \] ", lines[i]): items.append(lines[i][6:]); i += 1
            i -= 1
            out.append('<ul class="todo">' + "".join(f"<li>{_inline(t)}</li>" for t in items) + "</ul>")
        elif ln.startswith("  - "):
            out.append(f'<ul class="sub"><li>{_inline(ln[4:])}</li></ul>')
        elif ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- ") and not lines[i].startswith("- [ ] "): items.append(lines[i][2:]); i += 1
            i -= 1
            out.append("<ul>" + "".join(f"<li>{_inline(t)}</li>" for t in items) + "</ul>")
        elif ln.strip() == "<!--CTA-QR-->": out.append(_cta_card(free_only))
        elif ln.strip() == "": pass
        else: out.append(f"<p>{_inline(ln)}</p>")
        i += 1
    body = "\n".join(out)
    nav = "".join(f'<a href="#{sid}">{html.escape(t)}</a>' for t, sid in toc)
    css = """
:root{--g:#16a34a;--y:#d97706;--r:#dc2626;--bd:#e8ebf0;--mut:#64748b;--ink:#0f172a;--accent:#2563eb}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'PingFang SC','Microsoft YaHei',sans-serif;color:#1e293b;line-height:1.65;background:#f1f5f9}
.wrap{display:flex;align-items:flex-start}
nav{position:sticky;top:0;height:100vh;overflow:auto;width:236px;flex:0 0 236px;background:#0f172a;padding:22px 14px}
nav .tt{font-weight:700;font-size:11px;color:#64748b;margin:0 8px 12px;text-transform:uppercase;letter-spacing:.08em}
nav a{display:block;padding:7px 10px;color:#cbd5e1;text-decoration:none;font-size:12.5px;border-radius:7px;margin-bottom:2px;transition:.15s}
nav a:hover{background:#1e293b;color:#fff;transform:translateX(2px)}
main{flex:1;max-width:900px;padding:34px 44px;min-width:0}
h1{font-size:27px;font-weight:800;color:var(--ink);margin:0 0 4px}
h2{font-size:19px;font-weight:700;color:var(--ink);margin-top:40px;padding-bottom:8px;border-bottom:2px solid var(--bd);scroll-margin-top:16px}
h3{font-size:15px;margin-top:22px;color:#334155}
.sub{color:var(--mut)}
/* Hero */
.hero{display:flex;gap:26px;align-items:center;border-radius:16px;padding:26px 30px;margin:14px 0 8px;background:linear-gradient(135deg,#0f172a,#1e3a5f);color:#fff;box-shadow:0 10px 30px rgba(15,23,42,.18)}
.hero .ring{width:120px;height:120px;flex:0 0 120px}
.ring-n{font-size:34px;font-weight:800;fill:#fff}.ring-d{font-size:13px;fill:#94a3b8}
.hero-txt{flex:1}.hero-metric{font-size:14px;color:#cbd5e1;font-weight:600}
.hero-band{font-size:24px;font-weight:800;margin:2px 0 4px}
.hero-date{font-size:12px;color:#94a3b8}
.hero-warn{margin-top:12px;background:rgba(255,255,255,.08);border-left:4px solid #f59e0b;padding:10px 14px;border-radius:0 8px 8px 0;font-size:12.5px;color:#fde68a;line-height:1.55}
.hero-warn strong{color:#fff}
/* 评分卡片条 */
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(255px,1fr));gap:12px;margin:16px 0}
.card{background:#fff;border:1px solid var(--bd);border-radius:12px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.04);border-left:4px solid #cbd5e1}
.card.g{border-left-color:var(--g)}.card.y{border-left-color:var(--y)}.card.r{border-left-color:var(--r)}
.card-top{display:flex;justify-content:space-between;align-items:center}
.card-lab{font-weight:700;font-size:14px;color:var(--ink)}.card-sc{font-size:13px;font-weight:700}
.card.g .card-sc{color:var(--g)}.card.y .card-sc{color:var(--y)}.card.r .card-sc{color:var(--r)}
.card-track{height:7px;background:#eef2f7;border-radius:99px;margin:9px 0 8px;overflow:hidden}
.card-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#94a3b8,#475569)}
.card.g .card-fill{background:linear-gradient(90deg,#34d399,#16a34a)}.card.y .card-fill{background:linear-gradient(90deg,#fbbf24,#d97706)}.card.r .card-fill{background:linear-gradient(90deg,#f87171,#dc2626)}
.card-note{font-size:11.5px;color:var(--mut);line-height:1.5}
.card.locked{border:1px dashed #c4cdda;border-left:4px solid #94a3b8;background:repeating-linear-gradient(135deg,#fff,#fff 8px,#f7f9fc 8px,#f7f9fc 16px)}
.card.locked .card-lab{color:#64748b}.card-sc.lock{font-size:11px;color:#64748b;background:#eef2f7;padding:2px 8px;border-radius:99px}
.card-fill.blur{width:62%;background:linear-gradient(90deg,#cbd5e1,#94a3b8);filter:blur(3px);opacity:.7}
.api-badge{display:inline-block;background:#0f172a;color:#fff;font-size:10px;font-weight:700;padding:2px 7px;border-radius:6px;margin-right:6px}
/* 表格 */
table{border-collapse:separate;border-spacing:0;width:100%;margin:14px 0;font-size:12.5px;background:#fff;border:1px solid var(--bd);border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.04)}
th,td{padding:9px 11px;text-align:left;vertical-align:top;border-bottom:1px solid var(--bd)}
th{background:#0f172a;color:#fff;font-weight:600;font-size:12px}tr:last-child td{border-bottom:none}
tbody tr:nth-child(even),tr:nth-child(even){background:#fafbfc}
td.g{color:var(--g);font-weight:700}td.y{color:var(--y);font-weight:700}td.r{color:var(--r);font-weight:700}
blockquote{background:#eff6ff;border-left:4px solid var(--accent);margin:12px 0;padding:10px 16px;color:#1e3a5f;font-size:13px;border-radius:0 8px 8px 0}
code{background:#eef2f7;padding:1px 6px;border-radius:5px;font-size:12px;color:#0f172a}
ul{padding-left:22px}ul.sub{margin-top:-8px;color:var(--mut);font-size:13px}ul.todo{list-style:none;padding-left:2px}
ul.todo li{padding:6px 0 6px 30px;position:relative}ul.todo li:before{content:'☐';position:absolute;left:0;font-size:18px;color:var(--accent)}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}strong{color:var(--ink)}
.foot{margin-top:44px;color:var(--mut);font-size:12px;border-top:1px solid var(--bd);padding-top:14px}
/* CTA */
.cta{display:flex;gap:24px;align-items:center;background:linear-gradient(135deg,#7c3aed,#2563eb);color:#fff;border-radius:16px;padding:26px 28px;margin:20px 0;box-shadow:0 10px 30px rgba(37,99,235,.25)}
.cta-txt{flex:1}.cta-brand{font-size:19px;font-weight:800;margin-bottom:8px;color:#fff}
.cta p{margin:7px 0;font-size:13px;color:#eef2ff}.cta code{background:rgba(255,255,255,.22);color:#fff}.cta strong{color:#fff}
.cta-qrwrap{flex:0 0 150px;text-align:center}
.cta .qr{width:138px;height:138px;border-radius:10px;background:#fff;padding:7px;display:block}
.cta-qrcap{font-size:11px;color:#dbeafe;margin-top:6px}
@media(max-width:560px){.cta,.hero{flex-direction:column;text-align:center}}
@media(max-width:760px){nav{display:none}main{padding:20px}}
"""
    return f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SEO/GEO 诊断 - {html.escape(domain)}</title><style>{css}</style></head>
<body><div class="wrap">
<nav><div class="tt">目录</div>{nav}</nav>
<main>{body}<div class="foot">由【AI与鱼】SEO/GEO 诊断 Skill 生成 · 路线图为可勾选清单（☐）· 微信 Aiyuyu_2025</div></main>
</div></body></html>"""


def main():
    if len(sys.argv) < 2:
        print("Usage: stage7_generate_report.py <session> [--output=基名] [--domain=x] [--format=both|md|html]", file=sys.stderr); sys.exit(1)
    sid = sys.argv[1]; out_path = None; domain = None; fmt = "both"
    for a in sys.argv[2:]:
        if a.startswith("--output="): out_path = a.split("=", 1)[1]
        elif a.startswith("--domain="): domain = a.split("=", 1)[1]
        elif a.startswith("--format="): fmt = a.split("=", 1)[1]
    state = state_helpers.get_state(sid)
    if not state: print("❌ 找不到 session", file=sys.stderr); sys.exit(1)
    state.setdefault("session_id", sid)
    th = load_thresholds()
    domain = domain or state.get("keyword") or "(domain)"
    md, total, band = build_md(state, th, domain)
    if not out_path:
        print(md); return
    base = re.sub(r"\.(md|html)$", "", out_path); written = []
    if fmt in ("md", "both"):
        Path(base + ".md").parent.mkdir(parents=True, exist_ok=True); Path(base + ".md").write_text(md); written.append(base + ".md")
    if fmt in ("html", "both"):
        Path(base + ".html").parent.mkdir(parents=True, exist_ok=True); Path(base + ".html").write_text(md_to_html(md, domain)); written.append(base + ".html")
    print(f"✅ 报告已写入（总分 {total} {band}）：")
    for p in written: print(f"   {p}")


if __name__ == "__main__":
    main()
