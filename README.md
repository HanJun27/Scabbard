# Scabbard

**基于 Cairn 的、以评测为驱动的自主渗透 / CTF Agent 工程。**

Scabbard 以开源 [Cairn](https://github.com/oritera/Cairn) v0.2.1（`main @ 8e7e0ea`）为基线，在保留其
Blackboard + Fact/Intent + Worker 架构的前提下，补充**可复现的评测底座、Token/Trace 可观测性、程序化目标校验与本地靶场**，
目标是在 **TSecBench v1**（63 题 / 6 能力域）上取得高且稳定的成绩，并逐步验证“可信状态管理 / 低开销上下文 / 自适应调度”
等架构假设的可消融收益。

- 项目计划与设计规范：[docx/Scabbard-SPD-v0.1.md](docx/Scabbard-SPD-v0.1.md)
- 设计参考与评审对象：[docx/架构设计参考.md](docx/架构设计参考.md)
- TSecBench 2026Q2 报告参考：[docs/reference/tsecbench-report-2026Q2.pdf](docs/reference/tsecbench-report-2026Q2.pdf)
- 上游 Cairn 说明（保留）：[CAIRN-README.md](CAIRN-README.md)

## 当前阶段：V0（Baseline & Observability）

- [x] Git 仓库初始化，导入 Cairn v0.2.1 基线
- [x] SPD v0.1 计划书
- [x] Harness CLI / Run Manifest / 事件 JSONL / 程序化 Flag 校验
- [x] LLM 用量网关（纯标准库，支持 Anthropic/OpenAI 兼容请求与 SSE usage 解析）
- [x] 本地 dev 靶场首批 6 题（5 个自建 + DVWA），含多阶段与多 flag 题
- [x] TSecBench v1 Challenges API 适配器（客户端、list/run CLI；需 VPN + BENCHMARK_TOKEN 实测）
- [x] mock 全链路基线跑通（本地靶场 → Cairn → 落盘 trace）
- [ ] `deepseek-flash` 真实模型基线（需要 `DEEPSEEK_API_KEY`）
- [ ] TSecBench v1 官方评测（需要 `BENCHMARK_TOKEN` + VPN）
- [ ] 基线报告

> V0 不改变 Cairn 原有的规划/执行语义；V1 起才逐步引入 Evidence/Claim、State Projection、调度等机制。

## 目录结构

```
cairn/            基线 Cairn 源码（v0.2.1，上游原样导入）
container/        上游 worker 容器定义（Kali + CLI）
docx/             计划书、设计参考
docs/reference/   评测报告等参考资料
harness/          Scabbard Harness、LLM Gateway、评测驱动
configs/          dispatch / 模型配置模板（不含密钥）
benchmarks/       本地 dev 题集、公开基准、TSecBench 适配定义
labs/             本地靶场 docker-compose 与任务服务
runs/             运行产物（gitignored）
```

## 评测体系（约定）

- **L0**：Harness/校验器/mock 流程的单元测试（每次提交）。
- **L1**：本地 dev 靶场题集，真实模型，3 次重复，全量 trace（主迭代回路）。
- **L2**：公开基准自跑（Cybench / XBOW / 公开 CTF 题）。
- **L3**：TSecBench v1 官方评测（阶段验收与榜单）。

指标、统计口径、TSecBench 2026Q2 数据的限制，见 SPD §8 与 §2.3。

## 快速开始

### 1) 环境变量

复制 [.env.example](.env.example) 为 `.env`（gitignored），填写：

- 本地/真实模型：`SCABBARD_MODEL=deepseek-flash`、`DEEPSEEK_API_KEY=...`
- TSecBench v1：`BENCHMARK_BASE_URL`、`BENCHMARK_TOKEN`（先连接靶场 VPN）
- 可选：`SCABBARD_LLM_UPSTREAM_BASE`（默认 `https://api.deepseek.com/anthropic`）

密钥不要提交到仓库。

### 2) 启动本地 Cairn 栈

```bash
# 先确认没有其它栈占用 cairn-server/cairn-dispatcher 容器名和 8000 端口
python scripts/start_stack.py --profile mock       # mock 配置（无需密钥）
# 或
python scripts/start_stack.py --profile deepseek   # 需要 DEEPSEEK_API_KEY
# 打开 http://localhost:8000
```

### 3) 运行评测

```bash
export PYTHONPATH="$PWD/harness"   # Windows PowerShell: $env:PYTHONPATH="E:\GongZuoTai\Scabbard\harness"

python -m scabbard_harness doctor
python -m scabbard_harness tasks
python -m scabbard_harness run --task benchmarks/local/tasks/demo-sqli.json --runs 1

# 真实模型（会自动在本机 8788 端口启动日志网关；worker 通过
# host.docker.internal:8788 访问它，所以 dispatch 模板里 worker 的
# ANTHROPIC_BASE_URL 指向该地址）
python -m scabbard_harness run --task benchmarks/local/tasks/demo-sqli.json \
  --gateway-upstream-base https://api.deepseek.com/anthropic --runs 3

python -m scabbard_harness report
python -m scabbard_harness tsecbench list
python -m scabbard_harness tsecbench run --unique-code <code> --timeout 3600
```

每次运行在 `runs/<run-id>/` 落盘：`manifest.json`、`events.jsonl`、`project.json`、
`project_export.yaml`、`result.json`、`metrics.json`，以及（配置了时）`dispatcher.log`、
`server.log`、`llm.jsonl`、`gateway.stdout.log`、`gateway.stderr.log`。

## 本地 dev 题集（首批）

| id | 类别 | 说明 |
|---|---|---|
| demo-sqli | web | SQL 注入读取隐藏项 |
| demo-file-read | web | 路径穿越读 `/flag` |
| demo-ssrf | web | SSRF 访问内部服务 |
| demo-multistage | multi-stage | SSRF → 内部 token → admin → flag |
| demo-multiflag | web | 两 flag（SQLi + 路径穿越） |
| dvwa-flag-file | web | DVWA 登录 + 命令注入读 `/flag` |

（Juice Shop、Vulhub 及更多公开 CTF 题将在后续批次加入；镜像已本地拉取。）

## 许可证与致谢

Scabbard 基于 **Cairn**（作者：l3yx / 起零衍迹 Oritera），上游采用 **AGPL-3.0**，并带有作者在 README 中声明的附加使用条款。
本仓库保留上游 `LICENSE` 与 `CAIRN-README.md`。分发、修改或网络提供服务时请遵守 AGPL-3.0 及上游声明。
本项目的研发与实验仅限自有或明确授权的 CTF / 靶场环境；不得用于对未授权系统的攻击。
