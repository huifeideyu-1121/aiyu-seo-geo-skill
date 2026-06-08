#!/usr/bin/env python3
"""Stage1/2 可选增强 — Google Search Console 一手数据（曝光/点击/query/page/收录）。

【外部用户怎么接 GSC（三选一，任一可用）】
1. ADC（最简单）：在终端跑一次
     gcloud auth application-default login \
       --scopes='https://www.googleapis.com/auth/webmasters.readonly'
   且该 Google 账号在 GSC 里对目标 property 有读权限。
2. Service Account：把 SA 的 JSON 路径设到环境变量 GOOGLE_APPLICATION_CREDENTIALS，
   并在 GSC 后台把该 SA 邮箱加为 property 的用户。
3. 没有 GSC → 跳过本脚本，整套诊断回退用 DataforSEO 第三方估算（仍可完整跑）。

用法：
  python3 gsc_pull.py <session_id> <sc-domain:example.com 或 https://example.com/> [--days=28]

依赖：google-auth google-api-python-client（gcloud 环境通常已装）。
"""
import sys, json
from datetime import date, timedelta
from pathlib import Path

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def main():
    if len(sys.argv) < 3:
        print("Usage: gsc_pull.py <session_id> <gsc_property> [--days=28]", file=sys.stderr)
        sys.exit(1)
    sid, prop = sys.argv[1], sys.argv[2]
    days = 28
    for a in sys.argv[3:]:
        if a.startswith("--days="):
            days = int(a.split("=")[1])
    sk = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(sk / "scripts"))
    import state_helpers

    try:
        import google.auth, google.auth.transport.requests
        from googleapiclient.discovery import build
        creds, _ = google.auth.default(scopes=[SCOPE])
        if not creds.valid:
            creds.refresh(google.auth.transport.requests.Request())
        svc = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    except Exception as e:
        print(f"⏭ GSC 不可用（{type(e).__name__}）→ 跳过，整套诊断回退第三方源。接入方法见本脚本顶部。")
        state_helpers.record_api_call(sid, "stage_2", "gsc", "skipped", error=f"GSC 凭据不可用: {str(e)[:80]}")
        sys.exit(0)

    end = date.today() - timedelta(days=3)
    start = end - timedelta(days=days)

    def q(dims):
        return svc.searchanalytics().query(siteUrl=prop, body={
            "startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": 100,
        }).execute().get("rows", [])

    try:
        by_query = q(["query"])
        by_page = q(["page"])
    except Exception as e:
        print(f"❌ GSC 查询失败（property 权限？property 写法？）：{str(e)[:120]}")
        state_helpers.record_api_call(sid, "stage_2", "gsc", "failed", error=str(e)[:120])
        sys.exit(1)

    tot_c = sum(r["clicks"] for r in by_query)
    tot_i = sum(r["impressions"] for r in by_query)
    def fmt(rows, key):
        out = []
        for r in rows:
            out.append({key: r["clicks"] and r["keys"][0] or r["keys"][0], "clicks": r["clicks"],
                        "impressions": r["impressions"], "ctr": round(r["ctr"] * 100, 2),
                        "position": round(r["position"], 1)})
        return out

    # 蚕食：同一 query 有 2+ 页面拿到曝光（query×page）
    cannibal = []
    try:
        qp = svc.searchanalytics().query(siteUrl=prop, body={
            "startDate": str(start), "endDate": str(end), "dimensions": ["query", "page"], "rowLimit": 1000,
        }).execute().get("rows", [])
        byq = {}
        for r in qp:
            q, pg = r["keys"][0], r["keys"][1]
            byq.setdefault(q, []).append({"page": pg, "impressions": r["impressions"], "clicks": r["clicks"], "position": round(r["position"], 1)})
        for q, pgs in byq.items():
            if len(pgs) >= 2 and sum(p["impressions"] for p in pgs) >= 5:
                cannibal.append({"query": q, "pages": sorted(pgs, key=lambda x: -x["impressions"])[:4]})
        cannibal.sort(key=lambda c: -sum(p["impressions"] for p in c["pages"]))
        cannibal = cannibal[:15]
    except Exception:
        pass

    # CTR 机会：曝光高、名次进前20、但 CTR 偏低（改 title/meta 就能涨点击）
    ctr_opp = []
    for r in fmt(by_query, "query"):
        if r["impressions"] >= 20 and r["position"] <= 20 and r["ctr"] < 2.0:
            ctr_opp.append(r)
    ctr_opp.sort(key=lambda r: -r["impressions"]); ctr_opp = ctr_opp[:15]
    # striking distance：曝光有但排名 11-20，且点击低 → 最该优化
    strike = [r for r in fmt(by_query, "query") if 11 <= r["position"] <= 20]
    strike.sort(key=lambda r: -r["impressions"])
    data = {"property": prop, "period_days": days, "start": str(start), "end": str(end),
            "total_clicks": tot_c, "total_impressions": tot_i,
            "top_queries": fmt(by_query, "query")[:40], "top_pages": fmt(by_page, "page")[:30],
            "striking_distance_queries": strike[:25],
            "cannibalization": cannibal, "ctr_opportunities": ctr_opp}
    state_helpers.record_api_call(sid, "stage_2", "gsc", "success", data=data, cost_usd=0.0,
                                  cost_note="GSC 免费一手数据")
    print(f"✅ GSC {prop} 近{days}天：点击 {tot_c:.0f} / 曝光 {tot_i:.0f}")
    print(f"   临门一脚 query（曝光高、11-20名）{len(strike)} 个 ← 一手数据，最该先优化：")
    for r in strike[:8]:
        print(f"     pos {r['position']:>4}  曝光 {r['impressions']:<6} 点击 {r['clicks']:<4} {r['query'][:42]}")
    print(f"   蚕食(同 query 多页竞争) {len(cannibal)} 例 | CTR 机会(高曝光低点击) {len(ctr_opp)} 个")


if __name__ == "__main__":
    main()
