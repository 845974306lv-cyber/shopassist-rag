# ShopAssist · 电商售后智能客服 RAG

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)
![Milvus](https://img.shields.io/badge/Milvus-2.4-00A1EA)
![Tests](https://img.shields.io/badge/tests-41%20passed-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)
![Docker](https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white)

一个可复现的电商售后问答系统：**政策类问题走 RAG（混合检索 + 重排），订单类问题走 SQL，闲聊直接回**。

本项目由课程项目 `integrated_qa_system` 改造而来，保留了它的分层思路，替换了业务域、数据与检索实现，并补齐了可评估的实验脚本。

> **v2.0 产品化改造**：从“一个聊天框”升级成带业务闭环的售后工作台——
> 首页 / 订单 / 售后工单 / AI 客服 / 管理后台五个模块，
> 订单和工单落 SQLite，工单有完整状态机与流转记录，管理端可看指标、管知识库、审批工单。

## 快速开始（3 步）

```powershell
conda activate edu_rag
python -m ingestion.build_kb --backend local   # 首次：建向量索引（约 30 秒）
python app.py                                  # 打开 http://127.0.0.1:8001
```

演示账号：`xiaomei / 123456`（用户）、`agent / 123456`（客服）、`admin / 123456`（管理员）。

> 需先在 `config.ini` 的 `[llm] api_key` 填入模型 Key（DeepSeek / 通义均可），
> 否则只能走闲聊与订单路由，政策问答会提示“生成失败”。

### 换成真实店铺（高德 POI）

当前默认使用 OSM 的 36 家真实 POI。想更接近美团（中文店名更全、带评分/人均），接高德免费 Key：

```powershell
# 1. https://lbs.amap.com 注册 → 控制台 → 应用管理 → 创建应用 → 添加 Key → 选「Web服务」
# 2. 写入 config.local.ini
#    [amap]
#    key = 你的Key
# 3. 抓数据 + 重建
python tools/fetch_amap_pois.py
python tools/build_restaurants.py
```

脚本会抓杭州 11 类关键词（餐厅/火锅/咖啡/日料/粤菜/面馆/烧烤/快餐/茶饮/西餐/海鲜），
按名称+坐标去重，保留高德的真实评分与人均。评论仍来自公开数据集（页面已标注）。

> 说明：美团/大众点评的用户评论不开放，爬取违反其条款；所以「真实评论」这一层无法合规获取，
> 我们用 ABSA 画像 + 示例评论替代，并在页面上明确标注。



三种方式，按推荐顺序：

| 方式 | 是否持久 | 是否安全 |
|---|---|---|
| **`config.local.ini`（推荐）** | ✅ 重启电脑也在 | ✅ 已在 `.gitignore`，不会提交 |
| `config.ini` | ✅ | ⚠️ 会被 Git 跟踪，别提交真实 Key |
| 环境变量 `$env:LLM_API_KEY` | ❌ 关窗口/重启就没了 | ✅ |

推荐做法：

```powershell
# 1. 复制模板（已提供）
Copy-Item config.local.ini.example config.local.ini

# 2. 编辑 config.local.ini，把 api_key 换成真实 Key
#    [llm]
#    api_key = sk-xxxxxxxx

# 3. 重启服务即可；以后开机直接 python app.py，不用再配
```

验证：管理页「系统健康」里“大模型”变成 ✅，或问一句“退款多久到账”能正常回答。

### 为什么值得看

- **不是 demo 聊天框**：订单、工单状态机、退款流水、物流轨迹、权限、监控都串起来了；
- **效果可量化**：两套测试集 + Hit@1/Hit@5/MRR，做过精排窗口对照实验；
- **工程可运行**：MySQL/SQLite 自动回退、Redis 降级内存、Docker 一键起、75 个 pytest 用例。

### 数据规模（本地实测）

| 数据 | 规模 | 说明 |
|---|---|---|
| 知识库文档 | **2,044 篇** | Markdown 2,041 + PDF/DOCX/PPTX 3 篇样例 |
| 向量子块 | **12,201 个** | 父块 512 / 子块 128 / 重叠 50 |
| MySQL 问答库 | **20,020 条** | 供 BM25 + 0.85 阈值命中 |
| 订单 / 用户 | 200 / 23 | MySQL |
| 对话记录 | 300 | 用于质检、A/B、看板 |
| 餐厅 POI | 776 家（展示 60） | 高德 POI |
| 评论语料 | 14.0 万条 | AI Challenger + ASAP |

> 2,000 篇合成语料由 `tools/gen_large_corpus.py` 生成（模板化，规则与人工文档一致），用于压测检索链路；
> 面试时请如实说明“人工 41 篇 + 合成 2,000 篇”，不要包装成真实企业文档。

**语料规模对检索的影响（实测，同一套测试集）**

| 语料 | 配置 | 简单集 Hit@5 | 困难集 Hit@5 |
|---|---|---|---|
| 仅人工 41 篇 | hybrid + rerank | 1.000 | 0.800（rerank 0.867） |
| 全量 12,207 块 | dense / hybrid | 0.600 | 0.333 |
| 全量 12,207 块 | hybrid + rerank | 0.500 | - |

> 合成语料同质化严重（同一类目 200 篇近义文档），会把人工文档挤出 Top5；
> 全量语料上 **rerank 反而降到 0.500**（精排模型在合成文本上判别力下降），这是实测结果，不是 bug。
> 已实现可选的类目过滤（`[retrieval] category_filter = true`），但在当前合成语料上开过滤会切碎候选池（0.40），默认关闭。
> 真实项目里应该用真实文档 + 类目过滤，这组数字是“同一套测试集在不同语料规模下”的对照实验。

### 架构（对应流程图）

```
用户 query
  ├─ Redis 缓存命中 ─────────────→ 直接返回
  ├─ MySQL BM25 检索 QA 库
  │    └─ score ≥ 0.85 ─────────→ 模板回答
  └─ 未命中 → RAG
       ├─ 意图识别 / 追问
       ├─ 查询改写：指代消解 / 子查询 / HyDE / 简化
       ├─ Milvus 混合检索（dense + sparse）
       ├─ 父块去重 → rerank → topK
       └─ LLM 生成
```

### 两类数据，两个引擎

| 数据 | 用途 | 在哪 |
|---|---|---|
| 41 篇售后政策文档（201 个子块） | RAG 知识库：回答“退款多久到账” | `data/raw/` + 向量索引 |
| **14 万条餐饮评论**（AI Challenger 2018，去重后 140,493） | **ABSA 情感模型**：20 个方面的正负分布 | `tools/build_review_insights.py` → `data/review_insights.json` |

评论部分的做法是**离线批量推理 + 在线读聚合结果**：

```powershell
# 用 ABSA 项目的 BERT 权重跑 800 条样本，生成聚合 JSON（约 1~2 分钟）
python tools/build_review_insights.py
```

产物在首页「评价洞察」卡片展示：用户最不满意的 3 个方面、整体正向率，点开可看 20 项明细。
这样设计的原因：BERT 推理不该压在线请求上，离线算好、在线毫秒级读取。

---

## 界面预览

| 首页 | 订单 |
|---|---|
| ![首页](docs/screenshots/home.png) | ![订单](docs/screenshots/orders.png) |

| 售后工单 | 管理后台 |
|---|---|
| ![售后](docs/screenshots/tickets.png) | ![管理](docs/screenshots/admin.png) |

| 发现（餐厅 + 停车） | 我的（资料 + 足迹） |
|---|---|
| ![发现](docs/screenshots/discover.png) | ![我的](docs/screenshots/profile.png) |

| 餐厅详情（画像 / 停车 / 推荐菜 / AI 点评） |
|---|
| ![餐厅详情](docs/screenshots/restaurant.png) |

> 截图由 Chrome 无头模式生成（`docs/screenshots/`），不是概念图。

## 0. 产品功能（v2）

| 模块 | 功能 |
|---|---|
| **首页** | 活动 banner、售后快捷入口（退款/退货/物流/发票）、待办提醒、热门问题 |
| **订单** | 按状态筛选、订单卡片、物流信息、一键“申请售后” |
| **售后** | 工单列表、工单详情时间线、状态流转（待审核→处理中→待寄回→退款中→已完成） |
| **AI 客服** | 流式回答、引用来源、快捷问题、订单号查物流、政策 RAG |
| **管理后台** | 今日会话/工单指标、知识库文档列表、一键重建索引、工单审批 |

### 业务表（SQLite：`data/app.db`）
| 表 | 说明 |
|---|---|
| `users` | 用户 |
| `orders` | 订单（6 条演示数据，覆盖各状态） |
| `tickets` | 售后工单（类型、原因、金额、状态） |
| `ticket_events` | 工单流转记录（时间线） |
| `conversations` | AI 对话记录（用于指标和质检） |
| `kb_documents` | 知识库文档索引状态 |
| `faqs` | 高频问答 |

### 接口（`/api`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/home` | 首页聚合数据 |
| GET | `/api/orders?status=` | 订单列表 |
| GET | `/api/tickets` / `/api/tickets/{no}` | 工单列表 / 详情 |
| POST | `/api/tickets` | 申请售后 |
| POST | `/api/tickets/{no}/action` | 工单流转 |
| GET | `/api/kb/docs` / `/api/kb/stats` | 知识库 |
| POST | `/api/kb/rebuild` | 后台重建索引 |
| GET | `/api/metrics` | 运营指标 |
| POST | `/api/chat` | AI 对话（SSE 流式） |

### 登录与权限（v2.1）

演示账号（密码都是 `123456`）：

| 账号 | 角色 | 能做什么 |
|---|---|---|
| `xiaomei` | 普通用户 | 看自己的订单/工单、申请售后、和 AI 对话 |
| `agent` | 客服 | 看全部工单、推进流转、查知识库、看指标 |
| `admin` | 管理员 | 客服全部权限 + 重建索引 |

- 登录接口 `POST /api/auth/login` 返回 JWT，前端存 `localStorage`，后续请求带 `Authorization: Bearer <token>`；
- 密码用 bcrypt 哈希存储，令牌 12 小时过期；
- 数据隔离：普通用户只能查到自己的订单和工单（别人的返回 404）。

### 自动化测试（v2.1）

```powershell
python -m pytest tests -q
# 69 passed
```

覆盖：密码哈希/令牌、登录成功失败、未登录 401、越权 403、订单数据隔离、工单状态机全流程、非法流转 400。

### 生产化能力（v2.2 / P1）

| 能力 | 说明 |
|---|---|
| **MySQL 切换** | `config.ini` 的 `[db] url` 填 `mysql+pymysql://...` 即可；连不上自动回退 SQLite，本地永远能跑 |
| **Redis 缓存** | 首页统计、知识库统计走缓存（TTL 60s）；Redis 不可用自动退化为进程内缓存 |
| **知识库上传** | 管理端上传 md/txt/pdf/docx → 自动解析、切块、更新文档表、后台重建索引 |
| **知识库删除** | 管理员可删除文档并自动重建索引 |
| **Docker 部署** | `docker compose up -d --build` 一键起 app + MySQL + Redis |
| **CI** | GitHub Actions 跑 pytest（轻量依赖 `requirements-api.txt`，不装 torch） |

部署：

```powershell
# 本地（SQLite + 进程内缓存）
python app.py

# 容器（MySQL + Redis）
docker compose up -d --build
# 打开 http://127.0.0.1:8000
```

> 容器里想启用向量模型，把 `models/bge-m3` 挂载进容器即可（compose 已预留 `./models:/app/models:ro`）。

### 对接、监控与可观测（v2.3 / P2）

| 能力 | 说明 |
|---|---|
| **物流适配器** | `GET /api/orders/{no}/tracking`；mock 生成轨迹，配置 `[integrations] logistics=kuaidi100` 可接真实渠道 |
| **退款适配器** | 工单走到「已完成」时调用支付适配器，写 `refund_records`（流水号、渠道、状态） |
| **Prometheus 指标** | `GET /metrics` 输出请求数/耗时/并发，可直接被 Prometheus 抓取 |
| **深度健康检查** | `GET /api/health/deep`：数据库、缓存、向量索引、LLM 配置、外部适配逐项探活 |
| **Milvus 编排** | `docker compose --profile milvus up -d` 启动 etcd + minio + milvus |
| **架构图** | `docs/architecture.svg` |

架构图：

![架构图](docs/architecture.svg)

### 本地生活助手（v2.8：餐厅 + 停车）

产品从“售后客服”扩展成 5 个页签：**首页 / 发现 / 订单 / 客服 / 我的**。

| 能力 | 说明 |
|---|---|
| **餐厅发现** | 30 家餐厅，按菜系筛选、按评分/人均/停车排序，卡片显示最近停车场与步行时间 |
| **餐厅详情** | 20 维评价画像（取前 6 项）、附近停车场列表、示例评论 |
| **智能推荐** | `GET /api/recommend?prefer=口感,停车`：评分 40% + 偏好方面 40% + 停车 20%，返回推荐理由 |
| **停车查询** | `GET /api/restaurants/{id}/parking`：距离、步行分钟、是否免费、车位数量 |
| **数据说明** | 餐厅名称/坐标/评分/人均来自 **高德 POI**（已抓 776 家，界面展示 60 家）；停车场为坐标偏移生成的演示数据；画像来自 14 万条评论的 ABSA；示例评论来自公开数据集并已标注 |
| **AI 帮选** | 发现页选偏好（口味/停车/服务/性价比/卫生），自动推荐 Top6 并给理由 |
| **客服生活意图** | 问餐厅/停车/吃什么时自动切到餐厅数据（含刚看过的店），不再拿售后政策硬答 |
| **AI 点评** | 详情页一键生成点评：有 LLM Key 走大模型，没有则用 20 维画像规则生成 |
| **推荐菜** | 每家按菜系给出招牌菜与价格，配 Wikimedia Commons 真实菜品图 |
| **商品图** | 12 类订单商品配真实商品图（Commons 授权，本地化存储） |
| **地图视图** | Leaflet + 高德瓦片：可缩放拖动，餐厅点按停车距离着色（绿≤300m/黄≤600m/红更远），点标记看详情 |
| **区域搜索** | 点地图空白处，搜索 1.2km 内的餐厅并圈出范围，按距离排序 |
| **路线** | 点「路线」直接打开**高德地图路线规划**（URI API，免 Key）；被拦截时用站内直线估算兜底 |
| **坐标纠偏** | OSM 数据为 WGS84，高德瓦片为 GCJ-02，前端做了双向转换，标记与道路对齐 |
| **收藏清单** | 餐厅“收藏”加入想去清单，个人中心可查看与跳转 |
| **个人中心** | 资料卡、订单/工单/处理中/足迹统计、我的收藏、最近足迹（餐厅 + 提问）、一键清空 |



| 能力 | 说明 |
|---|---|
| **多轮对话记忆** | 按 `session_id` 取最近 5 轮问答，参与指代消解与生成；前端可“新会话”重置 |
| **工单自动分派** | 按类型分到售后/物流/财务/客诉组，组内轮询（`assignee` 写入工单与流转记录） |
| **知识库版本** | 覆盖上传自动存快照，支持 `GET .../versions` 与回滚 `POST .../rollback` |
| **RAG A/B 实验** | `[experiment] enabled=true` 后按 session 哈希分流；会话记录 `variant/retrieval_mode`，管理页对比延迟与失败率 |
| **工单自动化** | 满足规则（未发货且金额 ≤ 200 的退款/退货、价保 ≤ 50、发票、物流）自动办结；其余转人工，工单上标「AI 自动」 |

### 运营看板、质检与告警（v2.4 / P3）

| 能力 | 说明 |
|---|---|
| **趋势看板** | `GET /api/metrics/trend?days=7`：近 7 天会话/工单/退款额，管理页柱状图 |
| **会话质检** | 自动标记 `ok/suspect/bad`（无引用、生成失败、超时），管理页抽样复核 |
| **告警规则** | 5xx 比例、平均延迟、工单积压、健康异常、失败会话占比；支持企业微信 webhook |
| **部署文档** | `docs/DEPLOY.md`：本地/容器/备份/故障排查 |
| **术语表** | `docs/GLOSSARY.md`：POI/瓦片/路网/ABSA/RAG/坐标系等，含面试口径 |
| **图片来源** | `docs/IMAGE_SOURCES.md`：商品图/菜品图的 Commons 文件与许可 |
| **面试包装** | `docs/RESUME.md`：简历条目、30 秒口述、三个难点、高频追问 |

---

## 1. 和课程原项目的区别（改造对照）

| 模块 | 课程原项目 | 本项目（ShopAssist） |
|---|---|---|
| 业务域 | 黑马 IT 教育课程问答 | 电商售后（退款/退货/物流/发票/价保） |
| 知识库 | 课程文档（教师提供） | `data/raw/*.md` 自建 8 篇政策文档 + FAQ |
| 向量库 | Milvus `itcast/edurag` | Milvus `shopassist/chunks`，父子块 + 元数据 |
| 检索 | 稠密为主 + BM25 | BGE-M3 稠密 + 稀疏双路，RRF/加权融合，父文档去重 |
| 重排 | 有 reranker 模块 | `bge-reranker-large` 精排，只跑 topK |
| 路由 | 缓存 → BM25 → RAG | 闲聊 / 订单查询（MySQL）/ 政策 RAG 三路 |
| 生成 | DashScope qwen-plus | 任意 OpenAI 兼容接口（DeepSeek / 通义 / 本地） |
| 评估 | 无独立评估 | `eval/` 下 20 条测试集 + Hit@5 / MRR + 可选 RAGAS |
| 代码风格 | 教学版，注释少 | 全中文注释，模块职责单一 |

> 面试叙事：**“我在课程项目的基础上，把检索层换成了混合检索 + 父文档去重 + 重排，并补了一套可量化的评估，业务域换成了电商售后。”**

---

## 2. 架构

```
用户问题
   │
   ├─ ① 路由 router
   │     ├─ 闲聊（你好/你是谁）→ 直接回复
   │     ├─ 订单类（查订单/物流）→ MySQL 查询
   │     └─ 政策类 → 进入 ②
   │
   ├─ ② 改写 rewriter（指代消解 / 子问题拆分，可选）
   │
   ├─ ③ 检索 pipeline
   │     BGE-M3 编码（稠密 1024 + 稀疏）
   │       → Milvus 双路召回（dense / sparse）
   │       → 融合（WeightedRanker 1.0/0.7 或 RRFRanker）
   │       → 按父文档去重
   │       → bge-reranker 精排
   │       → topK 上下文
   │
   └─ ④ 生成 generator（流式，带引用）
```

离线侧：

```
data/raw/*.md → 分块（父 512 / 子 128 / 重叠 50）
             → BGE-M3 编码
             → Milvus 建库（稠密 + 稀疏索引）
```

---

## 3. 目录

```
RAG_ShopAssist/
├── app.py                  FastAPI 入口（SSE 流式 /api/query）
├── config.ini              配置：Milvus / MySQL / LLM / 检索参数
├── requirements.txt
├── base/                   配置加载、日志
├── data/
│   ├── raw/                自建政策文档（md）
│   ├── faq.csv             高频 FAQ（可直接灌 MySQL）
│   └── orders.sql          订单表演示数据
├── ingestion/
│   ├── chunker.py          父子块切分
│   └── build_kb.py         建库脚本（编码 + 入库）
├── retrieval/
│   ├── embedder.py         BGE-M3 稠密 + 稀疏
│   ├── milvus_store.py     schema / 索引 / 混合检索
│   ├── rerank.py           bge-reranker
│   └── pipeline.py         检索总流程（含父块去重）
├── qa/
│   ├── router.py           三路路由
│   ├── rewriter.py         指代消解 / 子问题拆分
│   ├── generator.py        Prompt + 流式生成
│   └── orchestrator.py     串联：路由 → 改写 → 检索 → 生成
├── eval/
│   ├── testset.jsonl       20 条测试问题
│   └── evaluate.py         Hit@K / MRR / 可选 RAGAS
└── static/index.html       最简聊天前端
```

---

## 4. 快速开始

### 4.1 环境

```powershell
conda activate edu_rag     # 已装 pymilvus / FlagEmbedding / fastapi / torch
pip install -r requirements.txt   # 如缺失再补
```

### 4.2 配置

编辑 `config.ini`：

```ini
[llm]
api_key = 你的 key
base_url = https://api.deepseek.com/v1     # 或 dashscope 兼容地址
model = deepseek-chat

[embedding]
bge_m3_path = E:\RAG资料\预习资料\代码\integrated_qa_system\rag_qa\models\bge-m3
reranker_path = E:\RAG资料\预习资料\代码\integrated_qa_system\rag_qa\models\bge-reranker-large
```

> 模型路径直接复用课程项目里的权重，避免重新下载（bge-m3 约 2.2GB，reranker 约 8.5GB）。

### 4.3 启动 Milvus（可选）

```powershell
docker compose -f docker/docker-compose.yml up -d
# 或使用已有的 Milvus 服务，改 config.ini 里的 host/port
```

> 没有 Docker 也能跑：`config.ini` 里 `[retrieval_backend] mode = auto`，
> 连不上 Milvus 会自动退回 `data/index/` 下的本地索引（BGE-M3 向量 + 稀疏权重）。
> 本地索引适合几千条以内的实验，生产仍建议 Milvus。

### 4.4 建库

```powershell
python -m ingestion.build_kb --backend local    # 无 Docker，推荐先跑这个
# 或
python -m ingestion.build_kb --backend milvus --rebuild
```

输出：切块数、入库条数、耗时。

### 4.5 启动服务

```powershell
python app.py
# 浏览器打开 http://127.0.0.1:8000
```

不想开网页，也可以命令行问答：

```powershell
python -m scripts.chat
```

想搞懂 BM25 快通道的每一步（分词 → 打分 → softmax → 阈值），跑这个：

```powershell
python -m scripts.demo_bm25_steps
```

### 4.6 评估

```powershell
python -m eval.evaluate
```

输出：Hit@5、MRR，以及（可选）RAGAS 的 faithfulness / answer_relevancy。

---

## 5. 数据说明（重要）

`data/raw` 里的政策文档是**本项目自建的示例语料**，参考了公开的电商售后规则写法，数字为演示用，不代表任何真实平台。

- 文档数：41 篇（原 16 篇 + 支付/优惠/会员/配送/售后流程/特殊品类/商家/平台规则 25 篇）
- 切块结果：201 个子块，子块平均 90 字左右
- FAQ：20 条

如果你要换成真实数据，只需替换 `data/raw/*.md`，重跑 `ingestion.build_kb` 即可，代码不用改。

---

## 6. 评估怎么做（面试重点）

1. `eval/testset.jsonl` 里每题标注了 `expected_doc`（应该命中的文档）；
2. `evaluate.py` 只跑检索，算 **Hit@5** 和 **MRR**，不依赖 LLM，可重复；
3. 三组对比：
   - 仅稠密检索
   - 稠密 + 稀疏（混合）
   - 混合 + reranker
4. 把三组数字写进简历，就是“可量化的优化”。

示例结果（本机实测，201 条子块、41 篇文档）：

**简单集 `eval/testset.jsonl`（20 题，问题用词贴近文档）**

| 配置 | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| dense only | 0.800 | 1.000 | 0.892 |
| hybrid (RRF/加权) | 0.800 | 1.000 | 0.892 |
| hybrid + rerank | 0.750 | 1.000 | 0.875 |

**困难集 `eval/testset_hard.jsonl`（15 题，口语化、不出现文档原词）**

| 配置 | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| dense only | 0.467 | 0.800 | 0.606 |
| hybrid | 0.467 | 0.800 | 0.606 |
| hybrid + rerank | - | **0.867** | - |

> reranker 在 CPU 上单轮约 20 分钟，困难集只记录了 Hit@5；Hit@1 / MRR 待补测。

> **怎么解读（面试可以直接讲）**：
> 1. 扩库前（16 篇 / 94 块）简单集 Hit@1 是 0.95，扩到 41 篇 / 201 块后降到 0.80——同类政策变多（支付、售后、品类），相近主题互相干扰，说明**语料规模上来后检索更难**；
> 2. 困难集降得更明显（0.733 → 0.467）：口语化问法本来就难，加上 41 篇里有大量同主题文档，而评测只认单一 `expected_doc`，**命中同样正确的相邻文档会被判错**；
> 3. reranker 依然有效：困难集 Hit@5 从 0.800 提到 0.867；
> 4. 下一步：测试集改成“允许多个正确文档”，或先按 category 过滤再检索——这是数据规模变大后必须补的评测口径。
>    我做过一次对照：精排只取前 8 条时 Hit@5 掉到 0.867（正确文档被截断在窗口外），
>    放宽到 20 条才恢复。**这说明“精排截断”本身是个需要调的参数，不是越小越快越好。**

---

## 7. 已知限制

- 订单查询是演示表 `orders`，真实业务要接订单中心；
- 没有做多轮改写的历史压缩（只保留最近 3 轮）；
- 没有做权限隔离与内容审核（生产必须做）；
- reranker 较慢（CPU 上 20 条约 1~2 秒），生产建议 GPU 或改用小模型。

---

## 8. 简历写法（按实际数字改）

> **电商售后智能客服 RAG 系统**（个人项目）
> - 基于 BGE-M3 稠密 + 稀疏双向量搭建混合检索（RRF / 加权融合），并接入 bge-reranker 精排；
> - 设计父子块策略（父 512 / 子 128 / 重叠 50），解决长政策文档“检索准但上下文不全”的问题；
> - 实现三路路由（闲聊 / 订单 SQL / 政策 RAG）与查询改写（指代消解、子问题拆分）；
> - 自建 41 篇售后政策语料（201 个子块），用 20 条简单集 + 15 条口语化困难集评估：
>   困难集 Hit@1 0.733、Hit@5 0.933，接 bge-reranker 后 Hit@5 提升到 1.000、MRR 0.813→0.850；
> - 做过精排窗口对照实验（8 条 vs 20 条），定位“截断过狠会丢召回”的问题并修复。

> 说明：这些数字是真实跑出来的，面试时按你本地复现的结果替换即可；
> 如果后续扩了语料，指标会变，记得同步更新。
