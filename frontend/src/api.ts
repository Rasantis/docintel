const BASE = import.meta.env.VITE_API ?? 'http://localhost:8000';

export interface Box { page: number; x: number; y: number; w: number; h: number }
export interface ExtractedField {
  value: string | null;
  confidence: number;
  box: Box | null;
  source_text?: string | null;
}
export interface Check {
  label: string;
  status: 'pass' | 'fail' | 'missing';
  detail: string;
}
export interface Extraction {
  document_id: string;
  document_type: string;
  fields: Record<string, ExtractedField>;
  review_queue: string[];
  checks?: Check[];
  image_url: string;
  model: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
}
export interface Health {
  provider: string;
  model: string;
  local_inference: boolean;
  document_types: string[];
  confidence_gate: number;
}
export interface ReviewItem {
  document_id: string;
  filename: string;
  doc_type: string;
  field: string;
  value: string | null;
  confidence: number;
  box: Box | null;
}
export interface EvalReport {
  run: {
    model: string;
    summary: {
      documents: number; fields: number; correct: number; accuracy: number;
      escaped_errors: number; wasted_reviews: number; auto_approval_rate: number;
      p50_latency_ms: number; p95_latency_ms: number;
    };
    by_field: Record<string, number>;
    calibration: { band: string; n: number; accuracy: number; mean_confidence: number }[];
  };
  diff: {
    baseline: string | null;
    accuracy_before?: number;
    accuracy_after?: number;
    regressions: Record<string, { before: number; after: number }>;
    improvements: Record<string, { before: number; after: number }>;
    passed: boolean;
  };
}
export interface DocSummary {
  id: string;
  filename: string | null;
  doc_type: string;
  created_at: string;
  needs_review: number;
  fields_total: number;
  model: string;
  latency_ms: number;
  status: 'review' | 'cleared';
}
export interface Stats {
  documents: number;
  fields_extracted: number;
  auto_approved: number;
  in_review: number;
  corrections: number;
  by_type: Record<string, number>;
  auto_rate: number;
}
export interface HistoryEvent {
  at: string;
  actor: string;
  kind: 'extracted' | 'flagged' | 'corrected';
  detail: string;
}
export interface Ops {
  documents: number; corrections: number; model?: string;
  p50_latency_ms?: number; p95_latency_ms?: number;
  avg_prompt_tokens?: number; avg_completion_tokens?: number;
  hosted_equivalent_usd?: number; actual_cost_usd?: number;
}

const json = async <T>(r: Response): Promise<T> => {
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
};

export const api = {
  base: BASE,
  health: () => fetch(`${BASE}/api/health`).then(json<Health>),
  documents: () => fetch(`${BASE}/api/documents`).then(json<DocSummary[]>),
  stats: () => fetch(`${BASE}/api/stats`).then(json<Stats>),
  history: (id: string) => fetch(`${BASE}/api/documents/${id}/history`).then(json<HistoryEvent[]>),
  exportDoc: (id: string) => fetch(`${BASE}/api/documents/${id}/export`).then(json<Record<string, unknown>>),
  document: (id: string) => fetch(`${BASE}/api/documents/${id}`).then(json<Extraction>),
  extract: (file: File, docType: string) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('doc_type', docType);
    return fetch(`${BASE}/api/extract`, { method: 'POST', body: fd }).then(json<Extraction>);
  },
  review: () => fetch(`${BASE}/api/review`).then(json<ReviewItem[]>),
  correct: (docId: string, field: string, value: string) => {
    const fd = new FormData();
    fd.append('field', field);
    fd.append('value', value);
    return fetch(`${BASE}/api/review/${docId}`, { method: 'POST', body: fd }).then(json<Extraction>);
  },
  evals: () => fetch(`${BASE}/api/evals`).then(json<EvalReport>),
  runEvals: () => fetch(`${BASE}/api/evals/run`, { method: 'POST' }).then(json<EvalReport>),
  ops: () => fetch(`${BASE}/api/ops`).then(json<Ops>),
};
