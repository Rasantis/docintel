import { useCallback, useEffect, useState } from 'react';
import { api, type DocSummary, type Extraction, type Health, type ReviewItem, type Stats } from './api';
import DocumentStage from './components/DocumentStage';
import DocHeader from './components/DocHeader';
import Checks from './components/Checks';
import FieldList from './components/FieldList';
import Queue from './components/Queue';
import ReviewQueue from './components/ReviewQueue';
import EvalPanel from './components/EvalPanel';
import OpsPanel from './components/OpsPanel';

type Tab = 'extract' | 'review' | 'evals' | 'ops';
type Filter = 'all' | 'review' | 'cleared';

const Logo = () => (
  <svg viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <path d="M20 3 L35 11 V24 C35 31 28 36 20 38 C12 36 5 31 5 24 V11 Z" fill="#fff" fillOpacity=".1" stroke="#fff" strokeWidth="1.5" />
    <path d="M13 19 l5 5 l9 -10" stroke="#c8952a" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export default function App() {
  const [tab, setTab] = useState<Tab>('extract');
  const [health, setHealth] = useState<Health | null>(null);
  const [docs, setDocs] = useState<DocSummary[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [doc, setDoc] = useState<Extraction | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [docType, setDocType] = useState('invoice');
  const [filter, setFilter] = useState<Filter>('all');
  const [queue, setQueue] = useState<ReviewItem[]>([]);

  const flash = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2600);
  };

  const refresh = useCallback(async (openFirst = false) => {
    const [list, s, q] = await Promise.all([
      api.documents().catch(() => [] as DocSummary[]),
      api.stats().catch(() => null),
      api.review().catch(() => [] as ReviewItem[]),
    ]);
    setDocs(list);
    setStats(s);
    setQueue(q);
    if (openFirst && list.length) {
      const full = await api.document(list[0].id).catch(() => null);
      if (full) setDoc(full);
    }
  }, []);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
    void refresh(true);
  }, [refresh]);

  const open = useCallback(async (id: string) => {
    const full = await api.document(id).catch(() => null);
    if (full) {
      setDoc(full);
      setTab('extract');
    }
  }, []);

  const send = useCallback(
    async (file: File) => {
      setBusy(true);
      try {
        const result = await api.extract(file, docType);
        setDoc(result);
        setTab('extract');
        await refresh();
        flash(`${file.name} processed · ${result.review_queue.length} to check`);
      } catch (e) {
        flash(
          e instanceof Error && e.message.includes('Failed to fetch')
            ? 'Cannot reach the API — start it with uvicorn app.main:app'
            : 'Extraction failed. See the API log.',
        );
      } finally {
        setBusy(false);
      }
    },
    [docType, refresh],
  );

  const exportDoc = useCallback(async () => {
    if (!doc) return;
    const data = await api.exportDoc(doc.document_id);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${doc.document_type}_${doc.document_id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
    flash('Exported to JSON');
  }, [doc]);

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <Logo />
          <div className="brand-name">VANTIS<span>CREDIT</span></div>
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

        <div className="runtime" title={health?.local_inference ? 'Inference runs on this machine' : 'No local model — deterministic stub'}>
          <span className={`dot ${health?.local_inference ? '' : 'off'}`} />
          {health ? `${health.model} · on-device` : 'connecting…'}
        </div>
        <div className="account" title="Signed in">
          <span className="avatar">RS</span>
          <span className="account-name">Ops · Vantis</span>
        </div>
      </header>

      {tab === 'extract' && (
        <>
        <div className="purpose">
          <span className="purpose-what">
            <b>Income &amp; invoice verification.</b> Every credit file arrives as documents —
            payslips, invoices, statements. Someone has to key them in and check them.
          </span>
          <span className="purpose-flow">
            <i>document</i> → <i>read on-device</i> → <i className="ok">confident → straight through</i>
            {' '}· <i className="flag">unsure → a person checks it</i>
          </span>
        </div>
        <div className="workspace">
          <Queue
            docs={docs}
            stats={stats}
            selected={doc?.document_id ?? null}
            filter={filter}
            onSelect={open}
            onFilter={setFilter}
            onUpload={send}
          />

          <main className="center">
            {doc && <DocHeader doc={doc} onExport={exportDoc} onApprove={() => flash('Approved — sent downstream')} />}
            <DocumentStage doc={doc} hovered={hovered} busy={busy} />
          </main>

          <aside className="rail">
            <div className="rail-head">
              <div className="rail-title">{doc ? 'Extracted fields' : 'No document open'}</div>
              <div className="rail-sub">
                {doc
                  ? `${Object.keys(doc.fields).length} fields · gate at ${health?.confidence_gate ?? 0.85}`
                  : 'pick one from the inbox'}
              </div>
            </div>

            <div className="doctype">
              {(health?.document_types ?? ['invoice', 'paystub']).map((t) => (
                <button key={t} className={`chip ${docType === t ? 'on' : ''}`} onClick={() => setDocType(t)}>
                  {t}
                </button>
              ))}
              <span className="doctype-hint">type for the next upload</span>
            </div>

            {busy && <p className="hint pad"><span className="spinner" /> Reading the document on-device…</p>}
            {doc?.checks && <Checks checks={doc.checks} />}
            {doc && <FieldList doc={doc} onHover={setHovered} />}
          </aside>
        </div>
        </>
      )}

      {tab === 'review' && <ReviewQueue items={queue} onDone={() => void refresh()} />}
      {tab === 'evals' && <EvalPanel />}
      {tab === 'ops' && <OpsPanel />}

      {toast && <div className="toast">{toast}</div>}
    </>
  );
}
