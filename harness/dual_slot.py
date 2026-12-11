"""双路旁听核验：

- ``probe_parallel``：甲/乙两份私有标记文件在双线程（并加并发重读压力）下读取，
  每个线程各自读完自己的整份序列；任何一轮读到的序列都必须与文件原文逐行一致，
  两路序列必须非空且互不相同。
- ``verify_neighbor_log``：解析 tb_neighbor_dual.v 产出的 NEIGH_BEAT 逐拍记录，
  核对甲路私有指示 a_seen 只跟随 pwm_p（允许一拍寄存器延迟）、乙路 b_seen 只
  跟随 pwm_n，且上升戳与高脚抬升次数一致——邻路高拍记录与边沿戳记不得串改。
"""

from __future__ import annotations

import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "data" / "fixtures"
RUNS = ROOT / "data" / "runs"
NEIGHBOR_LOG = RUNS / "neighbor.log"

BEAT_RE = re.compile(
    r"NEIGH_BEAT b=(\d+) cnt=(\d+) p=([01]) n=([01]) a=([01]) b=([01]) rise=(\d+)"
)


def _read_marks(name: str) -> list[str]:
    p = FIX / name / "marks.txt"
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _read_marks_strict(name: str, expected: list[str]) -> list[str]:
    seq = _read_marks(name)
    if seq != expected:
        raise AssertionError(f"{name} 私有序列在并发读取中被破坏: {seq!r} != {expected!r}")
    return seq


def probe_parallel(rounds: int = 8) -> dict:
    """双线程并发读取左右两侧私有标记，并做多轮重读压力。

    返回值保留原有 ``a`` / ``b``（两路权威序列）与 ``note`` 字段，额外给出
    ``rounds`` / ``stress_ok`` / ``detail`` 供页面与终局并读展示。
    """
    canonical_a = _read_marks("slot_a_line")
    canonical_b = _read_marks("slot_b_line")
    errors: list[str] = []

    def round_trip(_round: int) -> tuple[list[str], list[str]]:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(_read_marks_strict, "slot_a_line", canonical_a)
            fb = pool.submit(_read_marks_strict, "slot_b_line", canonical_b)
            return fa.result(), fb.result()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(round_trip, r) for r in range(rounds)]
            for fut in futures:
                a, b = fut.result()
                if a != canonical_a or b != canonical_b:
                    errors.append("并发轮次序列与原文不一致")
    except Exception as exc:  # 读取串扰/文件被改都会在这里暴露
        errors.append(repr(exc))

    independent = bool(canonical_a) and bool(canonical_b) and canonical_a != canonical_b
    stress_ok = not errors
    ok = independent and stress_ok
    note = (
        "甲乙两路私有标记在双线程并发读取下序列各自独立、多轮重读无串扰"
        if ok
        else "旁路标记未分开，或双线程并发读时序列被串改"
    )
    return {
        "ok": ok,
        "a": canonical_a,
        "b": canonical_b,
        "rounds": rounds,
        "stress_ok": stress_ok,
        "errors": errors,
        "note": note,
    }


def parse_neighbor_log(text: str | None = None) -> list[dict[str, int]]:
    if text is None:
        if not NEIGHBOR_LOG.exists():
            return []
        text = NEIGHBOR_LOG.read_text(encoding="utf-8", errors="replace")
    beats: list[dict[str, int]] = []
    for line in text.splitlines():
        m = BEAT_RE.search(line)
        if m:
            b, cnt, p, n, a, bb, rise = m.groups()
            beats.append({
                "b": int(b), "cnt": int(cnt), "p": int(p), "n": int(n),
                "a": int(a), "b_seen": int(bb), "rise": int(rise),
            })
    return beats


def _best_shift_match(trace: list[int], target: list[int], max_shift: int = 2) -> tuple[int, float]:
    """trace[k] 与 target[k-shift] 的最佳对齐命中率（shift>=0 表示延迟拍数）。"""
    best = (0, 0.0)
    for shift in range(0, max_shift + 1):
        total = hit = 0
        for k, val in enumerate(trace):
            j = k - shift
            if j < 0:
                continue
            total += 1
            if val == target[j]:
                hit += 1
        rate = hit / total if total else 0.0
        if rate > best[1]:
            best = (shift, rate)
    return best


