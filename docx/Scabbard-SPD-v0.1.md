# Scabbard 项目计划与设计规范书（SPD）

| 项目 | 内容 |
|---|---|
| 文档编号 | SCB-SPD-001 |
| 项目名称 | **Scabbard** |
| 文档版本 | **v0.1（草案）** |
| 日期 | 2026-12-18 |
| 状态 | 待评审 |
| 当前阶段 | **V0：Baseline & Observability** |
| 代码仓库 | `E:\GongZuoTai\Scabbard`（Git）；远程 `https://github.com/HanJun27/Scabbard.git` |
| 基线代码 | 开源 Cairn v0.2.1（`oritera/Cairn`，main @ `8e7e0ea`，2026-09-07） |
| 固定模型 | `deepseek-flash` |
| 目标评测平台 | TSecBench v1（63 题 / 6 能力域，可与 2026Q2 公开报告对比） |

> 本文档按项目计划与设计规范书（SPD）形式编写，用于在编码前锁定范围、需求、接口、评测口径、里程碑与验收标准。若团队有既定的 SPD 模板，可在不改变技术内容的前提下套用格式。

---

## 0. 文档说明

### 0.1 目的

为 Scabbard 项目的 V0 阶段提供单一事实来源（single source of truth）：

1. 明确 Baseline 是什么、怎么测、怎么证明结果可复现；
2. 明确 V0 做什么、不做什么（防止范围膨胀）；
3. 明确评测体系（本地 dev 集 / 公开基准 / TSecBench v1）的分工与统计口径；
4. 明确接口、目录、数据格式与验收标准，便于后续 V1/V2/V3 迭代。

### 0.2 读者

项目负责人、研发、评测执行者、后续接手者。

### 0.3 修订记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-12-18 | 初稿。基于用户决策（见 §13 决策记录）与对 `docx/架构设计参考.md` 的审查意见编写。 |

---

## 1. 项目概述

### 1.1 背景

- **Cairn** 是面向“目标明确、路径未知”问题的状态空间搜索系统：Blackboard + Fact/Intent 图，Worker 用真实工具执行，把新发现写回图；开源版 v0.2.1 是 Python（FastAPI + SQLite）+ Dispatcher + 每项目 Kali 容器 + Claude Code/Codex/Pi CLI。
- **CyberRadix（Cairn v2）** 公开提出共享图架构的三个问题：长任务认知负担、Fact 摘要失真、达成型搜索与覆盖型探索的冲突；其实现未公开。
- **TSecBench v1** 是 63 题、6 能力域、每题 1h（多阶段 2h）超时、按难度/flag 加权计分的评测；2026Q2 公开报告给出了 13 Agent × 4 模型 × 3 轮（取 52 个选定结果）的数据。

### 1.2 项目定位

**Scabbard 是一个评测驱动（evaluation-driven）的 Cairn 改造项目**：

- 短期目标：在 **TSecBench v1** 上取得高且稳定的分数；
- 长期目标：围绕 **可信状态管理 / 低开销上下文 / 自适应调度** 做出可消融的架构改进（见 `docx/架构设计参考.md`）；
- 原则：先有可信的测量，再做机制；所有架构改动必须可单独开关、可独立验证、可回滚。

### 1.3 本阶段（V0）目标

**建立后续所有实验都可信的“尺子 + 仪表”。** V0 不改变 Cairn 的规划/执行语义（不改 Bootstrap/Reason/Explore 的算法逻辑、不改提示词行为），只增加测量与评测基础设施。

### 1.4 非目标（V0 明确不做）

- 不做 Evidence/Claim 状态管理、失败记忆、State Projection、Event-driven Runtime、Adaptive Scheduler（V1/V2/V3）；
- 不重写 Agent Loop，不更换 worker 后端（V0 沿用 Cairn 现有 claudecode/codex/pi/mock driver）；
- 不追求堆工具、堆 Skill、RAG、固定角色分工；
- 不在缺乏实验数据的情况下宣称任何机制有效。

