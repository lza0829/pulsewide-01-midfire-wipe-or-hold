from __future__ import annotations

import json
import subprocess
from pathlib import Path

from harness import clear_phase, dual_slot, synth_parse, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

_NOISE = (
    "TB_PASS",
    "TB_FAIL",
    "SIM_PASS",
    "SIM_FAIL",
    "SYNTH_PASS",
    "CONJ_PASS",
    "HOOKS_PASS",
    "CLEAR_SCRIPT_PASS",
    "NEIGHBOR_SCRIPT_PASS",
    "CLEAR_CONTRACT_PASS",
    "NEIGHBOR_CONTRACT_PASS",
    "Yosys",
    "End of script",
    "Time spent",
    "Logfile hash",
    "CPU:",
    "MEM:",
    "$ne",
    "$not",
    "$reduce",
    "$sub",
    "opt_merge",
    "opt_expr",
    "Number of ",
    "Executing ",
    "Printing ",
    "Removed ",
    "Wire ",
    "Module ",
    "Dumping ",
    "Generating ",
)


def _run(script: str) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def _clean_lines(log: str, fallback: list[str]) -> list[str]:
    """只留可读短句；丢掉仿真/综合工具原文与结构包痕迹。"""
    raw_prefixes = ("NEIGH_BEAT", "CLEAR_BEAT", "VCD", "LXT", "$dump", "```")
    out: list[str] = []
    for ln in (log or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in "{[":
            continue
        if s.startswith(("     $", "$")):
            continue
        if s.startswith(raw_prefixes):
            continue
        if any(tok in s for tok in _NOISE):
            continue
        if "=" in s and any(k in s for k in ("period", "duty", "expect_")):
            # 设定行留给表格，不进正文行
            continue
        out.append(s)
    return out[-6:] if out else list(fallback)


def _caliber_lines(pv: dict) -> list[str]:
    pair = pv["pair_swap"]
    return [
        f"当前清相口径：{pv['caliber_label']}（{pv['caliber']}，来源 {pv['caliber_source']}）；"
        f"冷启动恒从零相位起步。",
        f"半圈样本两口径高拍卡互斥：A={pair['card_a']['high']} / B={pair['card_b']['high']}。",
        "翻面台账已对调："
        f"归零侧 半圈{pair['ledger']['wrap_clear']['half']}·更早{pair['ledger']['wrap_clear']['early']}；"
        f"留相侧 半圈{pair['ledger']['wrap_hold']['half']}·更早{pair['ledger']['wrap_hold']['early']}。",
    ]


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    clear_names = [s["name"] for s in clear_phase.SCENARIOS]
    return {
        "title": "脉册开场",
        "summary": f"已装夹具 {len(names)} 套，覆盖占空、死区、中途改册、清相两口径四路、双路与合装",
        "lines": [
            "本册主骨是周期占空与死区，不是片选移位，也不是起止位成帧。",
            "夹具只作现象样本；通关要仿真、综合晒单与页面对拍同时站住。",
            "本批补齐清相四路：更早拍位、紧贴周期末尾、死区同低窗、无清相满圈对照；"
            "另含半圈主样本与翻面占空对调。",
            "四路场景在本页名册与波形巡检页按同名一一对应复现。",
        ],
        "table": {
            "headers": ["序号", "夹具"],
            "rows": [[str(i), n] for i, n in enumerate(names, 1)],
        },
        "clear_names": clear_names,
        "ok": True,
    }


def period_view() -> dict:
    return {
        "title": "周期刻度",
        "summary": "一圈从零数到期末再回绕",
        "lines": [
            "周期长度决定高低轮换的一圈有多长。",
            "改周期听边由策略空桩决定，题面不点名路径。",
        ],
        "table": {
            "headers": ["刻度", "对外观感"],
            "rows": [["回绕", "期末回到起点"], ["使能", "关掉则停在原地"],
                     ["清相", "归零口径拨回零相；留相口径顺当前相位继续"]],
        },
        "ok": True,
    }


def run_duty() -> dict:
    ok, log = _run("run_duty.sh")
    pv = clear_phase.page_view()
    lines = _clean_lines(
        log,
        ["高电平拍数已与设定对上"] if ok else ["占空高拍数未对上设定"],
    )
    lines = [*_caliber_lines(pv), *lines]
    rows = duty_table_rows()
    # 清相五路当前口径的清相后十六拍卡，直接进占空对照表
    for case in pv["scenarios"]:
        rows.append([
            f"清相·{case['name']}",
            f"{case['caliber_label']} 拍卡 {case['card']['glyph']} "
            f"高列 {case['card']['high_ranges']}",
        ])
    return {
        "title": "占空对照",
        "summary": "占空夹具已跑通，清相后高拍按当前口径统一出账" if ok else "占空对照未过",
        "lines": lines,
        "table": {"headers": ["设定", "说明"], "rows": rows},
        "caliber": pv["caliber"],
        "caliber_label": pv["caliber_label"],
        "clear": pv,
        "ok": ok and pv["ok"],
    }


def duty_table_rows() -> list[list[str]]:
    from harness import duty_table
    return duty_table.duty_rows()


def edges_view() -> dict:
    pv = clear_phase.page_view()
    lines: list[str] = []
    rows: list[list[str]] = []
    for case in pv["scenarios"]:
        lines.extend(f"【{case['name']}·{case['caliber_label']}】{note}" for note in case["edge_notes"])
        rows.append([
            case["name"],
            "无清相" if case["c"] is None else f"第 {case['c']} 拍",
            case["card"]["glyph"],
            case["edge_notes"][0],
        ])
    return {
        "title": "高低边沿",
        "summary": f"高脚与低脚对外可核，死区时可同低；相位说明跟随当前口径「{pv['caliber_label']}」",
        "lines": [
            "上升沿会记一记戳。",
            "死区空隙里高低可以同时安静。",
            *lines,
        ],
        "table": {
            "headers": ["场景", "清相拍位", "清相后十六拍 H/L", "相位说明"],
            "rows": rows,
        },
        "caliber": pv["caliber"],
        "caliber_label": pv["caliber_label"],
        "clear": pv,
        "ok": True,
    }


def run_dead() -> dict:
    ok, log = _run("run_dead.sh")
    return {
        "title": "死区空隙",
        "summary": "死区夹具已跑通" if ok else "死区空隙未过",
        "lines": _clean_lines(
            log,
            ["高低同低的空隙拍数已核"] if ok else ["死区空隙拍数未核过"],
        ),
        "table": {"headers": ["设定", "说明"], "rows": duty_table_dead()},
        "ok": ok,
    }


def duty_table_dead() -> list[list[str]]:
    from harness import duty_table
    return duty_table.dead_rows()


def run_mid() -> dict:
    ok, log = _run("run_mid.sh")
    return {
        "title": "中途改册",
        "summary": "中途改册激励已跑通" if ok else "中途改册未过",
        "lines": _clean_lines(
            log,
            ["中途改动已按激励走完一圈"] if ok else ["中途改册激励未过"],
        ),
        "ok": ok,
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    log_check = dual_slot.verify_neighbor_log()
    ok = ok_n and probe["ok"] and log_check["ok"]
    key_checks = [c for c in log_check["checks"] if c["name"] in (
        "甲路 a_seen 只跟随 pwm_p（允许一拍延迟）",
        "乙路 b_seen 只跟随 pwm_n（允许一拍延迟）",
        "上升沿戳记与 pwm_p 抬升一致",
    )]
    lines = [
        f"甲路私有读：{' '.join(probe['a'])}",
        f"乙路私有读：{' '.join(probe['b'])}",
        f"双线程并发重读 {probe['rounds']} 轮：{'序列各自独立无串扰' if probe['stress_ok'] else '发生串扰'}",
        *[f"{'通过' if c['ok'] else '未过'}：{c['name']}（{c['detail']}）" for c in key_checks],
        *_clean_lines(log, ["双路激励已分开核对"] if ok_n else ["双路激励未过"]),
    ]
    return {
        "title": "双路旁听",
        "summary": ("甲乙两路私有标记与邻路波形记录分开核对、无串改" if ok
                    else "双路旁听未过：可能一侧空一侧满或序列串改"),
        "lines": lines,
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["激励脚本", "通过" if ok_n else "失败"],
                ["私有标记并发读", "分开" if probe["ok"] else "串了"],
                ["甲路跟 pwm_p", "通过" if any(c["ok"] and c["name"].startswith("甲路") for c in log_check["checks"]) else "失败"],
                ["乙路跟 pwm_n", "通过" if any(c["ok"] and c["name"].startswith("乙路") for c in log_check["checks"]) else "失败"],
                ["清相钩联动", "已接通（见终局并读清相核验）"],
            ],
        },
        "ok": ok,
    }


