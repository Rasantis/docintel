import { useEffect, useState } from 'react';
import { api, type EvalReport } from '../api';

/** The eval report.
 *
 *  Accuracy alone is a vanity number here. What decides whether this ships is
 *  ESCAPED ERRORS — fields that were wrong AND auto-approved, meaning nobody
 *  looked at them. A model can lose accuracy and still be safer to deploy if the
 *  errors it makes are ones it flags. That trade-off is what this panel shows. */
export default function EvalPanel() {
  const [report, setReport] = useState<EvalReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [rerunning, setRerunning] = useState(false);

  // the stored report loads instantly; a fresh run against a local model takes
  // minutes, so it only happens when someone asks for it
  const load = () => {
    setLoading(true);
    setError(null);
    api
      .evals()
      .then(setReport)
      .catch((e) => setError(String(e).includes('404') ? 'No run yet — hit Run suite.' : String(e)))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const rerun = () => {
    setRerunning(true);
    api
      .runEvals()
      .then(setReport)
      .catch((e) => setError(String(e)))
      .finally(() => setRerunning(false));
  };

  if (loading) {
    return (
      <div className="panel">
        <div className="panel-head"><h2>Evaluation</h2><span className="meta"><span className="spinner" /> running the suite…</span></div>
      </div>
    );
  }
  if (error || !report) {
    return (
      <div className="panel">
        <div className="panel-head"><h2>Evaluation</h2></div>
        <p style={{ color: 'var(--fail)', fontSize: 13.5 }}>{error ?? 'No report'}</p>
      </div>
    );
  }

  const s = report.run.summary;
  const d = report.diff;
  const byField = Object.entries(report.run.by_field);

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Evaluation</h2>
        <span className="meta">
          {report.run.model} · {s.documents} documents · {s.fields} fields
        </span>
        <button className="btn ghost" style={{ marginLeft: 'auto' }} onClick={rerun} disabled={rerunning}>
          {rerunning ? <><span className="spinner" /> running…</> : 'Run suite'}
        </button>
      </div>

      <div className="metrics">
        <div className="metric">
          <div className="k">Field accuracy</div>
          <div className="v">{(s.accuracy * 100).toFixed(1)}%</div>
          <div className="note">{s.correct} of {s.fields} read correctly</div>
        </div>
        <div className="metric">
          <div className="k">Escaped errors</div>
          <div className={`v ${s.escaped_errors === 0 ? 'good' : 'bad'}`}>{s.escaped_errors}</div>
          <div className="note">wrong and auto-approved</div>
        </div>
        <div className="metric">
          <div className="k">Wasted reviews</div>
          <div className="v">{s.wasted_reviews}</div>
          <div className="note">flagged but actually right</div>
        </div>
        <div className="metric">
          <div className="k">Auto-approved</div>
          <div className="v">{(s.auto_approval_rate * 100).toFixed(0)}%</div>
          <div className="note">cleared without a human</div>
        </div>
        <div className="metric">
          <div className="k">Latency</div>
          <div className="v">{s.p50_latency_ms}<span style={{ fontSize: 14 }}>ms</span></div>
          <div className="note">p95 {s.p95_latency_ms}ms</div>
        </div>
      </div>

      {d.baseline && (
        <div className={`gate ${d.passed ? 'pass' : 'fail'}`}>
          <span className="verdict">{d.passed ? 'no regressions' : 'regression'}</span>
          <span className="txt">
            {((d.accuracy_before ?? 0) * 100).toFixed(1)}% → {((d.accuracy_after ?? 0) * 100).toFixed(1)}%
            {' '}against the baseline from {new Date(d.baseline).toLocaleDateString()}
            {Object.keys(d.regressions).length > 0 &&
              ` · ${Object.keys(d.regressions).join(', ')} got worse`}
          </span>
        </div>
      )}

      <div className="section-label">Accuracy per field</div>
      <div className="bars">
        {byField.map(([name, acc]) => (
          <div className="bar-row" key={name}>
            <span className="n">{name.replace(/_/g, ' ')}</span>
            <span className="bar-track">
              <i className={`bar-fill ${acc >= 0.9 ? '' : acc >= 0.6 ? 'mid' : 'low'}`} style={{ width: `${acc * 100}%` }} />
            </span>
            <span className="p">{(acc * 100).toFixed(0)}%</span>
          </div>
        ))}
      </div>

      <div className="section-label">Is the confidence honest?</div>
      <table className="calib">
        <thead>
          <tr><th>Confidence band</th><th>Fields</th><th>Model said</th><th>Actually right</th><th>Gap</th></tr>
        </thead>
        <tbody>
          {report.run.calibration.map((b) => {
            const gap = b.accuracy - b.mean_confidence;
            return (
              <tr key={b.band}>
                <td>{b.band}</td>
                <td>{b.n}</td>
                <td>{(b.mean_confidence * 100).toFixed(0)}%</td>
                <td>{(b.accuracy * 100).toFixed(0)}%</td>
                <td className={gap < -0.1 ? 'gap' : ''}>
                  {gap >= 0 ? '+' : ''}{(gap * 100).toFixed(0)} pts
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="hint">
        A negative gap means the model was more confident than it deserved — that is the
        band where the gate lets errors through, and where the threshold needs to move.
      </p>
    </div>
  );
}
