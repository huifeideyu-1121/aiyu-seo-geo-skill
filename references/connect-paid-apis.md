# 连接付费数据源（解锁排名/竞品/流量/AI可见度）

> ⚠️ **费用提示**：下面这些是**第三方付费 API**，连接后跑诊断会产生少量费用（一次完整诊断约 **$0.25–0.40**，多为 SimilarWeb 那一项）。都按量付费/有免费额度，不会自动续费大额，但请知悉。
> 不想花钱也完全没问题——免费层(技术/on-page/收录/内容/结构/schema/GEO就绪度)照样给你完整诊断。

> 🔑 **GSC ≠ 付费数据的替代品（互补,别混）**：GSC 免费、但**只能用于你自己验证过的站**,只让「排名/CTR/收录」更准(一手)。它**看不到**竞品缺口、你还没排名的选词、真实流量/渠道、AI 引荐——这些**仍然只能靠 DataForSEO/SimilarWeb**。所以：自己的站 = GSC + 付费源都接;别人的站 = 只能付费源。下面 #1~#3 是付费第三方,#4 GSC 是免费一手,各司其职。

凭据统一填到 **`~/.claude/settings.json`** 的 `env` 字段，填完**重启 Claude Code** 生效：
```json
{ "env": {
  "DATAFORSEO_LOGIN": "你的登录名",
  "DATAFORSEO_PASSWORD": "你的密码",
  "APIFY_TOKEN": "你的token",
  "SERPAPI_KEY": "你的key"
}}
```

按 Claude 给用户引导时**一次只引导他要连的那个**，不要一股脑全甩。

---

## 1. DataForSEO —— 解锁「关键词排名 + 临门一脚词 + 竞品关键词缺口」（最推荐先连）
- **解锁什么**：你现在排到的所有词+名次、11-20名的快赢词、竞品排到你没排到的内容选题。
- **费用**：按量，约 $0.01/次调用；注册送试用额度（约 $1，够跑 ~10 次）。
- **申请步骤**：
  1. 打开 https://dataforseo.com → 注册账号（邮箱即可）。
  2. 登录后进 Dashboard，找 **API Access / API Settings**。
  3. 复制你的 **API login** 和 **API password**（不是登录网站的密码，是 API 专用的那对）。
  4. 填进 settings.json 的 `DATAFORSEO_LOGIN` / `DATAFORSEO_PASSWORD`。
- **验证**：重启后跑 `bash scripts/preflight.sh`，看到 DataForSEO ✅ 即成功。

## 2. Apify（SimilarWeb）—— 解锁「真实流量 / 渠道占比 / AI 引荐流量」
- **解锁什么**：整站真实月访问、直接/搜索/社交/邮件渠道占比、ChatGPT/Perplexity 等 AI 带来多少流量、引用域(外链代理)。
- **费用**：约 $0.15/次(SimilarWeb 抓取)；Apify 免费版每月送 ~$5 额度，够跑几十次。
- **申请步骤**：
  1. 打开 https://apify.com → 注册（可用 Google 登录）。
  2. 进 **Settings → Integrations / API tokens**。
  3. 复制 **Personal API token**。
  4. 填进 settings.json 的 `APIFY_TOKEN`。
- **验证**：重启后 preflight 看到 Apify ✅。

## 3. SerpApi（可选）—— 让「收录覆盖」更准（谷歌实际收录数）
- **费用**：免费版 100 次/月，够用。
- **步骤**：https://serpapi.com 注册 → Dashboard 复制 **API Key** → 填 `SERPAPI_KEY`。

## 4. Google Search Console（免费，但只适用于「你自己拥有/已验证的网站」）
- **解锁什么**：谷歌后台**一手**曝光/点击/真实名次 + 高曝光低点击的快赢词 + 关键词蚕食。比第三方估算准得多。
- **费用**：免费。但需要你是该站在 GSC 里的验证所有者。
- **步骤(二选一)**：
  - **ADC(简单)**：终端跑 `gcloud auth application-default login --scopes='https://www.googleapis.com/auth/webmasters.readonly'`，用对该 property 有权限的 Google 账号登录。
  - **Service Account**：建服务账号 JSON，设环境变量 `GOOGLE_APPLICATION_CREDENTIALS` 指向它，并在 GSC 后台把该 SA 邮箱加为 property 用户。
- **验证**：`python3 scripts/gsc_pull.py <session> sc-domain:你的域名`，能拉到数据即成功。

---

### 引导话术要点（给 Claude）
- 先问用户：**这是你自己的网站吗?** 是 → 强烈建议连免费的 GSC(最准)；不是(在审别人的站)→ 只能用 DataForSEO/Apify 第三方。
- 永远先报**费用预期**(一次约 $0.25-0.40)再让用户决定。
- 用户填完 key 必须**重启 Claude Code**，然后重跑 preflight 确认 ✅，再跑付费 Stage。
