# Changelog

## v3.7 订单与物流「京东/顺丰」化
- 订单从 6 条扩到 **40 条**，状态覆盖待发货/已发货/已签收/已完成/已退款
- 订单号改为京东风格（`JD20261210xxxx`），商品扩到 12 种、店铺改为京东自营/顺丰优选等
- 承运商轮换顺丰速运/京东物流/中通快递/圆通速递，运单号按各承运商位数生成
- 物流轨迹按承运商生成：揽收 → 分拨 → 运输 → 派送 → 签收，含城市与时间，最新在前
- 订单卡片直接显示「承运商 · 运单号 · 最新节点」，详情时间线保留

## v3.6 接入高德 POI（真实店铺）
- 新增 `tools/fetch_amap_pois.py`：按 11 类关键词抓高德真实 POI（店名/地址/坐标/评分/人均）
- `tools/build_restaurants.py` 优先使用 `data/amap_pois.json`，无 Key 时自动退回 OSM
- 配置新增 `[amap] key`（可写在 config.local.ini，不提交）
- 餐厅数据新增 `source` 字段（amap/osm），README 补充申请与切换步骤

## v3.5 客服支持生活服务意图
- 新增 `qa/life.py`：识别餐厅/停车/推荐类问题，改用餐厅数据回答（不再套用售后政策提示词）
- 支持按店名匹配；「这家店」自动关联刚看过的店铺（`restaurant_id` 随对话带上）
- 推荐类问题走「偏好 → Top3 → 点评式回答」，附来源
- 测试增至 75 个

## v3.4 本地配置持久化
- 新增 `config.local.ini` 覆盖机制（已 gitignore），Key 配置一次永久生效
- 配置文件支持 BOM（utf-8-sig），避免记事本保存后启动报错
- 新增 `config.local.ini.example` 模板与 README 配置说明

## v3.3 高德路线 + 坐标纠偏
- 「路线」按钮改为直接唤起**高德地图路线规划**（URI API，无需 Key），被拦截时回退站内估算
- 修复坐标系：OSM(WGS84) ↔ 高德(GCJ-02) 双向转换，标记与道路对齐、区域搜索反算正确
- 新增 `?tab=discover&open=<id>` 深链接

## v3.2 真实店铺 + 发现页 AI
- 餐厅数据换成 **OSM Nominatim 真实 POI**（36 家，真实名称与经纬度，不再落进湖里）
- 新增 `tools/fetch_osm_pois.py`（抓 POI）、`tools/geocode_restaurants.py`（按名称地理编码）
- 发现页新增「AI 帮你选」：选偏好 → 推荐 Top6 并给理由
- 详情页新增「推荐菜」与「AI 点评」（有 Key 走大模型，无 Key 用规则版）
- 修复弹窗被地图遮挡（z-index 层级）；地图支持「收起/展开」
- 新增深链接 `?tab=discover&open=R01`

## v3.1 地图增强 + 收藏 + 路线
- 地图标记按停车距离着色（绿≤300m / 黄≤600m / 红更远），图例同步
- 点击地图空白处区域搜索：1.2km 内餐厅、圈出范围、按距离排序、可一键清除
- 详情页“路线”：从当前位置（或默认点）画虚线，给出距离/步行/骑行/驾车时间（直线估算）
- 新增收藏（想去清单）：餐厅一键收藏，个人中心展示与跳转
- 新增接口：`/api/restaurants/nearby`、`/api/route`、`/api/favorites`
- 测试增至 68 个

## v3.0 真实地图（Leaflet + 高德瓦片）
- 发现页地图替换为 Leaflet 交互地图：缩放、拖动、比例尺、弹窗
- 高德标准底图（学习演示用；商用需申请授权），瓦片失败自动回退 SVG 示意图
- 餐厅橙点 + 停车蓝点，弹窗显示评分/人均/停车距离并可跳转详情
- 地图随筛选条件自动 fitBounds