def verify_neighbor_log(log_path: Path | str | None = None) -> dict:
    path = Path(log_path) if log_path else NEIGHBOR_LOG
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    beats = parse_neighbor_log(text)
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("邻路试验台 TB_PASS", "TB_PASS neighbor isolate" in text,
        "tb_neighbor_dual.v 自检通过" if "TB_PASS neighbor isolate" in text else "缺少 TB_PASS neighbor isolate")
    add("逐拍记录数量=72", len(beats) == 72, f"解析到 {len(beats)} 条 NEIGH_BEAT")

    if len(beats) >= 20:
        p = [x["p"] for x in beats]
        n = [x["n"] for x in beats]
        a = [x["a"] for x in beats]
        b = [x["b_seen"] for x in beats]

        shift_a_p, rate_a_p = _best_shift_match(a, p)
        shift_a_n, rate_a_n = _best_shift_match(a, n)
        shift_b_n, rate_b_n = _best_shift_match(b, n)
        shift_b_p, rate_b_p = _best_shift_match(b, p)

        # 私有指示是寄存器输出，允许 1 拍延迟；要求本路追踪命中率显著高于串到邻路。
        add("甲路 a_seen 只跟随 pwm_p（允许一拍延迟）",
            rate_a_p >= 0.95 and rate_a_p > rate_a_n + 0.2,
            f"最佳对齐 shift={shift_a_p} 命中率 {rate_a_p:.3f}；对 pwm_n 命中率 {rate_a_n:.3f}")
        add("乙路 b_seen 只跟随 pwm_n（允许一拍延迟）",
            rate_b_n >= 0.95 and rate_b_n > rate_b_p + 0.2,
            f"最佳对齐 shift={shift_b_n} 命中率 {rate_b_n:.3f}；对 pwm_p 命中率 {rate_b_p:.3f}")

        # 上升戳：用记录到的 p 序列重数上升沿，与最终 rise_count 对齐（允许采样约定 ±1）。
        rises_calc = sum(1 for k in range(1, len(p)) if p[k] == 1 and p[k - 1] == 0)
        rise_final = beats[-1]["rise"]
        add("上升沿戳记与 pwm_p 抬升一致", abs(rise_final - rises_calc) <= 1 and rise_final >= 2,
            f"日志末 rise_count={rise_final}，按 p 序列重数={rises_calc}")

        # 死区同低窗确实出现且两路私有序列都不是恒值。
        both_low = sum(1 for x in beats if x["p"] == 0 and x["n"] == 0)
        add("死区同低空隙可核", both_low > 0, f"pwm_p/pwm_n 同低拍数={both_low}")
        add("两路私有序列各自有高有低",
            {0, 1}.issubset(set(a)) and {0, 1}.issubset(set(b)),
            f"a 电平集合={sorted(set(a))} b 电平集合={sorted(set(b))}")

    marks = probe_parallel()
    add("私有标记双线程并发独立", marks["ok"], marks["note"])

    ok = all(c["ok"] for c in checks)
    return {"ok": ok, "checks": checks, "marks": {
        "a": marks["a"], "b": marks["b"], "rounds": marks["rounds"],
    }}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="双路旁听串改核验")
    parser.add_argument("command", nargs="?", default="verify", choices=["verify"])
    parser.add_argument("--log", default=None)
    args = parser.parse_args(argv)
    report = verify_neighbor_log(args.log)
    print(f"双路旁听核验：{'PASS' if report['ok'] else 'FAIL'}")
    for chk in report["checks"]:
        print(f"  [{'PASS' if chk['ok'] else 'FAIL'}] {chk['name']} —— {chk['detail']}")
    if not report["ok"]:
        raise SystemExit(1)
    print("NEIGHBOR_CONTRACT_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
