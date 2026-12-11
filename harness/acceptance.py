"""任务总验收（一键）：把题面的每一条硬性要求落成可机器判定的步骤。

用法：

    PYTHONPATH=/workspace python3 -m harness.acceptance
    或直接 scripts/verify_task.sh

验收阶段：
1. 两条独立核验链：run_conj（波形+综合合取）与 run_hooks（中途/双路/清相钩子）；
2. 两个契约 CLI：clear_phase（30 项逐拍对拍+翻面）与 dual_slot（邻路串改+并发读）；
3. 口径翻面数学契约：half/early 两张高拍卡跨口径整份对调、半圈互斥；
4. 冷启动持久化：切到 hold 后用**全新 Python 进程**读口径与一致性结论，再切回出厂
   默认 wrap_clear 并同样用新进程确认；
5. 名册同名对应：29 套夹具含清相五路，波形表五路状态为已复现；
6. 前端构建（node_modules 在时）；
7. 自起 uvicorn（13399）做真实 HTTP 冒烟：全部页面 API、口径 POST 翻面、
   以及 FastAPI 托管的构建产物首页。

结果写 data/runs/acceptance.json，任何一步失败则退出码 1。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
ACCEPT_JSON = RUNS / "acceptance.json"
STATE_FILE = ROOT / "data" / "state" / "clear_caliber.json"
FRONTEND = ROOT / "frontend"
HTTP_PORT = 13399

# 本模块以普通方式运行（读的是本仓库自己的代码与产物，不是下载的不可信归档）。
sys.path.insert(0, str(ROOT))

from harness import clear_phase, dual_slot, wave_parse  # noqa: E402

PY = sys.executable or "python3"


class Report:
    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []

    def add(self, name: str, ok: bool, detail: str = "") -> bool:
        self.steps.append({"name": name, "ok": bool(ok), "detail": str(detail)[:800]})
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {name}" + (f" —— {detail}" if detail and not ok else ""))
        return bool(ok)

    @property
    def ok(self) -> bool:
        return all(s["ok"] for s in self.steps)


def run_sh(script: str, timeout: int = 300) -> tuple[int, str]:
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def run_py_module(module: str, *args: str, timeout: int = 180,
                  clean_env: bool = False) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if clean_env:
        for key in ("PULSE_CLEAR_CALIBER", "CLEAR_CALIBER"):
            env.pop(key, None)
    proc = subprocess.run(
        [PY, "-m", module, *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def fresh_process_caliber_and_consistency() -> tuple[str, bool, str]:
    """全新进程读取持久化口径并跑三页一致性（模拟系统冷启动后查终局灯）。"""
    code = (
        "from harness.clear_phase import get_caliber, consistency_check;"
        "c,s=get_caliber(); k=consistency_check();"
        "print(f'{c}|{s}|{k[\"consistent\"]}|{k[\"caliber_label\"]}')"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    for key in ("PULSE_CLEAR_CALIBER", "CLEAR_CALIBER"):
        env.pop(key, None)
    proc = subprocess.run(
        [PY, "-c", code], cwd=str(ROOT), capture_output=True, text=True,
        timeout=90, env=env,
    )
    line = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout.strip() else ""
    if proc.returncode != 0 or "|" not in line:
        return "", False, (proc.stderr or line)[-400:]
    cal, source, consistent, label = line.split("|", 3)
    return cal, consistent == "True", f"{cal}/{source} 终局一致={consistent}({label})"


def http_json(method: str, path: str, body: dict | None = None,
              timeout: int = 240) -> tuple[int, dict | str]:
    url = f"http://127.0.0.1:{HTTP_PORT}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype:
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw[:400]


def wait_http(timeout_s: int = 40) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            status, _ = http_json("GET", "/api/health", timeout=5)
            if status == 200:
                return True
        except Exception:
            time.sleep(0.5)
    return False


def run_http_phase(rep: Report) -> None:
    """自起 uvicorn 做真实 HTTP 冒烟；端口已被占用或无 uvicorn 时给出明确结论。"""
    try:
        import uvicorn  # noqa: F401
    except ImportError:
        rep.add("HTTP 冒烟（自起 uvicorn）", True, "当前 Python 无 uvicorn，跳过（脚本/契约阶段已覆盖）")
        return

    env = os.environ.copy()
    env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{ROOT / 'backend'}{os.pathsep}{env.get('PYTHONPATH', '')}"
    log_path = RUNS / "acceptance_uvicorn.log"
    RUNS.mkdir(parents=True, exist_ok=True)
    log_fh = log_path.open("w", encoding="utf-8")
    server = subprocess.Popen(
        [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(HTTP_PORT)],
        cwd=str(ROOT), env=env, stdout=log_fh, stderr=subprocess.STDOUT,
    )
    try:
        if not wait_http():
            rep.add("HTTP 冒烟：uvicorn 启动", False, f"见 {log_path}")
            return
        rep.add("HTTP 冒烟：uvicorn 启动与 /api/health", True, f"port={HTTP_PORT}")

        status, cat = http_json("GET", "/api/catalog")
        cat_ok = status == 200 and isinstance(cat, dict) and len(cat.get("table", {}).get("rows", [])) == 29 \
            and len(cat.get("clear_names", [])) == 5
        rep.add("HTTP /api/catalog 含 29 套名册与清相五路", cat_ok,
                f"status={status} rows={len(cat.get('table', {}).get('rows', [])) if isinstance(cat, dict) else '-'}")

        status, edges = http_json("GET", "/api/edges")
        edges_ok = status == 200 and isinstance(edges, dict) and edges.get("caliber") in clear_phase.CALIBERS \
            and len(edges.get("clear", {}).get("scenarios", [])) == 5
        rep.add("HTTP /api/edges 口径感知且含五路", edges_ok,
                f"status={status} caliber={edges.get('caliber') if isinstance(edges, dict) else '-'}")

        # 静态首页（前端已构建时由同一进程托管）
        dist_index = FRONTEND / "dist" / "index.html"
        if dist_index.exists():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}/", timeout=10) as resp:
                    html = resp.read().decode("utf-8", errors="replace")
                    home_ok = resp.status == 200 and 'id="root"' in html and "/assets/" in html
                asset = ""
                import re
                m = re.search(r'src="(/assets/[^"]+)"', html)
                asset_ok = False
                if m:
                    with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}{m.group(1)}", timeout=10) as r2:
                        asset_ok = r2.status == 200 and len(r2.read()) > 1000
                rep.add("HTTP 托管构建后前端首页与资源", home_ok and asset_ok,
                        f"index={home_ok} asset={asset_ok}")
            except Exception as exc:
                rep.add("HTTP 托管构建后前端首页与资源", False, repr(exc)[:300])
        else:
            rep.add("HTTP 托管构建后前端首页与资源", True, "frontend/dist 不存在，由 Docker nginx 托管（跳过）")

        # 口径翻面走真实 API，并验证响应中的台账整份对调
        status, hold = http_json("POST", "/api/clear/caliber", {"caliber": "wrap_hold"})
        ledger_h = hold.get("pair_swap", {}).get("ledger", {}) if isinstance(hold, dict) else {}
        swap_via_api = (
            status == 200 and hold.get("caliber") == "wrap_hold"
            and ledger_h.get("wrap_hold", {}).get("half") == sorted(clear_phase.CARD_B)
            and ledger_h.get("wrap_hold", {}).get("early") == sorted(clear_phase.CARD_A)
        )
        rep.add("HTTP POST 口径拨到续跑留相：台账整份对调", swap_via_api,
                json.dumps(ledger_h, ensure_ascii=False)[:300])

        # 重接口逐一真实跑一遍（脚本链路 + 视图白名单透传）
        for path, name, key in (
            ("/api/duty", "HTTP POST /api/duty 占空对照", "ok"),
            ("/api/neighbor", "HTTP POST /api/neighbor 双路旁听", "ok"),
            ("/api/wave", "HTTP POST /api/wave 波形巡检（含清相四路）", "ok"),
            ("/api/synth", "HTTP POST /api/synth 综合晒单（独立核验）", "ok"),
            ("/api/clear", "HTTP POST /api/clear 清相契约核验", "ok"),
            ("/api/suite", "HTTP POST /api/suite 终局并读", "ok"),
        ):
            status, payload = http_json("POST", path, {}, timeout=300)
            ok = status == 200 and isinstance(payload, dict) and payload.get(key) is True
            detail = payload.get("summary", "") if isinstance(payload, dict) else str(payload)[:200]
            rep.add(name, ok, f"status={status} {detail}" if not ok else detail)

        # 拨回出厂默认，保证验收后工作区停在 wrap_clear
        status, back = http_json("POST", "/api/clear/caliber", {"caliber": "wrap_clear"})
        rep.add("HTTP 口径拨回出厂默认 wrap_clear",
                status == 200 and isinstance(back, dict) and back.get("caliber") == "wrap_clear",
                f"status={status}")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log_fh.close()


def main() -> int:
    RUNS.mkdir(parents=True, exist_ok=True)
    rep = Report()
    print("=" * 72)
    print("脉宽任务一键总验收")
    print("=" * 72)

    # 0) 工具链可用性（脚本会自行前置 .toolchain；这里只记录 iverilog/yosys）
    for tool in ("iverilog", "vvp", "yosys"):
        found = subprocess.run(["sh", "-c", f"command -v {tool} || "
                               f"[ -x '{ROOT}/.toolchain/bin/{tool}' ]"],
                               capture_output=True, text=True)
        # 脚本内 PATH 前置 .toolchain，直接以脚本环境为准做一次版本探测
        probe = subprocess.run(
            ["sh", "-c",
             f"export PATH=\"{ROOT}/.toolchain/bin:$PATH\"; {tool} --version 2>&1 | head -1"],
            capture_output=True, text=True, timeout=30,
        )
        rep.add(f"工具链 {tool} 可用", probe.returncode == 0 and bool(probe.stdout.strip()),
                probe.stdout.strip()[:120] or probe.stderr.strip()[:120])

    # 1) 两条独立核验链
    rc_c, out_c = run_sh("run_conj.sh", timeout=420)
    rep.add("run_conj：波形巡检 + 综合晒单合取（两项独立核验）",
            rc_c == 0 and "CONJ_PASS" in out_c and "SYNTH_PASS" in out_c and "TB_PASS" in out_c,
            f"rc={rc_c}；尾行 {out_c.strip().splitlines()[-1] if out_c.strip() else ''}")

    rc_h, out_h = run_sh("run_hooks.sh", timeout=420)
    rep.add("run_hooks：中途改册 + 双路钩 + 清相钩全部接通",
            rc_h == 0 and "HOOKS_PASS" in out_h and "NEIGHBOR_CONTRACT_PASS" in out_h
            and "CLEAR_CONTRACT_PASS" in out_h,
            f"rc={rc_h}")

    # 2) 契约 CLI 独立复核（日志已由 hooks 刷新）
    rc_cl, out_cl = run_py_module("harness.clear_phase", "verify")
    rep.add("clear_phase verify：逐拍对拍+翻面契约全过",
            rc_cl == 0 and "CLEAR_CONTRACT_PASS" in out_cl,
            out_cl.strip().splitlines()[-1] if out_cl.strip() else "")
    rc_nb, out_nb = run_py_module("harness.dual_slot", "verify")
    rep.add("dual_slot verify：邻路不串改+并发私有读全过",
            rc_nb == 0 and "NEIGHBOR_CONTRACT_PASS" in out_nb,
            out_nb.strip().splitlines()[-1] if out_nb.strip() else "")

    verify = json.loads((RUNS / "clear_verify.json").read_text(encoding="utf-8"))
    n_checks = len(verify.get("checks", []))
    rep.add("clear_verify.json 落盘且 ok=true", verify.get("ok") is True and n_checks >= 29,
            f"checks={n_checks} caliber={verify.get('caliber')}")

    # 3) 翻面数学契约（同一事实源的两种口径视图）
    pv_c = clear_phase.page_view(clear_phase.CALIBER_CLEAR)
    pv_h = clear_phase.page_view(clear_phase.CALIBER_HOLD)
    led_c = pv_c["pair_swap"]["ledger"][clear_phase.CALIBER_CLEAR]
    led_h = pv_h["pair_swap"]["ledger"][clear_phase.CALIBER_HOLD]
    swap_ok = (
        pv_c["pair_swap"]["mutex_half"] and pv_h["pair_swap"]["mutex_half"]
        and led_c["half"] == sorted(clear_phase.CARD_A)
        and led_c["early"] == sorted(clear_phase.CARD_B)
        and led_h["half"] == sorted(clear_phase.CARD_B)
        and led_h["early"] == sorted(clear_phase.CARD_A)
        and led_c["half"] == led_h["early"] and led_c["early"] == led_h["half"]
    )
    rep.add("半圈互斥 + 翻面后 half/early 高拍集合整份对调", swap_ok,
            f"clear={led_c} hold={led_h}")

    full_same = clear_phase.raw_series(clear_phase.SCENARIO_BY_ID["full"], "wrap_clear") == \
        clear_phase.raw_series(clear_phase.SCENARIO_BY_ID["full"], "wrap_hold")
    rep.add("无清相满圈对照两口径同轨（照常亮绿）", full_same,
            f"raw={''.join(map(str, clear_phase.raw_series(clear_phase.SCENARIO_BY_ID['full'], 'wrap_clear')))}")

    # 4) 名册同名对应 + 波形表状态
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(encoding="utf-8").splitlines()
    name_map_ok = all(s["name"] in names for s in clear_phase.SCENARIOS) and len(names) == 29
    rep.add("脉册 29 套夹具且清相五路同名在册", name_map_ok, f"names={len(names)}")
    rows = wave_parse.scenario_rows()
    wave_ok = len(rows) == 29 and all(
        any(r[1] == s["name"] and "已复现" in r[2] for r in rows) for s in clear_phase.SCENARIOS
    )
    rep.add("波形巡检表五路状态均为清相已复现", wave_ok,
            "; ".join(f"{r[1]}={r[2]}" for r in rows[-5:]))

    # 5) 冷启动持久化：新进程读口径 + 终局一致性
    original = clear_phase.get_caliber()[0]
    try:
        clear_phase.set_caliber("wrap_hold")
        line_h = fresh_process_caliber_and_consistency()
        rep.add("冷启动新进程读到 wrap_hold 且终局三页一致",
                line_h[0] == "wrap_hold" and line_h[1] is True, line_h[2])

        clear_phase.set_caliber("wrap_clear")
        line_c = fresh_process_caliber_and_consistency()
        rep.add("拨回 wrap_clear 后冷启动新进程贴同一口径且一致",
                line_c[0] == "wrap_clear" and line_c[1] is True, line_c[2])

        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        rep.add("口径选择落盘 data/state/clear_caliber.json",
                state.get("caliber") == "wrap_clear" and "cold_start" in state,
                STATE_FILE.relative_to(ROOT).as_posix())
    except Exception as exc:  # noqa: BLE001
        rep.add("冷启动持久化核验", False, repr(exc)[:300])
        clear_phase.set_caliber("wrap_clear")

    cons = clear_phase.consistency_check()
    rep.add("终局并读 consistency_check 三处同口径", cons["consistent"],
            f"caliber={cons['caliber']}；" + "；".join(f"{c['name']}={c['ok']}" for c in cons["clauses"]))

    # 6) 前端构建
    vite_bin = FRONTEND / "node_modules" / ".bin" / "vite"
    if vite_bin.exists():
        try:
            p = subprocess.run(["npm", "run", "build"], cwd=str(FRONTEND),
                              capture_output=True, text=True, timeout=300)
            build_ok = p.returncode == 0 and (FRONTEND / "dist" / "index.html").exists() \
                and "built in" in (p.stdout + p.stderr)
            rep.add("前端生产构建 npm run build 通过", build_ok,
                    (p.stdout + p.stderr)[-300:] if not build_ok else "vite build 成功")
        except Exception as exc:  # noqa: BLE001
            rep.add("前端生产构建 npm run build 通过", False, repr(exc)[:300])
    else:
        rep.add("前端生产构建 npm run build 通过", False, "缺少 frontend/node_modules（先 npm install）")

    # 7) 真实 HTTP 冒烟（自起服务，结束后拨回默认）
    run_http_phase(rep)
    clear_phase.set_caliber("wrap_clear")

    result = {
        "ok": rep.ok,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "caliber_restored": clear_phase.get_caliber()[0],
        "step_count": len(rep.steps),
        "passed": sum(1 for s in rep.steps if s["ok"]),
        "steps": rep.steps,
    }
    ACCEPT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=" * 72)
    print(f"验收步骤 {result['passed']}/{result['step_count']} 通过；报告 {ACCEPT_JSON.relative_to(ROOT)}")
    if rep.ok:
        print("TASK_ACCEPTANCE_PASS")
        return 0
    print("TASK_ACCEPTANCE_FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
