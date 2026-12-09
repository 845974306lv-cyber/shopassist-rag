# 部署与运维手册

## 1. 本地开发

```powershell
conda activate edu_rag
cd D:\pycharm\RAG_ShopAssist
python -m ingestion.build_kb --backend local   # 首次/换数据后
python app.py                                  # http://127.0.0.1:8001
```

默认：SQLite（`data/app.db`）+ 进程内缓存 + 本地向量索引，**不需要任何外部服务**。

## 2. 生产（Docker Compose）

```powershell
# 1. 准备模型（可选，不挂载则只能走 mock/规则）
#    把 bge-m3、bge-reranker-large 放到 ./models/

# 2. 配置密钥
$env:LLM_API_KEY = "sk-xxx"

# 3. 启动
docker compose up -d --build

# 4. 查看状态
docker compose ps
docker compose logs -f app
```

启动内容：`app` + `mysql:8`（业务库）+ `redis:7`（缓存）。
需要 Milvus 时：

```powershell
docker compose --profile milvus up -d
```

然后把 `config.ini` 的 `[retrieval_backend] mode` 改成 `milvus`（或环境变量覆盖）。

## 3. 配置项（config.ini）

| 段 | 关键项 | 说明 |
|---|---|---|
| `[db]` | `url` | MySQL 连接串，留空走 SQLite；连不上自动回退 |
| `[redis]` | `host/port` | 连不上退化为内存缓存 |
| `[auth]` | `secret` | **生产必须换**，或用 `AUTH_SECRET` 环境变量 |
| `[llm]` | `api_key` | 建议用 `LLM_API_KEY` 环境变量 |
| `[integrations]` | `logistics/payment` | mock / kuaidi100 / alipay |
| `[alerts]` | `webhook_url` | 企业微信/飞书机器人地址，留空不推送 |

## 4. 健康检查与监控

| 端点 | 用途 |
|---|---|
| `GET /health` | 容器探针（存活） |
| `GET /api/health/deep` | 依赖逐项探活（DB/缓存/索引/LLM/适配器） |
| `GET /metrics` | Prometheus 抓取 |
| `GET /api/monitor` | 运行时快照（需客服/管理员） |
| `GET /api/alerts` | 告警规则评估结果 |

Prometheus 抓取配置示例：

```yaml
scrape_configs:
  - job_name: shopassist
    metrics_path: /metrics
    static_configs:
      - targets: ["127.0.0.1:8000"]
```

## 5. 备份与恢复

- 业务库：MySQL 用 `mysqldump`；SQLite 直接复制 `data/app.db`；
- 向量索引：整个 `data/index/` 目录（可重新生成，不必备份）；
- 上传文档：`data/raw/uploads/`；
- 恢复后执行一次 `python -m ingestion.build_kb --backend local`。

## 6. 常见故障

| 现象 | 排查 |
|---|---|
| 启动报 `Address already in use` | 换 `[app] port`，或结束占用进程 |
| 首页正常但回答是“生成失败” | `[llm] api_key` 未配置 |
| 检索不到内容 | `data/index` 缺失，重跑 build_kb |
| 健康检查 degraded | 看 `/api/health/deep` 哪一项为 ❌ |
| 退款失败 | 检查 `[integrations] payment` 与渠道配置 |
