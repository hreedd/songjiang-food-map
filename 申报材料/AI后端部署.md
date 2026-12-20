# AI 后端部署（实操版 · 对话式选店顾问）

目标：让 AI 面板从「固定语料」升级为「真·实时问答」，能对着当前榜单的真实店铺给建议。
架构：网页 → Cloudflare Worker（免费） → OpenAI 兼容大模型（DeepSeek/智谱等，国内可达）。
密钥只存 Worker 环境变量，前端永远见不到。

## 你要准备的两样东西（各 5 分钟）

1. **模型 Key**（二选一，都行）
   - DeepSeek：platform.deepseek.com 注册 → API keys → 新建 → 充 5 块钱够用很久
     - `LLM_BASE_URL=https://api.deepseek.com`，`LLM_MODEL=deepseek-chat`
   - 智谱 GLM：bigmodel.cn 注册 → API keys（GLM-4-Flash 有免费档）
     - `LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4`，`LLM_MODEL=glm-4-flash`
2. **Cloudflare 账号**（免费）：dash.cloudflare.com 注册

## 部署步骤

**方式一：控制台直接粘贴（推荐，零命令行）**
1. dash.cloudflare.com → Workers & Pages → Create → Worker，命名 `food-map-ai`
2. 把 `ai-worker/worker.js` 全文粘进编辑器 → Deploy
3. Settings → Variables：加 `LLM_KEY`（Secret）、`LLM_BASE_URL=https://api.deepseek.com`、`LLM_MODEL=deepseek-chat`
4. Settings → Bindings → KV Namespace：新建命名空间，**绑定名必须是 `FB`**（评价数据存储）
5. Deploy 后拿到 `https://food-map-ai.<你的子域>.workers.dev` → 填进 `index.html` 的 `AI_CONFIG.workerUrl`

**方式二：命令行 wrangler**
```bash
cd ai-worker
npm install -g wrangler
npx wrangler login
npx wrangler kv namespace create FB     # 把返回的 id 填进 wrangler.toml
npx wrangler secret put LLM_KEY
npx wrangler deploy
```

**然后把地址填进 `index.html` 的 `AI_CONFIG.workerUrl`，说声「推」我来改+推。**

## 后端接口（一份 Worker 干三件事）

| 路由 | 作用 | 数据 |
|---|---|---|
| `POST /advise` | AI 选店顾问实时问答 | 无状态，调大模型 |
| `GET/POST /feedback` | 他人评价收集与展示 | KV `fb:items` |
| `POST /vote` | 全站点赞/踩计票 | KV 内计数 |

本机演示同契约：`ai-worker/dev_server.py`（评价落 `ai-worker/feedback_local.json`），页面同源自动接管。

## 本地先试（可选）

```bash
cd ai-worker
LLM_KEY=sk-xxx npx wrangler dev    # http://127.0.0.1:8787
curl -X POST http://127.0.0.1:8787 -H "Content-Type: application/json" \
  -d '{"question":"想吃辣的","stores":[{"name":"测试店","taste_score":4.5,"avg_price":25}]}'
```

## 机制说明（答辩口径）

- 系统提示词 = 《AI顾问提示词模板》：只给建议、不下事实结论、不编造店内信息、缺失即未知
- 前端把「当前榜单前 15 家」连同问题发给 Worker，AI 只能引用这批真实门店
- 后置正则拦截断言词（最好吃/第一/保证…）双保险
- Worker 挂了或没配 key：自动退回千舆语料 + MCP 预取店名（现在的行为），站点永不因 AI 瘫痪

## 成本

DeepSeek 按量计费，一次问答约 500 token ≈ 厘级；学生使用场景每月几块钱以内。

## 现场演示链路（复赛用 · 本地大脑）

`ai-worker/dev_server.py` 与线上 Worker 同契约，专为答辩现场设计：跑在自己笔记本上，零外网依赖。

```bash
set LLM_BASE_URL=<端点>   # DeepSeek 或小米 MiMo 平台端点
set LLM_KEY=<key>
set LLM_MODEL=<模型 id>
python ai-worker\dev_server.py
# 浏览器开 http://127.0.0.1:8787 —— AI 面板自动走 /advise 实时问答
```

页面会自动识别本机地址并接管（无需改任何配置）；线上部署时 `AI_CONFIG.workerUrl` 填 Worker 地址即可。

## 大脑用小米 MiMo 的两条正规路径

1. **小米 MiMo 平台 API key（线上+演示通用，推荐）**
   - 本机配置里已有 Token Plan 身份（模型：MiMo-V2.6-Pro-plan / Flash-plan），
     到小米 MiMo 平台（mimo.xiaomi.com）控制台**新开一枚按量 API key**
   - `LLM_BASE_URL` 填平台的 OpenAI 兼容端点（控制台/文档里有），`LLM_MODEL` 填平台模型 id
2. **MiMoCode CLI 的 llm-server（仅本机演示）**
   ```bash
   mimo llm-server issue --json --label food-map-demo   # 需安装 MiMoCode CLI
   # 或免令牌：在项目目录 mimo serve --port 4096，LLM_BASE_URL=http://127.0.0.1:4096/v1
   ```
   注：`mimo` CLI 未随 MiMo Desktop 安装，需另行获取。

> 红线：不从桌面 App 的凭据库里提取密钥——只走控制台发放或 llm-server 签发的正规口子。
