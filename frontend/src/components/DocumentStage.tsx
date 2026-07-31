import { api, type Extraction } from '../api';

/** The paper, and the marks drawn on it.
 *
 *  Boxes are stored normalised (0-1), so they land correctly at any render size —
 *  the overlay is positioned in percentages and never needs to know the pixel
 *  dimensions of the image. Hovering a field rules that value on the document,
 *  which is the whole point: the operator sees *where* the number came from
 *  before deciding whether to trust it. */
export default function DocumentStage({
  doc,
  hovered,
  busy,
}: {
  doc: Extraction | null;
  hovered: string | null;
  busy: boolean;
}) {
  if (!doc) {
    return (
      <main className="stage">
        <div className="empty-stage">
          <h2>{busy ? 'Reading…' : 'No document open'}</h2>
          <p>
            {busy
              ? 'The model is reading the page and locating each value.'
              : 'Drop an invoice or an earnings statement on the right. Nothing is uploaded anywhere — the model runs on this machine.'}
          </p>
        </div>
      </main>
    );
  }

  const gate = 0.85;

  return (
    <main className="stage">
      <div className="paper">
        <img src={`${api.base}${doc.image_url}`} alt={`${doc.document_type} being processed`} />
        {Object.entries(doc.fields).map(([name, f]) => {
          if (!f.box) return null;
          const on = hovered === name;
          const flagged = f.confidence < gate;
          return (
            <div
              key={name}
              className={`mark ${on ? 'on' : ''} ${flagged ? 'flagged' : ''}`}
              style={{
                left: `${f.box.x * 100}%`,
                top: `${f.box.y * 100}%`,
                width: `${f.box.w * 100}%`,
                height: `${f.box.h * 100}%`,
              }}
            >
              {on && <span className="mark-tag">{name.replace(/_/g, ' ')}</span>}
            </div>
          );
        })}
      </div>
    </main>
  );
}