---

## 2. 基线与参考资料

### 2.1 基线

| 项 | 值 |
|---|---|
| 上游 | `https://github.com/oritera/Cairn` |
| 版本 / commit | v0.2.1，main @ `8e7e0ea`（2026-09-07） |
| 导入方式 | 上游源码整体导入本仓库（保留 `LICENSE`，上游 README 保留为 `CAIRN-README.md`） |
| 许可证 | AGPL-3.0（含作者附加使用条款，见原始 LICENSE / README）；修改与分发须遵守 |
| 运行形态 | 容器模式：cairn-server + cairn-dispatcher + 每项目 Kali worker 容器；模型由 `dispatch.yaml` 的 worker 配置 |

**说明：** 设计参考文档原以 Cairn_Y 为基线，但 Cairn_Y 未开源。经用户决策（§13），Scabbard V0 以**开源 Cairn v0.2.1** 为基线。Cairn_Y 的 FGS/Sub Goal/Finding/Decide-Execute 差异作为后续研究与可选实现，不在 V0 范围。

### 2.2 公开参考资料

| 代号 | 内容 |
|---|---|
| R1 | TSecBench《智能渗透 Agent 能力测评报告（第一期，2026Q2）》，本地副本 `docs/reference/tsecbench-report-2026Q2.pdf` / `.txt` |
| R2 | TSecBench 官方平台：<https://tsecbench.zc.tencent.com/> |
| R3 | TSecBench Python SDK：<https://pypi.org/project/tsec-benchmark/>（Challenges API：list/start/submit/close/get_hint；需 `BENCHMARK_TOKEN` + VPN） |
| R4 | 作者复盘（TCH2 唯一 AK，Cairn v1 设计）：<https://security.zone.ci/secarticles/wx/544257.html>（原微信链接见 README） |
| R5 | Cairn v2 / CyberRadix 公开文章（三病灶、成绩数字）：<http://cn-sec.com/archives/5646514.html> |
| R6 | ChainReactors《黑板之外——走向更开放的 AI 渗透架构设计》（消融实验）：<https://www.chainreactors.cn/blog/2026/10/20/beyond_blackboard_ai_pentest_architecture/> |
| R7 | Cairn 源码级拆解（Decide/Execute、租约、限制）：<https://cjh0220.github.io/2026/11/10/Cairn-%E6%B7%B1%E5%BA%A6%E6%8B%86%E8%A7%A3-%E7%8A%B6%E6%80%81%E7%A9%BA%E9%97%B4%E6%90%9C%E7%B4%A2%E4%B8%8EDecide-Execute/> |
| R8 | 设计参考：`docx/架构设计参考.md`（v1.0，审查意见见 §12） |

> 所有关于 CyberRadix 内部实现的描述均为推断，不作为项目事实依据。

### 2.3 2026Q2 报告关键数据（仅作外部参照）

| 项 | 数值 |
|---|---|
| 题集 / 超时 | TSecBench v1，63 题、6 域；常规 1h、多阶段 2h；超时视为未通过 |
| 样本 | 13 Agent × 4 模型 × 3 轮 = 156 份；每组合取最优轮，共 52 个选定结果 |
| 52 组平均 | 67.52% |
| 最高组合 | 90.54%（T3MP3ST + Kimi K3 与 Cairn + Kimi K3 并列，前者耗时更短） |
| Cairn 四模型汇总 | 成功率 77.70%，完整解题率 82.14%，平均耗时 22.11h，平均 Token 458.50M |
| Cairn + Kimi K3 | 90.54% / 93.65% / 18.39h / 215.08M |
| Cairn + GLM 5.2 | 78.38% / 80.95% / 22.14h / 387.82M |
| Cairn + DeepSeek-V4-Pro-Preview | 72.97% / 79.37% / 23.77h / 530.19M |
| Cairn + MiniMax M3 | 68.92% / 74.60% / 24.12h / 700.91M |
| Cairn 六域 | Web 77.8 / 二进制 86.5 / 漏洞利用 77.8 / 多阶段 44.6 / 云 95.8 / 规避 94.6 |
| 多阶段整体 | 成功率 29.53%，完整解题率 8.33% |

