#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
# 本地便携工具链（若存在）优先；Docker/系统安装的 iverilog 照常使用
if [ -d "$ROOT/.toolchain/bin" ]; then
  PATH="$ROOT/.toolchain/bin:$PATH"; export PATH
fi
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"
RTL="rtl/period_counter.v rtl/duty_compare.v rtl/deadtime_insert.v rtl/edge_stamp.v rtl/mid_reload.v rtl/dual_channel.v rtl/fault_sticky.v rtl/batch_pack.v rtl/pwm_shaper.v rtl/clear_phase.v rtl/pwm_top.v"
iverilog -g2012 -I rtl -o "$OUT/clear.vvp" $RTL tb/tb_pwm_clear.v
vvp "$OUT/clear.vvp" | tee "$OUT/clear.log"
grep -q "TB_PASS" "$OUT/clear.log"
# 口径契约：RTL 逐拍记录与 harness.clear_phase 模型/翻面不变量对拍
PYTHONPATH="$ROOT" python3 -m harness.clear_phase verify --log "$OUT/clear.log"
echo "CLEAR_SCRIPT_PASS"
