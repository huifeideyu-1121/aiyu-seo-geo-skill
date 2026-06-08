# 【AI与鱼】SEO / GEO 诊断 Skill

给任意网站做**从零开始的全面 SEO + GEO（生成式引擎 / AI 搜索可见度）诊断**，输出一份带**优先级整改路线图**的报告（Markdown + 自包含 HTML，可直接发客户）。

适用于 Claude Code 与 OpenAI Codex 的 Skill 体系（双端通用）：输入一个域名即可，从技术体检到 AI 可见度逐项实测，每个结论都带数据和来源。

## 两层能力

- **免费层（零 key，开箱即用）**：技术体检 / on-page / 收录覆盖 / 内容质量 / 站内结构 / 结构化数据（Schema + hreflang）/ **GEO 就绪度**（llms.txt + AI 爬虫可访问性 + 内容可抽取性）——纯 curl 自抓，**无需任何 API key**。
- **完整层（自带 key）**：关键词排名足迹 + 临门一脚词 / 竞品关键词缺口 / 真实流量·渠道 / AI 引荐流量——需连接 DataForSEO、SimilarWeb(Apify)、Google Search Console。

没有 key 也能跑出完整的免费层诊断；有 key 则自动解锁完整层。

## 安装（Claude Code / Codex 双端通用）

- **Claude Code**：放到 `~/.claude/skills/` 下。
- **Codex**：放到 `~/.agents/skills/`（或仓库内 `.agents/skills/`、`/etc/codex/skills/`）下。

两端都会按 `SKILL.md` 的 `description` 自动触发，也可显式调用。脚本路径**全部相对自身定位**——目录叫什么名字、装在哪个位置都能跑，诊断会话数据写在 skill 自己的 `state/` 下。

## 配置 key（可选，仅完整层需要）

**key 不在本仓库里。** 脚本统一从**环境变量**读取，按你用的工具注入：

- **Claude Code**：填到 `~/.claude/settings.json` 的 `env` 字段，重启 Claude Code 生效：
  ```jsonc
  { "env": {
    "DATAFORSEO_LOGIN": "...", "DATAFORSEO_PASSWORD": "...",
    "APIFY_TOKEN": "...", "SERPAPI_KEY": "..."
  }}
  ```
- **Codex**：导出为 shell 环境变量（如写进 `~/.zshrc`），或填到 Codex 配置：
  ```bash
  export DATAFORSEO_LOGIN=... DATAFORSEO_PASSWORD=...
  export APIFY_TOKEN=... SERPAPI_KEY=...
  ```

具体怎么申请、各自费用，见 [`references/connect-paid-apis.md`](references/connect-paid-apis.md)。不填也能跑完整的免费层诊断。

## 用法

在 Claude Code 或 Codex 里，直接说「帮我诊断 example.com 的 SEO」或「给这个网站做 SEO/GEO 体检」即可自动触发；也可显式调用（Codex：`/skills` 或 `$skill-name`）。

## 关于

由 **【AI与鱼】** 出品。报告底部含微信，欢迎交流 SEO / GEO 自动化工作流。