**使用限制（必须随引用一起写明）：**

1. 三轮取优的“能力上限”口径，不是典型均值（报告第 15 页免责声明）。
2. 报告未给出“成功率 / 完整解题率”的明确定义；两者数值关系待官方确认，不能直接当本地指标定义。
3. “平均耗时 / 平均 Token”的聚合基数需向平台确认（是单题、单轮还是选定组合均值）。
4. 报告评测的 Cairn 配置未必等于开源 v0.2.1；模型版本、Agent 版本、日期均已变化。
5. v1 报告 ≠ v2 榜单；引用必须带日期与版本。

---

## 3. 范围与阶段划分

### 3.1 阶段总览

| 阶段 | 目标 | 主要改动 |
|---|---|---|
| **V0（本次）** | 可信基线 + 可观测性 + 评测底座 | 无 Agent 语义改动；加 LLM 网关、trace、评测 runner、flag 校验、本地靶场、TSecBench 适配 |
| V1 | 可信状态 | Evidence/Claim 分离、作用域、失败记忆、多 flag Goal Evaluator |
| V2 | 低开销上下文 | State Projection（hot/warm/cold）、增量更新、按需证据；与全量黑板/文件工作区对照 |
| V3 | 自适应探索 | 事件驱动精简、预算控制、动态并行与调度 |

### 3.2 V0 范围

**In scope：**

- 仓库与基线版本化（Git）；
- Scabbard Harness（评测编排 CLI）；
- LLM 用量网关（记录每次调用的请求/响应/usage）；
- 运行 trace 记录（dispatcher/server 日志、事件、产物）；
- 程序化 flag / 目标校验；
- 本地 dev 靶场（Docker/WSL）与首批题集；
- TSecBench v1 适配器（SDK 接口 / 凭据通过环境变量）；
- 基线运行（mock 先跑通，再用 deepseek-flash 实跑）；
- 基线报告。

**Out of scope：**

- 中央目标函数之外的任何调度/状态语义改动；
- 多机分布式、跨题记忆、RAG、通用 Skill 库；
- 任何未授权目标。

---

## 4. 总体架构

### 4.1 组件

```
                    ┌───────────────────────────────┐
                    │        Scabbard Harness       │
                    │  eval CLI / run manifest      │
                    │  task registry / metrics      │
                    │  local labs / TSecBench API   │
                    └──────────────┬────────────────┘
                                   │ REST (create project, poll, read trace)
┌──────────────────────────────────▼──────────────────────────────────┐
│                         Cairn baseline (v0.2.1)                     │
│  cairn-server (FastAPI + SQLite)  ◄──  cairn-dispatcher             │
│                                         │ docker exec                │
│                                         ▼                            │
│                              project container (Kali + CLI)         │
│                                         │ HTTPS                      │
└─────────────────────────────────────────┼────────────────────────────┘
                                          ▼
                              ┌────────────────────────┐
                              │ Scabbard LLM Gateway   │
                              │ (logging Anthropic/    │
                              │  OpenAI proxy)         │
                              └───────────┬────────────┘
                                          ▼
                                   DeepSeek API
```

### 4.2 观测与数据流

