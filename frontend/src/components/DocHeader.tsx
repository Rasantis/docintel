import { useEffect, useState } from 'react';
import { api, type Extraction, type HistoryEvent } from '../api';

/** What sits above the document: what it is, what happened to it, what you can
 *  do with it. The audit trail matters more than it looks — in a regulated
 *  workflow "who changed this value and when" is the first question asked. */
export default function DocHeader({
  doc,
  onExport,
  onApprove,
}: {
  doc: Extraction;
  onExport: () => void;
  onApprove: () => void;
}) {
  const [history, setHistory] = useState<HistoryEvent[]>([]);
  const [openTrail, setOpenTrail] = useState(false);

  useEffect(() => {
    api.history(doc.document_id).then(setHistory).catch(() => setHistory([]));
  }, [doc.document_id]);

  const flagged = doc.review_queue?.length ?? 0;
  // a failed consistency check blocks approval just like a low-confidence field:
  // the numbers disagreeing is a reason to stop, whatever the model's score said
  const broken = (doc.checks ?? []).filter((c) => c.status === 'fail').length;
  const blocked = flagged + broken;

  return (
    <div className="dochead">
      <div className="dochead-main">
        <div className="dochead-title">
          <span className={`badge-status ${broken ? 'broken' : flagged ? 'review' : 'cleared'}`}>
            {broken
              ? `${broken} check${broken === 1 ? '' : 's'} failed`
              : flagged
                ? `${flagged} to check`
                : 'cleared'}
          </span>
          <h2>{doc.document_type === 'invoice' ? 'Invoice' : 'Earnings statement'}</h2>
          <span className="dochead-id">#{doc.document_id.slice(0, 8)}</span>
        </div>
        <div className="dochead-meta">
          {doc.model} · {(doc.latency_ms / 1000).toFixed(1)}s ·{' '}
          {doc.prompt_tokens + doc.completion_tokens} tokens · on-device
        </div>
      </div>

      <div className="dochead-actions">
        <button className="btn ghost sm" onClick={() => setOpenTrail((v) => !v)}>
          Audit trail{history.length ? ` (${history.length})` : ''}
        </button>
        <button className="btn ghost sm" onClick={onExport}>
          Export JSON
        </button>
        <button className="btn sm" onClick={onApprove} disabled={blocked > 0}>
          {broken > 0
            ? 'Blocked — figures disagree'
            : flagged > 0
              ? `${flagged} field${flagged === 1 ? '' : 's'} pending`
              : 'Approve'}
        </button>
      </div>

      {openTrail && (
        <ol className="trail">
          {history.map((e, i) => (
            <li key={i}>
              <span className={`trail-kind ${e.kind}`}>{e.kind}</span>
              <span className="trail-detail">{e.detail}</span>
              <span className="trail-actor">{e.actor}</span>
            </li>
          ))}
          {!history.length && <li className="trail-empty">No events recorded.</li>}
        </ol>
      )}
    </div>
  );
}
