import { useEffect, useState } from 'react';
import { api, type Ops } from '../api';

/** Cost and latency.
 *
 *  Running the model locally makes the per-document bill zero, so the number
 *  worth showing is the one you are NOT paying: what the same volume would have
 *  cost on a hosted vision API. That is the argument for local-first in one line,
 *  and it is the first question a finance-adjacent buyer asks. */
export default function OpsPanel() {
  const [ops, setOps] = useState<Ops | null>(null);

  useEffect(() => {
    api.ops().then(setOps).catch(() => setOps(null));
  }, []);

  if (!ops) {
    return (
      <div className="panel">
        <div className="panel-head"><h2>Ops</h2><span className="meta"><span className="spinner" /> loading</span></div>
      </div>
    );
  }

  if (!ops.documents) {
    return (
      <div className="panel">
        <div className="panel-head"><h2>Ops</h2><span className="meta">no documents yet</span></div>
        <p style={{ color: 'var(--text-dim)', fontSize: 14, maxWidth: 520 }}>
          Process a document and this panel starts tracking latency, tokens and what
          the same volume would cost on a hosted API.
        </p>
      </div>
    );
  }

  const perDoc = (ops.hosted_equivalent_usd ?? 0) / Math.max(1, ops.documents);
  const monthly = perDoc * 10_000;

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Ops</h2>
        <span className="meta">{ops.model} · {ops.documents} documents processed</span>
      </div>

      <div className="metrics">
        <div className="metric">
          <div className="k">Cost per document</div>
          <div className="v good">$0.00</div>
          <div className="note">local inference — nothing metered</div>
        </div>
        <div className="metric">
          <div className="k">Hosted equivalent</div>
          <div className="v">${perDoc.toFixed(4)}</div>
          <div className="note">what an API would have charged</div>
        </div>
        <div className="metric">
          <div className="k">At 10k docs/month</div>
          <div className="v">${monthly.toFixed(0)}</div>
          <div className="note">avoided by running on-prem</div>
        </div>
        <div className="metric">
          <div className="k">Latency</div>
          <div className="v">{ops.p50_latency_ms}<span style={{ fontSize: 14 }}>ms</span></div>
          <div className="note">p95 {ops.p95_latency_ms}ms</div>
        </div>
        <div className="metric">
          <div className="k">Tokens per document</div>
          <div className="v">{(ops.avg_prompt_tokens ?? 0) + (ops.avg_completion_tokens ?? 0)}</div>
          <div className="note">{ops.avg_prompt_tokens} in · {ops.avg_completion_tokens} out</div>
        </div>
        <div className="metric">
          <div className="k">Operator corrections</div>
          <div className="v">{ops.corrections}</div>
          <div className="note">each one is a new eval case</div>
        </div>
      </div>

      <div className="section-label">Why this runs on-prem</div>
      <p style={{ fontSize: 14, color: 'var(--text-dim)', maxWidth: 620, lineHeight: 1.65 }}>
        Payslips and invoices carry salaries, tax IDs and bank details. Sending them to a
        third-party API turns a document pipeline into a data-processing agreement, a
        vendor review and a retention question. Running a 3B vision model on the machine
        that already holds the files removes all three — and the cost line above is the
        part finance notices.
      </p>
    </div>
  );
}