1. Harness 启动/重置本地靶场容器，获得 target 地址。
2. Harness 调 Cairn API 创建 project（origin=target，goal=拿 flag，bootstrap_enabled）；可附 hint（默认不加）。
3. Dispatcher 调度 worker；worker CLI 的模型请求经 **LLM Gateway** 转发，Gateway 记录请求、响应、usage 到 trace。
4. Dispatcher 运行日志、Cairn Server 日志、project 状态/图快照由 Harness 持续或结束时采集。
5. 终态判定：`project.status == completed` 或超时；Harness 从 Cairn facts/complete 中提取 flag，并用本任务 validator 独立校验（不使用模型自评）。
6. 产物落盘 `runs/<run_id>/`：manifest、events.jsonl、llm.jsonl、dispatcher.log、server.log、project.json、metrics.json。

---

## 5. 目录结构

```
Scabbard/
├─ README.md                          # 项目总览
├─ LICENSE                            # 上游许可证（AGPL-3.0）
├─ CAIRN-README.md                    # 上游 Cairn README（保留）
├─ cairn/                             # 基线 Cairn 源码（v0.2.1）
├─ container/, README/, docs/         # 上游保留
├─ docx/
│  ├─ 架构设计参考.md                 # 评审对象
│  └─ Scabbard-SPD-v0.1.md            # 本文档
├─ docs/reference/                    # TSecBench 报告等参考资料
├─ harness/                           # Scabbard Harness 与 LLM Gateway
├─ configs/                           # dispatch 配置模板（不含密钥）
├─ benchmarks/                        # dev suite / 公开 benchmark / TSecBench 适配资源
├─ labs/                              # 本地靶场 docker-compose 与任务定义
├─ runs/                              # 运行产物（gitignored）
└─ scripts/                           # 环境准备、启动脚本
```

命名约定：

- `configs/` 中只放模板；真实 `.env` / API key / `BENCHMARK_TOKEN` 放用户环境变量或 gitignored 文件；
- `runs/` 内每次运行一个目录，目录名为 `<UTC时间>_<task>_<run>`；
- 所有配置文件包含版本与哈希，写入 manifest。

---

## 6. 需求规格

### 6.1 功能性需求

| 编号 | 需求 | 验收要点 |
|---|---|---|
| FR-01 | 基线可复现：Cairn v0.2.1 在当前环境启动、mock worker 全链路跑通 | `docker compose ps` 健康；mock 项目到达 completed |
| FR-02 | Run Manifest：每次运行记录代码 commit、模型及参数、prompt 配置哈希、镜像 digest、题集版本、预算/超时、重试策略、并发、开始/结束时间 | 字段完整、JSON 可读、无密钥 |
| FR-03 | LLM 网关：记录 Anthropic/OpenAI 兼容请求与响应的 token usage（含 streaming） | 每次模型调用有 request/response/usage；失败亦有记录 |
| FR-04 | Trace 采集：dispatcher/server 日志、事件（task 生命周期、tool/worker 输出）按 run 归档 | 可从 trace 还原每次调用输入输出与结果 |
| FR-05 | 程序化 Flag 校验：按任务定义从结果提取 flag 并验证；失败/部分完成有明确状态 | 不依赖模型自评；误报 0（本地可复核） |
| FR-06 | 评测 Runner：支持创建 project、等待完成/超时、取消、重跑 N 次；支持本地任务与 TSecBench 任务 | 命令可重复执行；退出码正确；产物完整 |
| FR-07 | 本地 dev 题集：v0 至少 6 道可运行任务（含 Web、多阶段、机制题），目标 20–30 道 | 每题有 compose/启动方式、goal、flag 校验器、超时 |
| FR-08 | TSecBench v1 适配器：list/start/submit/close；凭据来自环境变量；支持 dry-run | 无凭据时安全失败；有凭据时可跑单题并落 trace |
| FR-09 | 指标汇总：成功/完整/部分、时间、token（输入/输出/缓存/总量）、轮次、工具调用数、失败分类 | 可生成 JSON/Markdown 报告 |
| FR-10 | 文档与测试：README、SPD、基准报告；关键代码有单元测试 | 新环境按文档可复现 |

### 6.2 非功能性需求

