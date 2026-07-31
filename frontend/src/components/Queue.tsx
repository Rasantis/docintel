import type { DocSummary, Stats } from '../api';

/** The work queue.
 *
 *  An operator does not open one document — they work through an inbox. Putting
 *  the queue on the left is what turns this from a demo into something someone
 *  sits in front of all morning: you always know what is waiting and what you
 *  already cleared. */
export default function Queue({
  docs,
  stats,
  selected,
  filter,
  onSelect,
  onFilter,
  onUpload,
}: {
  docs: DocSummary[];
  stats: Stats | null;
  selected: string | null;
  filter: 'all' | 'review' | 'cleared';
  onSelect: (id: string) => void;
  onFilter: (f: 'all' | 'review' | 'cleared') => void;
  onUpload: (file: File) => void;
}) {
  const shown = docs.filter((d) => filter === 'all' || d.status === filter);

  return (
    <aside className="queue">
      <div className="queue-head">
        <div className="queue-title">Inbox</div>
        <label className="queue-add" title="Add a document">
          +
          <input
            type="file"
            accept="image/*"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onUpload(f);
              e.target.value = '';
            }}
          />
        </label>
      </div>

      {stats && (
        <div className="queue-stats">
          <div>
            <b>{stats.in_review}</b>
            <span>in review</span>
          </div>
          <div>
            <b>{stats.auto_approved}</b>
            <span>auto-cleared</span>
          </div>
          <div>
            <b>{(stats.auto_rate * 100).toFixed(0)}%</b>
            <span>straight through</span>
          </div>
        </div>
      )}

      <div className="queue-filters">
        {(['all', 'review', 'cleared'] as const).map((f) => (
          <button key={f} className={`qf ${filter === f ? 'on' : ''}`} onClick={() => onFilter(f)}>
            {f === 'all' ? 'All' : f === 'review' ? 'Needs review' : 'Cleared'}
            <span>{f === 'all' ? docs.length : docs.filter((d) => d.status === f).length}</span>
          </button>
        ))}
      </div>

      <div className="queue-list">
        {shown.length === 0 && <p className="queue-empty">Nothing here yet.</p>}
        {shown.map((d) => (
          <button
            key={d.id}
            className={`qitem ${selected === d.id ? 'on' : ''}`}
            onClick={() => onSelect(d.id)}
          >
            <span className={`qdot ${d.status}`} />
            <span className="qbody">
              <span className="qname">{d.filename ?? d.id}</span>
              <span className="qmeta">
                {d.doc_type} · {d.fields_total} fields
                {d.needs_review > 0 && <b> · {d.needs_review} to check</b>}
              </span>
            </span>
            <span className="qtime">{when(d.created_at)}</span>
          </button>
        ))}
      </div>
    </aside>
  );
}

function when(iso: string): string {
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return '';
  const mins = Math.round((Date.now() - t) / 60000);
  if (mins < 1) return 'now';
  if (mins < 60) return `${mins}m`;
  const h = Math.round(mins / 60);
  return h < 24 ? `${h}h` : `${Math.round(h / 24)}d`;
}
