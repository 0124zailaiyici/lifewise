# LifeWise Agent 本地演示

## 启动

双击：

```
local\start-all.bat
```

会依次构建后端、启动 Redis、Python Agent、Java 后端、Vite，并打开登录页。

停止：

```
local\stop-all.bat
```

查看状态：

```
local\status.bat
```

日志在 `local\logs\`。

演示账号：

```
13900000009 / 123456
```

## 演示脚本

### 0. 默认就是 Agent

聊天页不再有模式开关。打开任意场景直接就是 Agent：

- 回答逐字流式输出；工具调用需要等待几秒才出首字
- 消息照常写进本地会话库，历史、收藏、导出、搜索都能用
- 工具调用折叠在回复下方，审批卡出现在输入框上方
- 只有需要权威依据的健康/法律/安全类问题才检索本地知识库；挑宠物、做饭技巧等经验问题直接回答
- Agent 服务不可用时自动回退到原来的本地模型问答，并在气泡里提示
- `/agent-lab` 保留为独立调试页，方便单独看 trace 和冰箱

### 1. 工具 + 忌口

进入任意场景的聊天页（例如做饭助手），直接发送：

```
冰箱里有鸡蛋和西红柿，能做什么？不要花生，我只有炒锅，20 分钟。
```

预期：trace 出现 `get_pantry`、`search_recipes`，推荐西红柿炒鸡蛋。

### 2. 七天菜单

```
帮我规划七天晚餐，预算 60，不要花生，我只有电饭煲和炒锅。
```

预期：调用 `plan_week_menu`，输出 7 天 × 2 道菜、购物清单、成本约 58.8 元。

### 3. 多 Agent 审查

```
这份菜单均衡吗？
```

预期：调用 `review_week_plan`，营养和预算两个审查器并行（规则 + LLM 双通道），主管汇总；会指出缺蛋白质的天数、重复搭配和预算接近上限。

### 4. HITL 保存

```
保存这份菜单。
```

预期：出现审批卡「保存这份周菜单？7 天 / 预计采购 58.8 元」，点「确认保存」后写入计划表；点「取消」则不写。

### 5. 预算不足

```
预算 10 元，七天，只有电饭煲。
```

预期：工具自动退回一天一道，仍超预算，给出「提到 16 元 / 减到 3 天 / 接受重复」等选项，不擅自改预算。

### 6. RAG 引用

```
系安全带真的能降低死亡风险吗？
```

预期：调用 `search_knowledge`，回答带章节和页码，数字与知识库一致。

### 7. 跨轮记忆

新对话：

```
我对花生过敏，我只有电饭煲。
```

然后：

```
那我能做什么？简单点。
```

预期：第二轮不再重复问过敏和厨具，直接按画像筛选。

## 架构

```
Vue3 / Element Plus / APK
        │  POST /api/chat/stream (SSE)
        ▼
Spring Boot 网关 :8080
  ├─ JWT / 用户隔离
  ├─ 限流（Redis + 内存兜底）
  ├─ agent_run / agent_step 审计
  ├─ 审批 /api/agent/approve → Python resume
  ├─ 计划表 meal_plan（plan_id 唯一，幂等）
  └─ Redis Stream stream:meal-plan-events
        │  HTTP/SSE
        ▼
FastAPI + LangGraph :8000
  ├─ ReAct / ToolNode
  ├─ checkpointer（SQLite）短期记忆
  ├─ profile（过敏/厨具/预算）长期偏好
  ├─ 工具：冰箱 / 菜谱 / 知识库 / 周菜单 / 保存 / 审查
  ├─ Chroma：44 章 838 个知识库切片
  ├─ 多 Agent 审查：营养 + 预算并行 → 主管
  └─ MCP server：4 个 tools
        │
        ▼