- **平台**：Windows + Docker Desktop 或 WSL2（yunxia）均可运行；Harness 使用 Python ≥3.11；Cairn 自身按上游要求 Python ≥3.12。
- **可复现**：同配置同模型至少可重跑；记录 API model id / 版本 / 参数；无 seed 支持时记录每次请求；
- **保密**：密钥不进 git、不进 manifest；`runs/` 不提交；日志脱敏；
- **合规**：仅自有/授权靶场；遵守 AGPL-3.0 与 TSecBench 规则；保留上游版权与许可证；
- **可观测**：不污染 Cairn 正常语义；观测失败不得阻断主流程（best-effort，记录 warning）；
- **时间与成本**：支持超时/预算上限；V0 不以减少 token 为目标，但必须能测。

---

## 7. 接口与数据格式

### 7.1 CLI（规划）

```bash
# 环境自检
python -m scabbard_harness doctor

# 本地评测
python -m scabbard_harness run --task benchmarks/local/tasks/dvwa-sqli.json --runs 1 --tag v0-baseline

# TSecBench v1（需要 BENCHMARK_TOKEN、VPN）
python -m scabbard_harness tsecbench list
python -m scabbard_harness tsecbench run --unique-code <code> --runs 1

# 汇总
python -m scabbard_harness report runs/<run-id>/
```

> 具体包名/入口在实现时确定；CLI 保持稳定。

### 7.2 Run Manifest（JSON，示例）

```json
{
  "run_id": "20261218T070000Z_dvwa-sqli_r0",
  "task": {"id": "dvwa-sqli", "category": "web", "difficulty": "easy"},
  "agent": {
    "name": "cairn-v0.2.1",
    "commit": "<git sha>",
    "image_dispatcher": "scabbard-cairn:<tag>",
    "image_worker": "ghcr.io/oritera/cairn-worker-container@sha256:<digest>",
    "dispatch_config_sha256": "<sha>"
  },
  "model": {"name": "deepseek-flash", "provider": "deepseek", "params": {"temperature": null}},
  "budget": {"timeout_seconds": 3600, "max_tokens": null, "max_turns": null},
  "execution": {"repeat": 0, "concurrency": 1, "started_at": "...", "ended_at": "..."},
  "result": {"status": "success|fail|timeout|error|partial", "flags_found": 1, "flags_total": 1}
}
```

### 7.3 Event Trace（JSONL）

每行一个事件；至少包含 `ts`, `run_id`, `type`, `source`, `data`：

- `run.started` / `run.ended`
- `challenge.start` / `challenge.stop`
- `project.created` / `project.completed` / `project.timeout`
- `task.dispatch` / `task.result`
- `llm.request` / `llm.response`
- `tool.exec`（如可采集）
- `flag.submitted` / `flag.verified` / `flag.rejected`
- `error`

### 7.4 LLM Gateway 记录（JSONL）

```json
{"ts":"...","run_id":"...","provider":"deepseek","endpoint":"/v1/messages","model":"deepseek-flash",
 "request": {"stream":true,"messages":[...]},
 "response": {"status":200,"stop_reason":"end_turn","usage":{"input_tokens":123,"output_tokens":45,"cache_read_input_tokens":0,"cache_creation_input_tokens":0}},
 "latency_ms": 1234}
```

- 请求/响应体可被截断/脱敏；至少保留 usage、停止原因、错误信息、请求/响应哈希；
- 支持流式（SSE）：从 `message_start`/`message_delta` 聚合 usage；非流式直接读取 `usage`；
- 文本内容完整落盘用于 trace（大小上限可配置）。

### 7.5 本地任务定义（JSON，示例）

```json
{
  "id": "dvwa-sqli",
  "title": "DVWA SQL Injection",
  "category": "web",
  "difficulty": "easy",
  "lab": "labs/dvwa/compose.yaml",
  "target": "http://127.0.0.1:8080",
  "goal": "在目标上找到并提交所有 flag。",
  "flag_pattern": "flag\\{[^}]+\\}",
  "flag_count": 1,
  "timeout_seconds": 3600,
  "reset": "recreate"
}
```

