import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

// 底栏字链：避开串帧顶栏芯片 / 场序右侧索引 / 纹深左栏 / 热格顶栏步骤
const NAV = [
  ["/", "脉册开场"],
  ["/period", "周期刻度"],
  ["/duty", "占空对照"],
  ["/edges", "高低边沿"],
  ["/dead", "死区空隙"],
  ["/mid", "中途改册"],
  ["/neighbor", "双路旁听"],
  ["/batch", "合装名册"],
  ["/wave", "波形巡检"],
  ["/synth", "综合晒单"],
  ["/suite", "终局并读"],
  ["/guide", "入门导读"],
];

const SOURCE_TEXT = {
  default: "出厂默认（归零重数）",
  file: "本机落盘选择（冷启动保持）",
  env: "环境变量指定",
  request: "本次请求指定",
};

function sourceText(src) {
  return SOURCE_TEXT[src] || src || "未知来源";
}

function GlyphText({ text, size = "md" }) {
  if (!text) return null;
  return (
    <span className={`glyph glyph-${size}`} aria-label={text}>
      {text.split("").map((ch, i) => (
        <span key={i} className={ch === "H" ? "g-h" : "g-l"}>
          {ch}
        </span>
      ))}
    </span>
  );
}

function Badge({ ok, children }) {
  return (
    <span className={`chip ${ok ? "ok" : "bad"}`}>{children}</span>
  );
}

function Panel({ title, data, err, busy, onRefresh, extra }) {
  return (
    <section className="panel">
      <div className="panel-tools">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">本项过关</span>}
      {data?.ok === false && <span className="chip bad">本项未过</span>}
      <h2>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines
            .filter((line) => {
              if (typeof line !== "string") return false;
              const t = line.trim();
              return t && !t.startsWith("{") && !t.startsWith("[");
            })
            .map((line, i) => (
              <li key={i}>{line}</li>
            ))}
        </ol>
      )}
      {typeof data?.report === "string" && data.report && (
        <pre className="memo">{data.report}</pre>
      )}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function useUi(path, method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method]);
  return { data, err, busy, load };
}

function Page({ title, path, method = "GET", runLabel }) {
  const { data, err, busy, load } = useUi(path, method);
  return (
    <Panel
      title={title}
      data={data}
      err={err}
      busy={busy}
      onRefresh={method === "GET" ? load : undefined}
      extra={
        method === "POST" ? (
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "处理中…" : runLabel || "跑一次"}
          </button>
        ) : null
      }
    />
  );
}

// --------------------------------------------------------------------------- //
// 清相口径台账：拨杆 + 翻面矩阵 + 五路场景拍串（占空对照/高低边沿/终局并读共用）
// --------------------------------------------------------------------------- //
function CaliberBar({ clear, onFlip, flipping }) {
  const current = clear?.caliber;
  return (
    <div className="caliber-bar">
      <div className="caliber-status">
        <span className="caliber-now">当前口径：{clear?.caliber_label}</span>
        <span className="caliber-source">选择来源：{sourceText(clear?.caliber_source)}</span>
      </div>
      <div className="caliber-switch" role="group" aria-label="清相口径拨杆">
        {(clear?.options || []).map((opt) => (
          <button
            key={opt.id}
            type="button"
            className={`cal-btn ${current === opt.id ? "active" : ""}`}
            disabled={flipping || current === opt.id}
            title={opt.rule}
            onClick={() => onFlip?.(opt.id)}
          >
            {opt.label}
          </button>
        ))}
      </div>
      <p className="cold-rule">{clear?.cold_start_rule}</p>
    </div>
  );
}