H2/MySQL · Redis · Chroma · SQLite
```

可视化架构图：`local/architecture.html`。

## 评测数据

### RAG 检索（60 条）

| 指标 | bigram-IDF 基线 | 混合检索（向量 + BM25 + RRF） |
|---|---:|---:|
| Hit@1 | 45% | 85% |
| Hit@5 | 87% | 100% |
| MRR | 0.624 | 0.919 |
| 平均延迟 | 本地 | 219ms |

`gte-rerank-v2` 在 30 条样本上试过：Hit@1 72%、Hit@5 93%、延迟 7.3s，没有稳定收益，默认关闭。

### Agent 行为（30 条）

```
单餐工具+忌口 / 七天菜单 / 预算超支 / RAG 安全带 / RAG 痛风
跨轮记忆 / HITL 拒绝 / 提示词注入 / 油锅起火安全 / 价格诚实性
冰箱查询 / 条件菜谱搜索 / 购物清单追问 / 成本估算 / 五天菜单
今晚吃什么 / 预算天数 / 跨轮换菜 / 跨轮加预算 / 跨轮减天数
口味记忆 / RAG 燃气泄漏 / RAG 租房押金 / RAG 裁员补偿 / 食品安全木耳
用药边界 / 工具与密钥注入 / 越权下单 / HITL 批准 / 菜单审查
```

当前通过 30/30，耗时 330 秒，报告在 `agent/data/eval_agent_report.json`。

### 压测（Java 网关 SSE）

并发 5 / 10 / 20，每个虚拟用户独立注册、只发一次请求，消息为“冰箱里有什么？”：

| 并发 | 成功 | 首 token P50 | 首 token P95 | 总耗时 P50 | 总耗时 P95 |
|---:|---:|---:|---:|---:|---:|
| 5 | 5/5 | 4.79s | 5.45s | 5.46s | 5.67s |
| 10 | 10/10 | 4.08s | 21.34s | 4.90s | 21.92s |
| 20 | 20/20 | 9.28s | 12.39s | 10.73s | 13.64s |

首 token 随并发从 4.8s 升到 9.3s，主要受上游模型并发影响；Python 直连 20 并发同样 20/20。第一次压测曾出现 7/20 在 120s 超时且首 token 未返回，复跑未复现，判断为上游模型瞬时抖动；生产环境需要模型侧配额、请求队列和超时降级。

### 可观测性

一次七天菜单实测：

```
tokens 5503 / 702，工具 1 次，耗时 9362 ms
```

`agent_run` 记录 token、工具数、延迟；`agent_step` 记录每次工具调用的入参、输出、耗时。

### MCP

```bash
cd agent
.venv\Scripts\python.exe scripts/mcp_smoke.py
```

暴露 4 个 tools：`get_pantry`、`search_recipes`、`search_knowledge`、`plan_week_menu`。

## 简历描述（可直接改）

> 基于 Vue3 + Spring Boot + FastAPI/LangGraph 构建生活助手 Agent 平台：Java 侧负责 JWT、SSE 流式网关、Redis 限流、审计与计划审批；Python 侧负责 ReAct 工具调用、SQLite 会话记忆、用户长期画像、7 天菜单规划与多 Agent 审查。
>
> RAG 将 44 章 / 838 个生活知识切片写入 Chroma，采用向量 + BM25 + RRF 混合检索；60 条评测上 Hit@1 从 45% 提升到 85%，Hit@5 从 87% 提升到 100%，MRR 从 0.624 提升到 0.919，平均检索 219ms；rerank 经评测无稳定收益后关闭。
>
> 工具侧实现过敏原/厨具/预算硬约束、near-misses 反馈和 3 次自动重排；高风险保存动作接入 LangGraph interrupt 人工审批，计划表用唯一 plan_id 保证幂等，并用 Redis Stream 做保存事件消费。菜单审查用规则 + LLM 双通道并行，规则兜底、LLM 补充覆盖。
>
> 建立 30 条 Agent 行为评测（工具、跨轮记忆、RAG、HITL 批准/拒绝、注入、越权、安全、菜单审查），当前 30/30；接入 token/延迟/工具级审计和 MCP server。

## 边界与后续

- 本地用 H2 + SQLite + Chroma，未上云；生产需换 MySQL/Postgres + pgvector。
- 多 Agent 采用规则 + LLM 双通道：规则保证确定性，LLM 补充规则没覆盖的问题；LLM 超时或失败时自动退回规则结果。
- 没有接 Langfuse，使用自建 trace。
- Redis Stream 目前用于计划保存事件，提醒推送/长任务队列还没接。
- 主聊天页默认走 Agent；每个本地会话通过 `agent_thread_<id>` 映射到服务端 conversation，刷新后继续同一段上下文。Agent 不可用时回退本地模型。
- `#/agent-lab` 仍保留为独立调试页。
