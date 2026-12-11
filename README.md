# 脉宽（pulsewide）

模块级可综合 Verilog · 周期/占空/死区观测栈。

- 观测页 http://127.0.0.1:8300 （Docker 前端容器，nginx 代理 `/api/`）
- 控制面 http://127.0.0.1:13300
- `docker compose up -d --build`
- 页面只展示可读摘要与表格，不出现原始结构包。

## 清相口径（两面可拨，选择落盘冷启动保持）

- **归零重数 `wrap_clear`**（出厂默认）：清相一拍把相位拨回第 0 相，
  占空对照上清相后是从零重新抬升的高拍串，不残留清相前旧串。
- **续跑留相 `wrap_hold`**：清相不拨相位，保留清相前高拍记录，轮换沿当前相位继续。
- 半圈清相第八拍样本在两口径下的高拍卡 A=`[0..5]` 与 B=`[8..13]` 互斥；
  拨到另一面时，半圈样本与清相早落第四拍样本的权威高拍卡整份对调
  （台账矩阵由 `harness/clear_phase.py` 的 `PAIR_LEDGER` 与仿真日志逐拍对拍）。
- 口径选择写 `data/state/clear_caliber.json`，每次读取都重读；
  新进程/服务重启后仍是同一口径（环境变量 `PULSE_CLEAR_CALIBER` 可临时覆盖）。
- 冷启动（复位释放）恒从第 0 相起步走圈，这条规矩不随口径切换改变。

## 一键总验收

```sh
sh scripts/verify_task.sh
```

串联：波形与综合合取（`run_conj.sh`，两项独立核验互不替代）、
中途/双路/清相钩子（`run_hooks.sh`）、清相契约与邻路契约 CLI、
翻面矩阵与全新进程冷启动持久化、29 套名册同名对应、前端构建、
自起服务的真实 HTTP 冒烟。逐条结果写入 `data/runs/acceptance.json`，
全部通过打印 `TASK_ACCEPTANCE_PASS` 并以退出码 0 结束。

单独复核：

```sh
PYTHONPATH=. python3 -m harness.clear_phase verify
PYTHONPATH=. python3 -m harness.dual_slot verify
```

## 本地直跑页面（不经 Docker）

```sh
cd frontend && npm install && npm run build && cd ..
PYTHONPATH=/workspace:/workspace/backend \
  python3 -m uvicorn app.main:app --host 127.0.0.1 --port 13300
# 打开 http://127.0.0.1:13300 —— 后端在 frontend/dist 存在时直接托管页面与 /api
```

前端开发模式（热更新，5173 端口代理 `/api` 到 13300）：

```sh
cd frontend && npm run dev
```

无系统 EDA 工具时，可把 Debian 官方 `iverilog`/`yosys` 及其依赖的 deb
解压到 `.toolchain/`（布局见既有包装器 `.toolchain/bin`），所有脚本会自动前置该路径。
