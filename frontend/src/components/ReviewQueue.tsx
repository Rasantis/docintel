import { useState } from 'react';
import { api, type ReviewItem } from '../api';

/** Everything the confidence gate held back.
 *
 *  A correction here is the cheapest labelled data a team can get: the operator
 *  was going to look at the field anyway, and the fix goes straight into the
 *  corrections table the golden set grows from. */
export default function ReviewQueue({ items, onDone }: { items: ReviewItem[]; onDone: () => void }) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);

  const key = (it: ReviewItem) => `${it.document_id}:${it.field}`;

  const save = async (it: ReviewItem) => {
    const k = key(it);
    const value = drafts[k] ?? it.value ?? '';
    setSaving(k);
    try {
      await api.correct(it.document_id, it.field, value);
      onDone();
    } finally {
      setSaving(null);
    }
  };

  if (!items.length) {
    return (
      <div className="panel">
        <div className="panel-head">
          <h2>Review queue</h2>
          <span className="meta">nothing waiting</span>
        </div>
        <p style={{ color: 'var(--text-dim)', fontSize: 14, maxWidth: 520 }}>
          Every field cleared the confidence gate. Process a document with a harder
          layout and the ones the model is unsure about will land here.
        </p>
      </div>
    );
  }

  return (
    <div className="panel" style={{ padding: 0 }}>
      <div className="panel-head" style={{ padding: '26px 30px 18px', marginBottom: 0 }}>
        <h2>Review queue</h2>
        <span className="meta">
          {items.length} field{items.length === 1 ? '' : 's'} below the gate · a person decides these
        </span>
      </div>

      {items.map((it) => {
        const k = key(it);
        return (
          <div className="review-item" key={k}>
            <div className="review-top">
              <span className="review-field">{it.field.replace(/_/g, ' ')}</span>
              <span className="review-doc">
                {it.filename} · {Math.round(it.confidence * 100)}% confident
              </span>
            </div>
            <div className="review-value">{it.value ?? '—'}</div>
            <div className="review-actions">
              <input
                value={drafts[k] ?? it.value ?? ''}
                onChange={(e) => setDrafts({ ...drafts, [k]: e.target.value })}
                aria-label={`Correct value for ${it.field}`}
              />
              <button className="btn" onClick={() => void save(it)} disabled={saving === k}>
                {saving === k ? 'Saving…' : 'Confirm'}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