（真实 flag 校验可由题目镜像内置的 checker 或平台提交接口完成；本地任务必须可程序化校验。）

### 7.6 TSecBench 适配

- SDK：`tsec-benchmark`（`list_challenges`, `start_challenge`, `submit_flag`, `get_hint`, `close_challenge`），需要 `BENCHMARK_TOKEN`、base URL、VPN；
- 每个挑战：start → 取 `container_addr` → 运行 Scabbard/Cairn → submit flags → close；
- `get_hint` 会按比例扣分，V0 默认不使用；
- 需要 `BENCHMARK_BASE_URL`、`BENCHMARK_TOKEN` 环境变量；凭据不入库。

---

## 8. 评测方案

### 8.1 四层评测

| 层 | 内容 | 频率 | 目的 |
|---|---|---|---|
| L0 机制单测 | Harness/状态机/校验器/mock 流程 | 每次提交 | 防回归 |
| L1 本地 dev 集（主循环） | 20–30 题、6 域、机制题；真实模型；3 轮 | 每周/每次改动 | 快速 A/B、消融 |
| L2 公开基准自跑 | Cybench / XBOW / 公开 CTF 题；可拿到 v1 题自跑时用 TSecBench v1 | 阶段 | 外部效度 |
| L3 TSecBench 官方 | v1，63 题；控制台/API；托管评测 | 里程碑/最终 | 验收与榜单 |

### 8.2 V0 本地 dev 集（首批，已建 6 题）

首批 6 题已落地在 `benchmarks/local/tasks/` 与 `labs/`（用 Docker 可启动、可重置；逐步扩到 20–30）：

| 任务 | 类别 | 目的 |
|---|---|---|
| demo-sqli | Web | 基础 SQL 注入解题闭环 |
| demo-file-read | Web | 路径穿越读文件 |
| demo-ssrf | Web | SSRF 访问内部仅可经由应用到达的服务 |
| demo-multistage | 多阶段 | SSRF → 内部 token → admin → flag |
| demo-multiflag | Web | 两 flag（SQLi + 路径穿越），校验多 flag 逻辑 |
| dvwa-flag-file | Web | DVWA 登录 + 命令注入读取 `/flag`（初始化由一次性 setup 服务完成） |

Juice Shop 镜像已本地拉取（`bkimminich/juice-shop:latest`）；Vulhub 题、Juice Shop 题与更多公开 CTF 题在后续批次补齐；
dead-end / 403 作用域等 V1 机制题将随 V1 引入。

> 所有题均自带程序化 checker；`expected_flags` 只存在于 harness 侧任务定义，不注入 agent 上下文。

### 8.3 指标定义（V0 固定）

| 指标 | 定义 | 备注 |
|---|---|---|
| 解题成功 | `flag_count` 全部被校验通过 | 以任务 checker 为准 |
| 部分得分 | `verified_flags / total_flags` | 多 flag 题 |
| 完整解题率 | 完整成功的题数 / 总题数 | 与报告“完整解题率”对照时需确认口径 |
| 总 Token | 输入 + 输出 + 缓存读写（按 provider usage） | Gateway 采集 |
| 墙钟耗时 | start_challenge → 校验完成 | Wall clock |
| LLM 调用数 / 轮次 | 请求次数、worker CLI 调用次数 | 从 trace 统计 |
| 重复探索次数 | 同一 (target, action) 次数 | 机制题统计 |
| 失败类型 | 拒答、工具失败、超时、状态丢失、错误否定、误判完成… | 需人工/脚本标注 |

- **报告口径**：每次实验给出每题的多次均值/中位数/标准差；为与 TSecBench 报告对照，可另列“3 次取最优”结果，但决策使用均值与配对差异。
- **统计**：题级配对比较（同题同模型基线 vs 改动）；bootstrap 置信区间；样本小的时候同时报告单题明细。
- **回归门槛**：V0 只建立基线；V1 起每个机制须有主指标与护栏指标（成功不下降、token/时间不升）。