def batch_view() -> dict:
    ok, log = _run("run_batch.sh")
    return {
        "title": "合装名册",
        "summary": "合装基线已跑" if ok else "合装名册未过",
        "lines": _clean_lines(
            log,
            ["合装名册基线已齐"] if ok else ["合装名册基线未过"],
        ),
        "ok": ok,
    }


def wave_view() -> dict:
    ok_sim, log = _run("run_sim.sh")
    # 波形巡检页同时复现清相四路矩阵（独立于综合晒单的一项核验）
    ok_clear, clear_log = _run("run_clear.sh")
    verify = clear_phase.run_verify()
    rows = wave_parse.scenario_rows()
    clear_rows = [r for r in rows if int(r[0]) >= 25 or any(n in r[1] for n in
                  ("半圈清相", "清相早落", "清相贴尾", "清相死区", "无清相满圈"))]
    lines = _clean_lines(
        log,
        ["基线高低轮换已能对上夹具"] if ok_sim else ["基线波形巡检未过"],
    )
    lines.append(
        f"清相四路波形复现：{'全部可核' if ok_clear and verify['ok'] else '存在未过项'}；"
        f"清相契约 {sum(1 for c in verify['checks'] if c['ok'])}/{len(verify['checks'])} 项通过。"
    )
    for r in clear_rows:
        lines.append(f"场景 {r[0]}《{r[1]}》状态：{r[2]}")
    return {
        "title": "波形巡检",
        "summary": "基线波形与清相四路均已绿" if ok_sim and ok_clear and verify["ok"] else "波形巡检未过",
        "lines": lines,
        "table": {
            "headers": ["序号", "夹具", "状态"],
            "rows": rows,
        },
        "ok": ok_sim and ok_clear and verify["ok"],
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    st = synth_parse.synth_status()
    clean = ok and not st["latch_hit"]
    return {
        "title": "综合晒单",
        "summary": "综合无锁存痕迹，独立核验过关" if clean else "综合晒单未过或仍见锁存痕迹",
        "lines": st["lines"]
        or _clean_lines(
            log,
            ["综合晒单已干净"] if clean else ["综合晒单仍见异常"],
        ),
        "ok": clean,
        "independent_check": "波形巡检与综合晒单是两项独立核验，互不替代",
    }


def run_clear_view() -> dict:
    ok, log = _run("run_clear.sh")
    report = clear_phase.run_verify()
    pv = clear_phase.page_view()
    failed = [c for c in report["checks"] if not c["ok"]]
    lines = [
        f"清相矩阵脚本：{'通过' if ok else '失败'}；契约核验 {len(report['checks']) - len(failed)}/{len(report['checks'])} 项。",
        *_caliber_lines(pv),
    ]
    lines.extend(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']}：{c['detail']}"
                 for c in report["checks"] if not c["ok"])
    rows = [[c["name"], "通过" if c["ok"] else "未过", c["detail"][:80]] for c in report["checks"]]
    return {
        "title": "清相口径核验",
        "summary": ("清相两口径四路矩阵与翻面对调全部成立" if ok and report["ok"]
                    else "清相口径核验存在未过项"),
        "lines": lines,
        "table": {"headers": ["核验项", "结果", "明细"], "rows": rows},
        "caliber": pv["caliber"],
        "caliber_label": pv["caliber_label"],
        "clear": pv,
        "verify": report,
        "ok": ok and report["ok"],
    }


def clear_caliber_view() -> dict:
    return clear_phase.caliber_view()


def set_clear_caliber(payload: dict) -> dict:
    caliber = (payload or {}).get("caliber")
    clear_phase.set_caliber(caliber)
    return clear_phase.caliber_view()


def run_suite() -> dict:
    ok_c, _log_c = _run("run_conj.sh")
    ok_h, _log_h = _run("run_hooks.sh")
    cons = clear_phase.consistency_check()
    ok = ok_c and ok_h and cons["consistent"]
    pv = clear_phase.page_view(cons["caliber"])
    lines = [
        "波形与综合合取已齐" if ok_c else "波形与综合合取未齐",
        "中途、双路与清相钩子已核" if ok_h else "中途/双路/清相钩子未核齐",
        wave_parse.sim_banner(),
        f"终局口径紧贴：{cons['caliber_label']}（{cons['caliber']}，来源 {cons['source']}）；"
        "冷启动后新进程读到的仍是同一口径。",
        f"三处同口径：{'一致' if cons['consistent'] else '各说各话'}——"
        + "；".join(f"{c['name']}={'过' if c['ok'] else '不过'}" for c in cons["clauses"]),
    ]
    return {
        "title": "终局并读",
        "summary": "仿真/综合合取、清相钩与双路钩、三页同口径全部齐备，终局灯亮绿"
        if ok else "终局并读未齐：合取/钩子/口径一致性存在缺口",
        "lines": lines,
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["波形与综合合取（run_conj）", "通过" if ok_c else "失败"],
                ["中途/双路/清相钩子（run_hooks）", "通过" if ok_h else "失败"],
                ["清相口径", f"{cons['caliber_label']} {cons['caliber']}"],
                ["占空对照/边沿说明/终局灯同口径", "一致" if cons["consistent"] else "不一致"],
                ["半圈互斥 + 翻面整份对调", "成立" if pv["pair_swap"]["swap_on_flip"] else "不成立"],
                ["波形条幅", wave_parse.sim_banner()],
            ],
        },
        "caliber": cons["caliber"],
        "caliber_label": cons["caliber_label"],
        "consistency": cons,
        "clear": pv,
        "ok": ok,
    }


def guide_view() -> dict:
    return {
        "title": "入门导读",
        "summary": "先看脉册夹具，再拨清相口径看占空/边沿，然后跑波形与综合，最后看终局并读",
        "lines": [
            "本观测面只给可读摘要和表格，不展示原始结构包。",
            "主骨是脉宽发生：周期、占空、死区；不要做成片选移位或起止位成帧。",
            "题面只写现象与合取终点，不点名空桩目录。",
            "清相口径有两面：归零重数（wrap_clear）与续跑留相（wrap_hold）；"
            "拨到另一面时半圈与更早拍位两份样本的高拍卡整份对调，选择会落盘，冷启动后保持。",
            "波形巡检与综合晒单是两项独立核验，必须各自亮绿，不能互相替代。",
        ],
        "ok": True,
    }
