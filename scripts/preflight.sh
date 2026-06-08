#!/usr/bin/env bash
# SEO/GEO 诊断 — 环境预检
# 检查各数据源可用性，决定能跑哪些 Stage、哪些要降级。
# 用法：bash preflight.sh

set +e
SETTINGS="$HOME/.claude/settings.json"
getenv() { python3 -c "import json,sys; print(json.load(open('$SETTINGS')).get('env',{}).get('$1','') or '')" 2>/dev/null; }

echo "🔍 SEO/GEO 诊断 — 环境预检"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

DFS_L=$(getenv DATAFORSEO_LOGIN); DFS_P=$(getenv DATAFORSEO_PASSWORD); APIFY=$(getenv APIFY_TOKEN)
[ -n "$DFS_L" ] && [ -n "$DFS_P" ] && echo "✅ DataforSEO：已配置（排名词/竞品缺口/on-page 技术体检）" || echo "❌ DataforSEO：缺（Stage1/2/3 主数据源，强烈建议配）"
[ -n "$APIFY" ] && echo "✅ Apify：已配置（SimilarWeb 全渠道+AI流量+引用域）" || echo "❌ Apify：缺（Stage5/6 流量与 GEO 降级）"

# DataforSEO backlinks 是否开通（独立订阅）
if [ -n "$DFS_L" ]; then
  BL=$(curl -s --max-time 30 -u "$DFS_L:$DFS_P" -X POST "https://api.dataforseo.com/v3/backlinks/summary/live" -H "Content-Type: application/json" -d '[{"target":"example.com"}]' | python3 -c "import json,sys;print(json.load(sys.stdin)['tasks'][0].get('status_message',''))" 2>/dev/null)
  case "$BL" in
    Ok.*) echo "✅ DataforSEO backlinks：已开通（外链用一手数据）";;
    *) echo "⚠️ DataforSEO backlinks：未开通 → Stage5 回退 SimilarWeb 引用域代理（免费，不影响诊断）";;
  esac
fi

# GSC（可选，一手数据）：ADC 或 service account
GSC=$(python3 - <<'PY' 2>/dev/null
try:
    import google.auth
    creds,_=google.auth.default(scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    print("ok")
except Exception:
    print("no")
PY
)
[ "$GSC" = "ok" ] && echo "✅ GSC：检测到 Google 凭据（可拉一手曝光/点击/query/收录）" || echo "⏭ GSC：未检测到（可选；没有就用 DataforSEO 第三方估算。要接见 gsc_pull.py 顶部说明）"

# web-access（真浏览器，查 JS 注入 schema）
curl -s --max-time 4 "http://localhost:3456/" >/dev/null 2>&1 && echo "✅ web-access：浏览器在线（可渲染查 JS schema/meta）" || echo "⏭ web-access：未在线（schema 检查回退 Google Rich Results Test 手查）"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
# 缺付费 key 时：给出"免费层 vs 连接付费"的选择 + 费用提示（Claude 据此询问用户）
if [ -z "$DFS_L" ] || [ -z "$APIFY" ]; then
  echo "🟡 检测到未连接部分付费数据源。请让用户二选一："
  echo ""
  echo "  [A] 直接用【免费层】跑（推荐先体验）"
  echo "      → 零成本、零配置，给出：技术/on-page/收录/内容/结构/schema/GEO就绪度 共 7 维诊断"
  echo "      → 排名/竞品缺口/流量/AI引荐 这 4 项会标为 🔒（连接后可见）"
  echo ""
  echo "  [B] 连接【付费数据源】解锁完整版"
  echo "      ⚠️ 费用提示：第三方付费 API，按量计费，一次完整诊断约 \$0.25–0.40（多为 SimilarWeb）。"
  echo "         有免费试用额度，不会自动大额续费，但请知悉会产生费用。"
  echo "      → 选 B 时：先读 references/connect-paid-apis.md，一步步引导用户申请并填到 ~/.claude/settings.json，"
  echo "         填完重启 Claude Code 再重跑本预检确认 ✅。"
  echo ""
  echo ""
  echo "  ℹ️ 关于 GSC（和付费源互补，不是替代）："
  echo "     • GSC 免费、但【只能用于你自己验证过的站】，只让「排名/CTR/收录」更准。"
  echo "     • GSC 看不到：竞品缺口、你还没排名的选词、真实流量/渠道、AI 引荐 → 这些仍需 DataForSEO/SimilarWeb。"
  echo "     • 自己的站 → GSC + 付费源都接最全；别人的站 → 只能用付费源。"
else
  echo "✅ 付费数据源齐全，可跑完整版（排名/竞品/流量/AI）。"
fi
echo "可选增强：Google Search Console（一手数据，最准；自己的站强烈建议接）。没有也能用第三方源跑完整诊断。"
