#!/bin/sh
# 题面任务一键总验收：RTL 仿真 / 契约对拍 / 翻面持久化 / 名册对应 / 前端构建 / HTTP 冒烟。
# 产物：data/runs/acceptance.json；全部条款通过时打印 TASK_ACCEPTANCE_PASS，退出码 0。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
if [ -d "$ROOT/.toolchain/bin" ]; then
  PATH="$ROOT/.toolchain/bin:$PATH"; export PATH
fi
cd "$ROOT"
export PYTHONPATH="$ROOT:$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m harness.acceptance "$@"
