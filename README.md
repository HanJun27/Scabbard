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

## 当前阶段

**V0：Baseline & Observability（进行中）**

- [x] Git 仓库初始化，导入 Cairn v0.2.1 基线
- [x] SPD v0.1 计划书
- [ ] 评测底座（Harness CLI / Run Manifest / 事件 Trace）
- [ ] LLM 用量网关（Token usage 采集）
- [ ] 程序化 Flag 校验 / Goal 校验
- [ ] 本地 dev 靶场（Docker/WSL）首批题集
- [ ] TSecBench v1 适配器
- [ ] 基线运行与报告（模型：`deepseek-flash`）

> V0 不改变 Cairn 原有的规划/执行语义；V1 起才逐步引入 Evidence/Claim、State Projection、调度等机制。

## 目录结构

```
cairn/            基线 Cairn 源码（v0.2.1，上游原样导入）
container/        上游 worker 容器定义（Kali + CLI）
docx/             计划书、设计参考
docs/reference/   评测报告等参考资料
harness/          Scabbard Harness、LLM Gateway、评测驱动（V0 新增）
configs/          dispatch / 模型配置模板（不含密钥）
benchmarks/       本地 dev 题集、公开基准、TSecBench 适配定义
labs/             本地靶场 docker-compose
runs/             运行产物（gitignored）
```

## 评测体系（约定）

- **L0**：Harness/校验器/mock 流程的单元测试（每次提交）。
- **L1**：本地 dev 靶场题集，真实模型，3 次重复，全量 trace（主迭代回路）。
- **L2**：公开基准自跑（Cybench / XBOW / 公开 CTF 题）。
- **L3**：TSecBench v1 官方评测（阶段验收与榜单）。

指标、统计口径、TSecBench 2026Q2 数据的限制，见 SPD §8 与 §2.3。

## 快速开始

> V0 的 Harness 与脚本尚在搭建中，以下为基线 Cairn 的原始用法（容器模式）：

```bash
cp dispatch.example.yaml dispatch.yaml   # 填入模型（worker/env）；真实密钥不要提交
docker compose up -d
# 浏览器/API: http://localhost:8000
```

Windows + Docker Desktop 环境说明：Docker 数据目录已迁移至 `E:\Docker\wsl`（见 SPD 风险表）；
Cairn worker 镜像为 `ghcr.io/oritera/cairn-worker-container:latest`。

## 许可证与致谢

Scabbard 基于 **Cairn**（作者：l3yx / 起零衍迹 Oritera），上游采用 **AGPL-3.0**，并带有作者在 README 中声明的附加使用条款。
本仓库保留上游 `LICENSE` 与 `CAIRN-README.md`。分发、修改或网络提供服务时请遵守 AGPL-3.0 及上游声明。
本项目的研发与实验仅限自有或明确授权的 CTF / 靶场环境；不得用于对未授权系统的攻击。
