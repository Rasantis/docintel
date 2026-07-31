import type { Extraction } from '../api';

const GATE = 0.85;

/** Fields land one after another (40ms apart) rather than all at once — reading a
 *  page takes time, and showing that keeps the operator's attention on the order
 *  the model worked in. */
export default function FieldList({
  doc,
  onHover,
}: {
  doc: Extraction;
  onHover: (field: string | null) => void;
}) {
  const entries = Object.entries(doc.fields);
  return (
    <div className="fields">
      {entries.map(([name, f], i) => {
        const flagged = f.confidence < GATE;
        const pct = Math.round(f.confidence * 100);
        return (
          <div
            key={name}
            className="field"
            style={{ animationDelay: `${i * 40}ms` }}
            onMouseEnter={() => onHover(name)}
            onMouseLeave={() => onHover(null)}
          >
            <div className="field-name">{name.replace(/_/g, ' ')}</div>
            <div className={`field-value ${f.value ? '' : 'none'}`}>
              {f.value ?? 'not found'}
            </div>
            <div className="conf">
              <span className={`conf-num ${flagged ? 'flag' : ''}`}>{pct}%</span>
              <span className="conf-bar">
                <i className={flagged ? 'flag' : ''} style={{ width: `${pct}%` }} />
              </span>
              {flagged && <span className="stamp">review</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