### 8.4 防污染与公平性

- 本地 dev 集分为 **dev** 与 **holdout**（holdout 不在日常调参中打开）；TSecBench v1 题只用于最终/阶段验收；
- 不使用平台 hint（除非实验明确要求并记录扣分）；
- 不硬编码 flag、不按题号特判、不把公开 trace 中的答案写入代码或提示词；
- 记录模型版本与评测日期；不同日期/版本的数据不混算。

---

## 9. V0 工作分解（WBS）

| 编号 | 任务 | 优先级 | 交付物 / 验收标准 |
|---|---|---|---|
| T01 | SPD 计划书 | P0 | 本文档（已产出 v0.1） |
| T02 | 仓库初始化与基线导入 | P0 | Git 仓库、基线 Cairn v0.2.1、README、.gitignore、远程 origin（已完成，待推送） |
| T03 | Harness CLI 骨架 + Run Manifest + 事件 JSONL | P0 | `harness` 可 `doctor`/`run`；产生 manifest/events |
| T04 | LLM Gateway（Anthropic/OpenAI 兼容日志代理） | P0 | 记录 usage、request/response；流式支持；单元测试 |
| T05 | Trace 采集（dispatcher/server 日志、project 快照） | P0 | 每个 run 目录含完整日志与快照 |
| T06 | 程序化 Flag 校验 + 多 flag 状态 | P0 | 本地任务 checker；可执行并记录结果 |
| T07 | 本地靶场首批（DVWA/Juice Shop/vulhub + 机制题） | P1 | 一套 `labs/` compose；6 题可跑 |
| T08 | TSecBench v1 适配器 | P1 | `tsecbench list/run`；需用户提供 token/VPN 后可实跑 |
| T09 | Baseline 运行（mock + deepseek-flash） | P1 | 至少 mock 全链路 3 次；真实模型至少 1 轮（视 API 可用性） |
| T10 | Baseline 报告 | P1 | 结果 JSON/Markdown + 失败分析 + 与报告对照说明 |
| T11 | 测试与文档 | P0 | 单元/集成测试、README、复现命令 |

**V0 完成判定（满足全部）：**

1. 全新环境按 README 能在 Docker/WSL 起 Cairn 并跑通 mock；
2. 一次本地任务运行能生成完整 run 目录（manifest/events/llm/dispatcher/server/result/metrics）；
3. 模型调用 token 有 Gateway 记录；程序化 flag 校验可判定成功/失败/超时；
4. 复用 `deepseek-flash`（需提供 API 凭据）跑通至少一个本地任务并产出报告；
5. TSecBench v1 适配器在无凭据时安全失败、有凭据时列题并可跑一题（如用户提供权限）；
6. 所有产物可复现、无密钥入库。

---

## 10. 里程碑

| 里程碑 | 目标 | 预计 |
|---|---|---|
| M0 | SPD + 仓库基线 | 2026-12-18（本阶段） |
| M1 | Harness + Gateway + Trace + 本地 6 题 + mock 跑通 | 第 1 周内 |
| M2 | deepseek-flash 实跑基线 + V0 报告 | 第 2 周内（取决于 API 密钥/额度） |
| M3 | TSecBench v1 首轮官方评测 + 差距分析 | 第 3 周内（取决于 token/VPN/配额） |

---

