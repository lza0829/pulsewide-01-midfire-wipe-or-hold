from __future__ import annotations

import json
from pathlib import Path

from harness import clear_phase

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def sim_banner() -> str:
    p = RUNS / "sim.log"
    if not p.exists():
        return "尚未跑波形巡检"
    text = p.read_text(encoding="utf-8", errors="replace")
    if "TB_PASS" in text:
        return "波形巡检已绿"
    return "波形巡检未过"


def _clear_status_by_name() -> dict[str, str]:
    """五个清相场景按 clear_verify.json 的逐项对拍结果给状态。"""
    status: dict[str, str] = {}
    report_path = RUNS / "clear_verify.json"
    report = None
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            report = None
    checks = {c["name"]: c for c in (report or {}).get("checks", [])}
    for spec in clear_phase.SCENARIOS:
        tag_clear = f"占空轨逐拍对拍 {spec['id']}/wrap_clear"
        tag_hold = f"占空轨逐拍对拍 {spec['id']}/wrap_hold"
        c_ok = checks.get(tag_clear, {}).get("ok")
        h_ok = checks.get(tag_hold, {}).get("ok")
        if report is None:
            status[spec["name"]] = "清相待跑"
        elif c_ok and h_ok:
            ctext = "无清相" if spec["c"] is None else f"第{spec['c']}拍"
            status[spec["name"]] = f"清相已复现（落点{ctext}，双口径对拍绿）"
        elif c_ok is False or h_ok is False:
            status[spec["name"]] = "清相对拍未过"
        else:
            status[spec["name"]] = "清相待跑"
    return status


def scenario_rows() -> list[list[str]]:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    sim_ok = "已绿" in sim_banner()
    clear_status = _clear_status_by_name()
    rows: list[list[str]] = []
    for i, n in enumerate(names, 1):
        if n in clear_status:
            state = clear_status[n]
        else:
            state = "可核" if sim_ok else "待跑"
        rows.append([str(i), n, state])
    return rows
