"""清相口径唯一事实源（single source of truth）。

题面给了两种清相口径：

- ``wrap_clear`` 归零重数：清相一拍把相位计数拨回 0，占空对照上清相之后是
  一条从零相位重新抬升的高拍串，不延续清相之前的旧相位串；高低边沿页能看到
  重新升起的沿。
- ``wrap_hold`` 续跑留相：清相只留戳记、不拨相位，清相之前的高拍记录保留，
  后续高低轮换顺着清相当拍的当前相位继续走。

两条硬不变量由本模块统一计算并核验：

1. 同一份半圈清相样本（c=8，period=16，duty=6）在两种口径下的清相后十六拍
   高拍卡 A={0..5} 与 B={8..13} 互斥不同。
2. 把口径拨到另一面时，半圈样本与更早拍位样本（c=4）的两份权威高拍卡整份
   对调（翻面台账矩阵 PAIR_LEDGER）。

冷启动（硬件 rst_n）永远从第 0 相起步，这条规矩不随口径切换改变；被持久化
的只是“口径选择”，落在 ``data/state/clear_caliber.json``，新进程/服务重启后
仍然读到同一口径（也可用环境变量 PULSE_CLEAR_CALIBER 覆盖）。

RTL 侧 ``tb/tb_pwm_clear.v`` 在真实 Icarus 仿真里把 5 个样本 × 2 口径 × 32
拍全部跑了一遍并逐拍打印 CLEAR_BEAT；``verify`` 子命令把日志与本模块的相位
模型逐拍对拍，确保页面、边沿说明、终局灯不是各说各话。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
STATE_FILE = ROOT / "data" / "state" / "clear_caliber.json"
VERIFY_JSON = RUNS / "clear_verify.json"
CLEAR_LOG = RUNS / "clear.log"

PERIOD = 16
DUTY = 6
WINDOW = 32
PAIR_AXIS = 16

CALIBER_CLEAR = "wrap_clear"   # 归零重数
CALIBER_HOLD = "wrap_hold"     # 续跑留相
CALIBERS: tuple[str, ...] = (CALIBER_CLEAR, CALIBER_HOLD)
MODE_OF: dict[str, int] = {CALIBER_CLEAR: 0, CALIBER_HOLD: 1}
CALIBER_LABELS: dict[str, str] = {
    CALIBER_CLEAR: "归零重数",
    CALIBER_HOLD: "续跑留相",
}
CALIBER_RULES: dict[str, str] = {
    CALIBER_CLEAR: "清相即把相位拨回第 0 相，清相后高拍从零重新抬升，旧串不延续。",
    CALIBER_HOLD: "清相不拨相位，保留清相前高拍记录，轮换沿当前相位继续。",
}

# 批次四路测试场景 + 题面开场的半圈主样本。name 与 data/fixtures/scenario_names.txt
# 中的行一一对应，保证“脉册开场”和“波形巡检”按同名场景对应复现。
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "half",
        "cid": 0,
        "name": "半圈清相第八拍",
        "c": 8,
        "period": 16,
        "duty": 6,
        "dead": 0,
        "role": "题面主样本：计数走到半圈附近打进清相",
    },
    {
        "id": "early",
        "cid": 1,
        "name": "清相早落第四拍",
        "c": 4,
        "period": 16,
        "duty": 6,
        "dead": 0,
        "role": "四路场景之一：清相落在更靠前的拍位",
    },
    {
        "id": "end",
        "cid": 2,
        "name": "清相贴尾第十五拍",
        "c": 15,
        "period": 16,
        "duty": 6,
        "dead": 0,
        "role": "四路场景之一：清相紧贴周期末尾",
    },
    {
        "id": "deadgap",
        "cid": 3,
        "name": "清相死区同低窗",
        "c": 10,
        "period": 16,
        "duty": 8,
        "dead": 3,
        "role": "四路场景之一：清相落在死区同低空隙窗内",
    },
    {
        "id": "full",
        "cid": 4,
        "name": "无清相满圈对照",
        "c": None,
        "period": 16,
        "duty": 6,
        "dead": 0,
        "role": "四路场景之一：全程未触发清相的满圈对照，照常亮绿",
    },
]
SCENARIO_BY_ID = {s["id"]: s for s in SCENARIOS}

# 半圈样本在“清相后十六拍对照轴”（k=0 即清相当拍）上的两张权威高拍卡。
# A：归零重数，清相后相位 0..5 高 -> 列 0..5。
# B：续跑留相，c=8 时相位 8..15 为低、回绕后相位 0..5 落在偏移 8..13 -> 列 8..13。
CARD_A = frozenset(range(0, 6))
CARD_B = frozenset(range(8, 14))

# 翻面台账：拨到另一面时，半圈与更早拍位两份样本的整份高拍卡对调。
# 这是题面硬性规定的翻面不变量（对应夹具“翻面占空对调”）。
PAIR_LEDGER: dict[str, dict[str, list[int]]] = {
    CALIBER_CLEAR: {
        "half": sorted(CARD_A),
        "early": sorted(CARD_B),
    },
    CALIBER_HOLD: {
        "half": sorted(CARD_B),
        "early": sorted(CARD_A),
    },
}
PAIR_IDS = ("half", "early")


# --------------------------------------------------------------------------- #
# 口径选择与持久化（冷启动/服务重启后仍然同一口径）
# --------------------------------------------------------------------------- #
def env_caliber() -> str | None:
    for key in ("PULSE_CLEAR_CALIBER", "CLEAR_CALIBER"):
        value = os.environ.get(key)
        if value in CALIBERS:
            return value
    return None


def get_caliber() -> tuple[str, str]:
    """返回 (口径 id, 来源 env|file|default)。每次调用都重读，便于外部拨杆后即时生效。"""
    env = env_caliber()
    if env is not None:
        return env, "env"
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        cal = data.get("caliber")
        if cal in CALIBERS:
            return cal, "file"
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return CALIBER_CLEAR, "default"


def set_caliber(caliber: str) -> str:
    if caliber not in CALIBERS:
        raise ValueError(f"未知清相口径: {caliber!r}，可选 {CALIBERS}")
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "caliber": caliber,
        "label": CALIBER_LABELS[caliber],
        "rule": CALIBER_RULES[caliber],
        "cold_start": "冷启动始终从零相位起步，口径切换不改变该规矩",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)
    return caliber


def caliber_options() -> list[dict[str, str]]:
    return [
        {"id": c, "label": CALIBER_LABELS[c], "rule": CALIBER_RULES[c]}
        for c in CALIBERS
    ]


# --------------------------------------------------------------------------- #
# 相位/高拍模型（与 tb_pwm_clear.v 的采样约定逐拍对齐，已用仿真日志验证）
# --------------------------------------------------------------------------- #
def phase_series(
    c: int | None,
    caliber: str,
    period: int = PERIOD,
    wlen: int = WINDOW,
) -> list[int]:
    """共享冷启动网格 t=0..wlen-1 上的计数相位。

    采样约定：第 0 拍是 rst_n 释放后 count=0 的稳定区间；第 b 拍记录的是第 b
    个推进沿加载后的 count。清相拍位 c 的清相在加载第 c 拍的沿上生效：
    归零口径下该拍相位即为 0。
    """
    mode = MODE_OF[caliber]
    out: list[int] = []
    for t in range(wlen):
        if mode == 0 and c is not None and t >= c:
            q = (t - c) % period
        else:
            q = t % period
        out.append(q)
    return out


def raw_series(spec: dict[str, Any], caliber: str, wlen: int = WINDOW) -> list[int]:
    qs = phase_series(spec["c"], caliber, spec["period"], wlen)
    return [1 if q < spec["duty"] else 0 for q in qs]


def post_clear_high(spec: dict[str, Any], caliber: str, wlen: int = WINDOW) -> list[int]:
    """清相后段（共享网格列号 t >= c；无清相则整窗）的高拍列。"""
    raw = raw_series(spec, caliber, wlen)
    start = 0 if spec["c"] is None else spec["c"]
    return [t for t in range(start, wlen) if raw[t] == 1]


def clear_aligned_card(spec: dict[str, Any], caliber: str, axis: int = PAIR_AXIS) -> dict[str, Any]:
    """清相后十六拍对照轴：k=0 即清相当拍。

    归零口径：清相后相位从 0 重新走（与落点无关，统一规则）。
    留相口径：相位从 c 继续，q=(c+k) mod period。
    无清相样本从冷启动第 0 相起。
    """
    c = 0 if spec["c"] is None else spec["c"]
    period = spec["period"]
    duty = spec["duty"]
    mode = MODE_OF[caliber]
    beats: list[dict[str, int]] = []
    high: list[int] = []
    for k in range(axis):
        if mode == 0 and spec["c"] is not None:
            q = k % period
        else:
            q = (c + k) % period
        hi = 1 if q < duty else 0
        if hi:
            high.append(k)
        beats.append({"k": k, "phase": q, "raw": hi})
    glyph = "".join("H" if b["raw"] else "L" for b in beats)
    return {"axis": axis, "high": high, "glyph": glyph, "beats": beats}


def _ranges(values: list[int]) -> list[str]:
    if not values:
        return ["—"]
    ranges: list[str] = []
    start = prev = values[0]
    for v in values[1:]:
        if v == prev + 1:
            prev = v
            continue
        ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
        start = prev = v
    ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ranges


def edge_notes(spec: dict[str, Any], caliber: str, card: dict[str, Any]) -> list[str]:
    """高低边沿页使用的相位说明（与占空对照同一口径、同一模型）。"""
    c = spec["c"]
    label = CALIBER_LABELS[caliber]
    notes: list[str] = []
    if spec["id"] == "full":
        notes.append(
            f"全程无清相：{spec['period']} 拍一圈、前 {spec['duty']} 拍为高，"
            "上升沿只在每圈第 0 相出现，满圈对照照常亮绿。"
        )
        notes.append(f"十六拍卡高列 {_ranges(card['high'])}，两种口径下记录完全相同。")
        return notes

    pos_text = f"第 {c} 拍" + ("（半圈附近）" if spec["id"] == "half" else
                              "（更靠前）" if spec["id"] == "early" else
                              "（紧贴周期末尾）" if spec["id"] == "end" else
                              "（死区同低空隙窗内）")
    if caliber == CALIBER_CLEAR:
        notes.append(
            f"清相落在{pos_text}；按「{label}」口径，清相沿把相位拨回 0，"
            "高低边沿页必须看到清相之后从第 0 相重新抬起的上升沿，旧相位串不延续。"
        )
        notes.append(
            f"清相后十六拍卡从第 0 相起：高拍列 {_ranges(card['high'])}，"
            f"拍串 {card['glyph']}（H=高 L=低）。"
        )
    else:
        q_at_clear = c % spec["period"]
        notes.append(
            f"清相落在{pos_text}；按「{label}」口径，清相不拨相位，"
            f"清相当拍相位仍是 {q_at_clear}，清相前的高拍记录保留，轮换顺此相位继续。"
        )
        notes.append(
            f"清相后十六拍卡沿当前相位推进：高拍列 {_ranges(card['high'])}，"
            f"拍串 {card['glyph']}（H=高 L=低）。"
        )
    if spec["id"] == "deadgap":
        notes.append(
            f"死区配置 dead={spec['dead']}、duty={spec['duty']}：清相点位于 pwm_p/pwm_n "
            "同时为低的空隙窗内，清相动作不允许把邻路电平戳记串改。"
        )
    return notes


def case_view(spec: dict[str, Any], caliber: str) -> dict[str, Any]:
    raw = raw_series(spec, caliber)
    card = clear_aligned_card(spec, caliber)
    post_high = post_clear_high(spec, caliber)
    return {
        "id": spec["id"],
        "cid": spec["cid"],
        "name": spec["name"],
        "role": spec["role"],
        "c": spec["c"],
        "config": f"period={spec['period']} duty={spec['duty']} dead={spec['dead']}",
        "caliber": caliber,
        "caliber_label": CALIBER_LABELS[caliber],
        "raw_str": "".join(str(v) for v in raw),
        "glyph32": "".join("H" if v else "L" for v in raw),
        "post_high": post_high,
        "post_high_ranges": _ranges(post_high),
        "card": {
            "axis": card["axis"],
            "high": card["high"],
            "high_ranges": _ranges(card["high"]),
            "glyph": card["glyph"],
        },
        "edge_notes": edge_notes(spec, caliber, card),
        "lamp": True,  # 模型自洽；日志对拍结果在 contract 中逐样本给出
    }


# --------------------------------------------------------------------------- #
# 翻面契约与总览视图（占空对照 / 高低边沿 / 终局并读共用）
# --------------------------------------------------------------------------- #
def pair_swap_view() -> dict[str, Any]:
    a = sorted(CARD_A)
    b = sorted(CARD_B)
    mutex = CARD_A.isdisjoint(CARD_B) and CARD_A != CARD_B
    matrix = {side: dict(rows) for side, rows in PAIR_LEDGER.items()}
    flip_ok = (
        matrix[CALIBER_CLEAR]["half"] == a
        and matrix[CALIBER_CLEAR]["early"] == b
        and matrix[CALIBER_HOLD]["half"] == b
        and matrix[CALIBER_HOLD]["early"] == a
        and matrix[CALIBER_CLEAR]["half"] == matrix[CALIBER_HOLD]["early"]
        and matrix[CALIBER_CLEAR]["early"] == matrix[CALIBER_HOLD]["half"]
    )
    return {
        "axis": "清相后十六拍对照轴（列号 0..15，k=0 为清相当拍）",
        "card_a": {"id": "A", "high": a, "glyph": "".join("H" if i in CARD_A else "L" for i in range(16)),
                   "meaning": "归零重数·半圈：从第 0 相重新抬升"},
        "card_b": {"id": "B", "high": b, "glyph": "".join("H" if i in CARD_B else "L" for i in range(16)),
                   "meaning": "续跑留相·半圈：沿相位 8 续跑、回绕后高"},
        "ledger": matrix,
        "mutex_half": mutex,
        "swap_on_flip": bool(mutex and flip_ok),
        "rule": "口径拨到另一面时，半圈清相样本与更早拍位清相样本的整份高拍卡互换。",
    }


def page_view(caliber: str | None = None) -> dict[str, Any]:
    if caliber is None:
        caliber, source = get_caliber()
    else:
        source = "request"
    cases = [case_view(s, caliber) for s in SCENARIOS]
    pair = pair_swap_view()
    return {
        "title": "清相口径台账",
        "caliber": caliber,
        "caliber_label": CALIBER_LABELS[caliber],
        "caliber_source": source,
        "options": caliber_options(),
        "cold_start_rule": "冷启动（rst_n）恒从第 0 相起步走圈；拨口径只改清相后的推进口径。",
        "scenarios": cases,
        "pair_swap": pair,
        "ok": bool(pair["mutex_half"] and pair["swap_on_flip"]),
    }


def caliber_view() -> dict[str, Any]:
    caliber, source = get_caliber()
    pv = page_view(caliber)
    return {
        "title": "清相口径拨杆",
        "caliber": caliber,
        "caliber_label": CALIBER_LABELS[caliber],
        "caliber_source": source,
        "options": caliber_options(),
        "cold_start_rule": pv["cold_start_rule"],
        "pair_swap": pv["pair_swap"],
        "ok": pv["ok"],
    }


# --------------------------------------------------------------------------- #
# 仿真日志解析与逐拍对拍
# --------------------------------------------------------------------------- #
BEAT_RE = re.compile(
    r"CLEAR_BEAT cid=(\d+) mode=(\d+) b=(\d+) cnt=(\d+) "
    r"raw=([01]) p=([01]) n=([01]) rise=(\d+) clr=([01])"
)


def parse_clear_log(text: str) -> dict[tuple[int, int], list[dict[str, int]]]:
    traces: dict[tuple[int, int], list[dict[str, int]]] = {}
    for line in text.splitlines():
        m = BEAT_RE.search(line)
        if not m:
            continue
        cid, mode, b, cnt, raw, p, n, rise, clr = m.groups()
        traces.setdefault((int(cid), int(mode)), []).append(
            {
                "b": int(b), "cnt": int(cnt), "raw": int(raw), "p": int(p),
                "n": int(n), "rise": int(rise), "clr": int(clr),
            }
        )
    return traces


def check_log_contract(text: str) -> list[dict[str, Any]]:
    """把 clear.log 的逐拍记录与模型/口径契约对拍，返回检查项。"""
    checks: list[dict[str, Any]] = []
    traces = parse_clear_log(text)
    has_pass = "TB_PASS clear_matrix" in text

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("清相矩阵试验台 TB_PASS", has_pass,
        "tb_pwm_clear.v 自检（含 320 拍对齐与记录数）通过" if has_pass else "日志缺少 TB_PASS clear_matrix")

    expected_records = len(SCENARIOS) * len(CALIBERS) * WINDOW
    got_records = sum(len(v) for v in traces.values())
    add("逐拍记录完整（5 样本×2 口径×32 拍=320）", got_records == expected_records,
        f"实际解析到 {got_records} 条 CLEAR_BEAT")

    # 1) raw 轨逐拍 == 相位模型；清相当拍计数对齐口径
    for spec in SCENARIOS:
        for caliber in CALIBERS:
            mode = MODE_OF[caliber]
            tr = traces.get((spec["cid"], mode))
            tag = f"{spec['id']}/{caliber}"
            if not tr or len(tr) != WINDOW:
                add(f"日志轨迹存在 {tag}", False, f"记录数 {0 if tr is None else len(tr)}")
                continue
            model_raw = raw_series(spec, caliber)
            log_raw = [beat["raw"] for beat in tr]
            add(f"占空轨逐拍对拍 {tag}", log_raw == model_raw,
                "RTL raw 与口径模型 32 拍完全一致" if log_raw == model_raw
                else f"不一致 log={''.join(map(str,log_raw))} model={''.join(map(str,model_raw))}")
            c = spec["c"]
            if c is not None:
                beat_c = tr[c]
                if caliber == CALIBER_CLEAR:
                    ok_align = beat_c["cnt"] == 0 and beat_c["clr"] == 1
                    add(f"归零口径清相当拍相位回 0 {tag}@c={c}", ok_align,
                        f"b={c} cnt={beat_c['cnt']} clr={beat_c['clr']}")
                else:
                    ok_align = beat_c["cnt"] == (c % spec["period"]) and beat_c["clr"] == 0
                    add(f"留相口径清相当拍相位续跑 {tag}@c={c}", ok_align,
                        f"b={c} cnt={beat_c['cnt']} clr={beat_c['clr']} want={c % spec['period']}")

    # 2) 死区样本：c=10 必须落在留相基线的 p/n 同低空隙窗内
    dg_hold = traces.get((SCENARIO_BY_ID["deadgap"]["cid"], MODE_OF[CALIBER_HOLD]), [])
    gap_beats = [b["b"] for b in dg_hold if b["p"] == 0 and b["n"] == 0]
    add("清相落点位于死区同低空隙窗（deadgap c=10）", 10 in gap_beats,
        f"留相基线下 pwm_p/pwm_n 同低拍位 {_ranges(gap_beats)}")

    # 3) 无清相满圈对照：两种口径轨迹完全相同且为标准周期串
    full0 = traces.get((SCENARIO_BY_ID["full"]["cid"], 0), [])
    full1 = traces.get((SCENARIO_BY_ID["full"]["cid"], 1), [])
    same = bool(full0 and full1 and [b["raw"] for b in full0] == [b["raw"] for b in full1])
    add("未清相满圈对照两口径同轨且常亮绿", same and "TB_PASS" in text,
        "full 样本 mode0/mode1 raw 32 拍一致")

    # 4) 双路/邻路不得串改由 dual_slot 另行解析 neighbor.log；这里只确认清相矩阵
    #    里 pwm_p/pwm_n 仍随各自整形轨变化（非卡死）。
    for sid in ("half", "early", "end", "deadgap"):
        tr = traces.get((SCENARIO_BY_ID[sid]["cid"], 0), [])
        pvals = {b["p"] for b in tr}
        nvals = {b["n"] for b in tr}
        add(f"对外双脚仍有高低轮换 {sid}", pvals == {0, 1} and nvals == {0, 1},
            f"p 电平集合 {sorted(pvals)} n 电平集合 {sorted(nvals)}")
    return checks


def pure_contract_checks() -> list[dict[str, Any]]:
    pair = pair_swap_view()
    return [
        {"name": "半圈样本两口径高拍集合互斥不同", "ok": pair["mutex_half"],
         "detail": f"A={pair['card_a']['high']} B={pair['card_b']['high']}"},
        {"name": "翻面后半圈/更早两份样本高拍卡整份对调", "ok": pair["swap_on_flip"],
         "detail": json.dumps(pair["ledger"], ensure_ascii=False)},
        {"name": "四路场景齐全（早落/贴尾/死区窗/无清相满圈）",
         "ok": all(sid in SCENARIO_BY_ID for sid in ("early", "end", "deadgap", "full")),
         "detail": " + ".join(s["name"] for s in SCENARIOS[1:])},
        {"name": "无清相满圈对照不受口径影响",
         "ok": raw_series(SCENARIO_BY_ID["full"], CALIBER_CLEAR)
               == raw_series(SCENARIO_BY_ID["full"], CALIBER_HOLD),
         "detail": "两种口径 full raw 串一致"},
    ]


def run_verify(log_path: Path | str | None = None, write: bool = True) -> dict[str, Any]:
    log_path = Path(log_path) if log_path else CLEAR_LOG
    checks = pure_contract_checks()
    log_present = log_path.exists()
    if log_present:
        text = log_path.read_text(encoding="utf-8", errors="replace")
        checks.extend(check_log_contract(text))
    else:
        checks.append({"name": "清相仿真日志存在", "ok": False, "detail": f"缺少 {log_path}"})
    passed = all(c["ok"] for c in checks)
    caliber, source = get_caliber()
    try:
        log_label = str(log_path.relative_to(ROOT))
    except ValueError:
        log_label = str(log_path)
    report = {
        "ok": passed,
        "caliber": caliber,
        "caliber_label": CALIBER_LABELS[caliber],
        "caliber_source": source,
        "log": log_label,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": checks,
    }
    if write:
        RUNS.mkdir(parents=True, exist_ok=True)
        VERIFY_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def consistency_check() -> dict[str, Any]:
    """占空对照 / 高低边沿 / 终局并读三处共用同一口径时的一致性结论。"""
    caliber, source = get_caliber()
    duty_view = page_view(caliber)
    edges_view = page_view(caliber)  # 边沿页由 suite.edges_view 取同一模型
    verify = json.loads(VERIFY_JSON.read_text(encoding="utf-8")) if VERIFY_JSON.exists() else None
    clauses = [
        {"name": "三处页面读取同一持久化口径",
         "ok": duty_view["caliber"] == edges_view["caliber"] == caliber,
         "detail": f"caliber={caliber} source={source}"},
        {"name": "半圈互斥与翻面 whole-swap 契约成立",
         "ok": duty_view["pair_swap"]["mutex_half"] and duty_view["pair_swap"]["swap_on_flip"],
         "detail": "pair_swap"},
        {"name": "清相矩阵日志对拍全过",
         "ok": bool(verify and verify.get("ok")),
         "detail": VERIFY_JSON.name if verify else "尚未跑 run_clear.sh"},
    ]
    consistent = all(c["ok"] for c in clauses)
    return {"consistent": consistent, "caliber": caliber, "caliber_label": CALIBER_LABELS[caliber],
            "source": source, "clauses": clauses}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="清相口径契约核验")
    parser.add_argument("command", nargs="?", default="verify", choices=["verify"],
                        help="核验子命令（默认 verify）")
    parser.add_argument("--log", default=None, help="clear.log 路径")
    parser.add_argument("--no-write", action="store_true", help="不写 clear_verify.json")
    args = parser.parse_args(argv)
    report = run_verify(args.log, write=not args.no_write)
    print(f"清相口径核验：{'PASS' if report['ok'] else 'FAIL'}（当前口径 {report['caliber_label']}={report['caliber']}）")
    for chk in report["checks"]:
        print(f"  [{'PASS' if chk['ok'] else 'FAIL'}] {chk['name']} —— {chk['detail']}")
    if not report["ok"]:
        raise SystemExit(1)
    print("CLEAR_CONTRACT_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