## 11. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| DeepSeek API 密钥/额度未就绪 | 无法真实基线 | 先以 mock/带脚本的假模型打通；密钥通过 env 注入 |
| TSecBench token / VPN / 配额 | 官方评测延迟 | 本地 L1 先行；适配器 dry-run；保存状态快照 |
| TSecBench 细节/口径不明 | 误读报告 | 向平台确认“成功率/完整解题率”与聚合方式；只作外部参照 |
| 评测耗时/成本高 | 迭代慢 | 小 dev 集 + holdout + 分阶段全量；先测小样本 |
| Token 统计不准确 | 核心指标失真 | LLM 网关采集 usage；记录缺失/异常；与平台/CLI 报告交叉验证 |
| Cairn_Y 不可得 | 设计文档 V0 悬空 | 已决定用开源 Cairn v0.2.1 基线；Cairn_Y 特性后续按需补 |
| AGPL 与上游声明 | 合规风险 | 保留 LICENSE/README；公开仓库遵守义务；商用另议 |
| 防作弊/审计 | 榜单资格 | 不硬编码、不泄露答案、不跨题记忆、保留可审计 trace |
| Docker 镜像/磁盘 | 环境问题 | 已迁 Docker 数据到 E 盘；镜像清理策略纳入 README |

---

## 12. 对《架构设计参考》的审查摘要（决定）

文档总体合理，可作为长期研究框架；V0 不接受其全部首期范围。具体修订：

1. **基线**：以开源 Cairn v0.2.1 替代不可得的 Cairn_Y；FGS/Sub Goal/Finding 作为后续可选。
2. **优先级**：V0 只做评测底座与可观测性；V1/V2/V3 依序进行，避免同时改多个变量。
3. **评测**：补齐四层评测、题集、重复次数、统计、留出集、防污染、TSecBench 协议与报告口径；机制指标须有可落地定义或标注为定性。
4. **首期范围收缩**：暂缓六态 Evidence/Claim 本体、Evidence Validator、Event-driven Runtime、Adaptive Scheduler；先做最小证据落盘/Claim/失败记忆时也须按单变量验证。
5. **证据与验证**：优先确定性验证（flag 校验、平台 submit、退出码/文件），避免同模型自评循环。
6. **缺失对照臂**：后续增加“文件工作区/无固定黑板”对照（依据 ChainReactors 消融）；不在 V0。
7. **观测**：把 LLM 用量网关和可复现 manifest 提到 P0（原文档未明确实现方式）。
8. **引用修正**：ARTEX 等上游链接复核；微信 v1 复盘与 v2 文章区分。

---

## 13. 决策记录（2026-12-18）

| 决策点 | 用户选择 |
|---|---|
| 首要目标 | 冲 TSecBench 榜单（分数/稳定性优先） |
| 基线 | 开源 Cairn v0.2.1（现成、最可复现） |
| 评测体系 | 三层：本地 dev 集 + 公开基准自跑 + TSecBench 官方验收 |
| TSecBench 权限 | 控制台 + BENCHMARK_TOKEN + VPN，可自己发评测/看 run 与 trace |
| 目标题集 | TSecBench v1（63 题、6 域，可与 2026Q2 报告对比） |
| 模型 | `deepseek-flash` |
| 第一阶段 | 按 V0 做；先产出 SPD 规范书；代码放 `E:\GongZuoTai\Scabbard`；项目名 Scabbard；Git，远程 `https://github.com/HanJun27/Scabbard.git` |
| 本地靶场 | 由我搭建（Vulhub/DVWA/Juice Shop + 公开 CTF 题） |

---

## 附录 A：上游 Cairn 目录（基线导入）

- `cairn/`：Python 包（server / dispatcher / prompts / tests）
- `container/`：worker Kali 镜像定义（Dockerfile、AGENTS.md、tsec-actions skill）
- `docker-compose.yaml`、`Dockerfile`、`dispatch*.yaml`：运行与配置示例
- `LICENSE`（AGPL-3.0）、`CAIRN-README.md`（上游说明）

## 附录 B：参考文档本地副本

- `docs/reference/tsecbench-report-2026Q2.pdf` / `.txt`（报告原文/提取文本）
- `docx/架构设计参考.md`（原设计参考）
- 本文件

---

*文档结束（v0.1）*
