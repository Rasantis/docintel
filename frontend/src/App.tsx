import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, type Extraction, type Health, type ReviewItem } from './api';
import DocumentStage from './components/DocumentStage';
import FieldList from './components/FieldList';
import ReviewQueue from './components/ReviewQueue';
import EvalPanel from './components/EvalPanel';
import OpsPanel from './components/OpsPanel';

type Tab = 'extract' | 'review' | 'evals' | 'ops';

const Logo = () => (
  <svg viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <path d="M20 3 L35 11 V24 C35 31 28 36 20 38 C12 36 5 31 5 24 V11 Z" fill="#fff" fillOpacity=".1" stroke="#fff" strokeWidth="1.5" />
    <path d="M13 19 l5 5 l9 -10" stroke="#c8952a" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export default function App() {
  const [tab, setTab] = useState<Tab>('extract');
  const [health, setHealth] = useState<Health | null>(null);
  const [doc, setDoc] = useState<Extraction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [docType, setDocType] = useState('invoice');
  const [queue, setQueue] = useState<ReviewItem[]>([]);
  const dropRef = useRef<HTMLDivElement>(null);
  const [hot, setHot] = useState(false);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
    // reopen the last document so a refresh doesn't drop the operator's context
    api
      .documents()
      .then((list) => (list.length ? api.document(list[0].id).then(setDoc) : null))
      .catch(() => undefined);
  }, []);

  const refreshQueue = useCallback(() => {
    api.review().then(setQueue).catch(() => setQueue([]));
  }, []);
  useEffect(refreshQueue, [refreshQueue]);

  const send = useCallback(
    async (file: File) => {
      setBusy(true);
      setError(null);
      try {
        const result = await api.extract(file, docType);
        setDoc(result);
        setTab('extract');
        refreshQueue();
      } catch (e) {
        setError(
          e instanceof Error && e.message.includes('Failed to fetch')
            ? 'Cannot reach the API. Start it with: uvicorn app.main:app --reload'
            : String(e),
        );
      } finally {
        setBusy(false);
      }
    },
    [docType, refreshQueue],
  );

  useEffect(() => {
    const el = dropRef.current;
    if (!el) return;
    const over = (e: DragEvent) => { e.preventDefault(); setHot(true); };
    const leave = () => setHot(false);
    const drop = (e: DragEvent) => {
      e.preventDefault();
      setHot(false);
      const f = e.dataTransfer?.files?.[0];
      if (f) void send(f);
    };
    el.addEventListener('dragover', over);
    el.addEventListener('dragleave', leave);
    el.addEventListener('drop', drop);
    return () => {
      el.removeEventListener('dragover', over);
      el.removeEventListener('dragleave', leave);
      el.removeEventListener('drop', drop);
    };
  }, [send]);

  const flagged = useMemo(() => doc?.review_queue?.length ?? 0, [doc]);

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <Logo />
          <div>
            <div className="brand-name">VANTIS<span>CREDIT</span></div>
          </div>
          <div className="brand-app">DocIntel</div>
        </div>

        <nav className="tabs">
          {(['extract', 'review', 'evals', 'ops'] as Tab[]).map((t) => (
            <button key={t} className={`tab ${tab === t ? 'on' : ''}`} onClick={() => setTab(t)}>
              {t === 'extract' ? 'Documents' : t === 'review' ? 'Review' : t === 'evals' ? 'Evaluation' : 'Ops'}
              {t === 'review' && queue.length > 0 && <span className="count">{queue.length}</span>}
            </button>
          ))}
        </nav>

        <div className="runtime" title={health?.local_inference ? 'Inference runs on this machine' : 'No local model detected — using the deterministic stub'}>
          <span className={`dot ${health?.local_inference ? '' : 'off'}`} />
          {health ? `${health.model} · local` : 'connecting…'}
        </div>
      </header>

      {tab === 'extract' && (
        <div className="workspace">
          <DocumentStage doc={doc} hovered={hovered} busy={busy} />
          <aside className="rail" ref={dropRef}>
            <div className="rail-head">
              <div className="rail-title">{doc ? 'Extracted fields' : 'Add a document'}</div>
              <div className="rail-sub">
                {doc
                  ? `${Object.keys(doc.fields).length} fields · ${flagged} held for review · ${doc.latency_ms}ms`
                  : 'PNG or JPG · processed locally'}
              </div>
            </div>

            <div className={`drop ${hot ? 'hot' : ''}`}>
              <p><b>Drop a document</b> or <label style={{ color: 'var(--gold)', cursor: 'pointer', fontWeight: 600 }}>
                browse
                <input
                  type="file"
                  accept="image/*"
                  hidden
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) void send(f); }}
                />
              </label></p>
              <div className="drop-types">
                {(health?.document_types ?? ['invoice', 'paystub']).map((t) => (
                  <button key={t} className={`chip ${docType === t ? 'on' : ''}`} onClick={() => setDocType(t)}>
                    {t}
                  </button>
                ))}
              </div>
              {busy && <p className="hint"><span className="spinner" /> Reading the document…</p>}
              {error && <p className="hint" style={{ color: 'var(--fail)' }}>{error}</p>}
            </div>

            {doc && <FieldList doc={doc} onHover={setHovered} />}
          </aside>
        </div>
      )}

      {tab === 'review' && <ReviewQueue items={queue} onDone={refreshQueue} />}
      {tab === 'evals' && <EvalPanel />}
      {tab === 'ops' && <OpsPanel />}
    </>
  );
}