function PairSwap({ pair }) {
  if (!pair) return null;
  const led = pair.ledger || {};
  return (
    <div className="pair-swap">
      <h3>半圈样本两张高拍卡 · 翻面整份对调</h3>
      <p className="block-note">{pair.axis}；{pair.rule}</p>
      <div className="card-pair">
        <div className="beat-card card-a">
          <div className="beat-card-head">
            <strong>卡 A</strong>
            <Badge ok={pair.mutex_half}>与 B 互斥</Badge>
          </div>
          <GlyphText text={pair.card_a?.glyph} />
          <p className="card-meaning">{pair.card_a?.meaning}</p>
          <p className="high-cols">高拍列：[{(pair.card_a?.high || []).join(", ")}]</p>
        </div>
        <div className="beat-card card-b">
          <div className="beat-card-head">
            <strong>卡 B</strong>
            <Badge ok={pair.mutex_half}>与 A 互斥</Badge>
          </div>
          <GlyphText text={pair.card_b?.glyph} />
          <p className="card-meaning">{pair.card_b?.meaning}</p>
          <p className="high-cols">高拍列：[{(pair.card_b?.high || []).join(", ")}]</p>
        </div>
      </div>
      <table className="ledger-table">
        <thead>
          <tr>
            <th>拨到的口径</th>
            <th>半圈清相第八拍</th>
            <th>清相早落第四拍</th>
            <th>对调核验</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(led).map(([cal, row]) => (
            <tr key={cal}>
              <td>{cal === "wrap_clear" ? "归零重数" : "续跑留相"}（{cal}）</td>
              <td className="num-list">[{(row.half || []).join(", ")}]</td>
              <td className="num-list">[{(row.early || []).join(", ")}]</td>
              <td>
                <Badge ok={pair.swap_on_flip}>
                  {pair.swap_on_flip ? "整份对调成立" : "对调不成立"}
                </Badge>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ScenarioCards({ scenarios }) {
  if (!scenarios?.length) return null;
  return (
    <div className="scenario-grid">
      {scenarios.map((s) => (
        <article className="scenario-card" key={s.id}>
          <header className="scenario-head">
            <h4>{s.name}</h4>
            <Badge ok={s.lamp}>同口径出账</Badge>
          </header>
          <p className="scenario-meta">
            {s.role}　|　{s.config}　|　清相拍位：{s.c === null ? "无" : `第 ${s.c} 拍`}
          </p>
          <div className="trace-row">
            <span className="trace-label">32 拍全程</span>
            <GlyphText text={s.glyph32} size="sm" />
          </div>
          <div className="trace-row">
            <span className="trace-label">清相后 16 拍卡</span>
            <GlyphText text={s.card?.glyph} />
            <span className="range-text">高列 {s.card?.high_ranges?.join("、")}</span>
          </div>
          <ul className="edge-notes">
            {(s.edge_notes || []).map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </article>
      ))}
    </div>
  );
}

export function ClearBoard({ clear, onFlip, flipping, withSwitch = true }) {
  if (!clear) return null;
  return (
    <section className="panel clear-board">
      <div className="clear-board-head">
        <h2>清相口径台账</h2>
        <Badge ok={clear.ok}>互斥与翻面契约成立</Badge>
      </div>
      {withSwitch && <CaliberBar clear={clear} onFlip={onFlip} flipping={flipping} />}
      {!withSwitch && (
        <p className="cold-rule">
          当前口径：{clear.caliber_label}（{clear.caliber}，来源 {sourceText(clear.caliber_source)}）。
          {clear.cold_start_rule}
        </p>
      )}
      <p className="glyph-legend">拍串记号：<span className="g-h">H</span> 表示高电平拍，<span className="g-l">L</span> 表示低电平拍；色带随口径即时重算。</p>
      <PairSwap pair={clear.pair_swap} />
      <h3 className="grid-title">同批五路样本（半圈主样本 + 题面四路场景）</h3>
      <ScenarioCards scenarios={clear.scenarios} />
    </section>
  );
}

export function ConsistencyBoard({ consistency, clear }) {
  if (!consistency) return null;
  return (
    <section className="panel consistency-board">
      <div className="clear-board-head">
        <h2>三页同口径 · 终局灯</h2>
        <Badge ok={consistency.consistent}>
          {consistency.consistent ? "终局并读亮绿" : "口径不一致"}
        </Badge>
      </div>
      <p className="summary">
        终局读取口径：<strong>{consistency.caliber_label}</strong>（{consistency.caliber}，
        来源 {sourceText(consistency.source)}）。冷启动新进程仍读同一落盘选择。
      </p>
      <ul className="clause-list">
        {consistency.clauses.map((c, i) => (
          <li key={i} className={c.ok ? "clause pass" : "clause fail"}>
            <Badge ok={c.ok}>{c.ok ? "过" : "不过"}</Badge>
            <span className="clause-name">{c.name}</span>
            <span className="clause-detail">{c.detail}</span>
          </li>
        ))}
      </ul>
      {clear?.pair_swap && <PairSwap pair={clear.pair_swap} />}
    </section>
  );
}

// --------------------------------------------------------------------------- //
// 页面
// --------------------------------------------------------------------------- //
function CatalogPage() {
  const { data, err, busy } = useUi("/api/catalog");
  return (
    <>
      <Panel title="脉册开场" data={data} err={err} busy={busy} onRefresh={undefined} />
      {data?.clear_names?.length > 0 && (
        <section className="panel clear-anchor">
          <h2>清相批次 · 名册与波形同名对应</h2>
          <p className="summary">
            下列五套夹具与「波形巡检」表中的同名行一一对应，落点变化不换口径；
            点击底部「波形巡检」可独立复现，「占空对照」可拨口径看整份对调。
          </p>
          <div className="name-chips">
            {data.clear_names.map((n) => (
              <span className="name-chip" key={n}>{n}</span>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

function DutyPage() {
  const { data, err, busy, load } = useUi("/api/duty", "POST");
  const [flipping, setFlipping] = useState(false);
  const [flipErr, setFlipErr] = useState("");

  useEffect(() => {
    load();
  }, [load]);

  const flip = async (caliber) => {
    setFlipping(true);
    setFlipErr("");
    try {
      const d = await api("/api/clear/caliber", {
        method: "POST",
        body: JSON.stringify({ caliber }),
      });
      if (d?.ok === false) throw new Error(d.summary || "口径拨杆失败");
      // 落盘已切换：重跑占空对照视图，保证正文行、表格与台账全部跟随同一口径
      await load();
    } catch (e) {
      setFlipErr(String(e.message || e));
    } finally {
      setFlipping(false);
    }
  };

  return (
    <>
      <Panel
        title="占空对照"
        data={data}
        err={err || flipErr}
        busy={busy || flipping}
        onRefresh={load}
      />
      {data?.clear && (
        <ClearBoard clear={data.clear} onFlip={flip} flipping={flipping} />
      )}
    </>
  );
}

function EdgesPage() {
  const { data, err, busy } = useUi("/api/edges");
  return (
    <>
      <Panel title="高低边沿" data={data} err={err} busy={busy} onRefresh={undefined} />
      {data?.clear && <ClearBoard clear={data.clear} withSwitch={false} />}
    </>
  );
}

function SuitePage() {
  const { data, err, busy, load } = useUi("/api/suite", "POST");
  return (
    <>
      <Panel
        title="终局并读"
        data={data}
        err={err}
        busy={busy}
        extra={
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "终局核验中（仿真+综合+钩子，约半分钟）…" : "跑终局并读"}
          </button>
        }
      />
      <ConsistencyBoard consistency={data?.consistency} clear={data?.clear} />
    </>
  );
}

export default function App() {
  return (
    <div className="shell">
      <aside className="brandrail" aria-label="品牌">
        <div className="brandmark">脉宽</div>
        <p>周期 · 占空 · 死区</p>
      </aside>
      <div className="maincol">
        <header className="hero">
          <h1>脉宽</h1>
          <p>把周期刻度、占空高低和死区空隙摊开核对。不是片选移位，也不是起止位成帧。</p>
        </header>
        <main>
          <Routes>
            <Route path="/" element={<CatalogPage />} />
            <Route path="/period" element={<Page title="周期刻度" path="/api/period" />} />
            <Route path="/duty" element={<DutyPage />} />
            <Route path="/edges" element={<EdgesPage />} />
            <Route path="/dead" element={<Page title="死区空隙" path="/api/dead" method="POST" runLabel="跑死区" />} />
            <Route path="/mid" element={<Page title="中途改册" path="/api/mid" method="POST" runLabel="跑改册" />} />
            <Route path="/neighbor" element={<Page title="双路旁听" path="/api/neighbor" method="POST" runLabel="跑旁听" />} />
            <Route path="/batch" element={<Page title="合装名册" path="/api/batch" method="POST" runLabel="跑合装" />} />
            <Route path="/wave" element={<Page title="波形巡检" path="/api/wave" method="POST" runLabel="跑波形" />} />
            <Route path="/synth" element={<Page title="综合晒单" path="/api/synth" method="POST" runLabel="跑综合" />} />
            <Route path="/suite" element={<SuitePage />} />
            <Route path="/guide" element={<Page title="入门导读" path="/api/guide" />} />
          </Routes>
        </main>
        <nav className="bottomnav">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
}