## v2.9 地图 + 足迹 + 个人中心
- 发现页新增地图示意（SVG 投影：餐厅圆点可点击、停车场方块、河流/网格背景）
- 新增足迹系统：看餐厅/问问题自动记录，同一餐厅去重，每用户保留 50 条
- 个人中心重做：渐变资料卡、订单/工单/处理中/足迹统计、最近足迹、一键清空
- 新增接口：`/api/footprints`（GET/POST/DELETE）、`/api/profile`
- 测试增至 63 个

## v2.8 本地生活助手（餐厅 + 停车）
- 新增 5 页签：首页 / 发现 / 订单 / 客服 / 我的（售后与管理收进「我的」）
- 餐厅发现：30 家餐厅、菜系筛选、评分/人均/停车排序、停车信息卡片
- 餐厅详情：20 维评价画像、附近停车场、示例评论、一键问 AI
- 新增接口：`/api/restaurants`、`/api/restaurants/{id}`、`/api/restaurants/{id}/parking`、`/api/recommend`
- 推荐算法：评分 40% + 偏好方面 40% + 停车便利 20%，输出推荐理由
- 新增 `tools/build_restaurants.py` 生成演示数据（可替换 OSM/合规 POI）
- 测试增至 59 个

## v2.7 评论洞察（打通 ABSA 数据）
- 新增 `tools/build_review_insights.py`：用 ABSA 的 BERT 权重离线批量推理 800 条评论
- 产出 `data/review_insights.json`：20 个方面的正负分布、整体正向率、典型负向样本
- 首页新增「评价洞察」卡片与 20 项明细弹窗；接口 `GET /api/review-insights`
- 设计为离线推理 + 在线读聚合，避免在线请求加载 390MB 模型
- 测试增至 51 个

## v2.6（P5）工单自动化
- 新增 AI 工单自动处理：未发货小额退款/退货、价保 ≤50、发票、物流类自动办结
- 不满足规则自动转人工，工单标记「AI 自动」，并写流转记录
- 新增 `POST /api/tickets/{no}/auto` 手动触发；`[automation]` 可配开关与金额阈值
- 修复未配置 LLM Key 时的 ascii 编码报错，改为友好提示
- 测试增至 49 个

## v2.5（P4）多轮记忆 · 自动分派 · 版本管理 · A/B
- 多轮对话记忆：按 session 取最近 5 轮，参与改写与生成；前端支持新会话
- 工单自动分派：按类型分到售后/物流/财务/客诉组
- 知识库版本：覆盖上传存快照，支持版本列表与回滚
- RAG A/B：session 哈希分流，记录 variant/retrieval_mode，管理页对比

## v2.4（P3）看板 · 质检 · 告警
- 近 7 天趋势接口与柱状图
- 会话质量自动标记（ok/suspect/bad）与人工复核
- 5 条告警规则 + 企业微信 webhook + 去重
- 部署文档、简历包装文档

## v2.3（P2）对接 · 监控
- 物流/退款适配器（mock / 真实骨架）
- 退款流水表 refund_records
- Prometheus /metrics、/api/monitor、/api/health/deep
- Milvus compose profile、架构图

## v2.2（P1）生产化
- MySQL/SQLite 自动切换
- Redis 缓存 + 内存降级
- 知识库上传（md/txt/pdf/docx）与删除
- Dockerfile、docker-compose、GitHub Actions CI

## v2.1（P0）权限与测试
- JWT + bcrypt，三角色权限与数据隔离
- pytest：认证、越权、状态机、退款、监控等

## v2.0 产品化
- 五个模块：首页/订单/售后/客服/管理
- SQLite 业务库 + 工单状态机 + 退款/物流
- FastAPI + SSE 流式对话 + 引用来源

## v1.0 初始版
- 基于课程项目改造的电商售后 RAG
- BGE-M3 双向量 + 父文档去重 + reranker
- 两套测试集评估（Hit@1/5、MRR）
