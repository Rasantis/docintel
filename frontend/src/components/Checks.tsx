import type { Check } from '../api';

/** Consistency checks.
 *
 *  A confidence score says how sure the model is that it read a number right.
 *  It says nothing about whether the numbers agree with each other — and an
 *  invoice whose subtotal and tax do not add up to its total has either been
 *  misread or been altered. Both are worth stopping for, and neither shows up
 *  in a confidence score. */
export default function Checks({ checks }: { checks: Check[] }) {
  if (!checks?.length) return null;
  const failed = checks.filter((c) => c.status === 'fail').length;
  const missing = checks.filter((c) => c.status === 'missing').length;

  return (
    <div className="checks">
      <div className="checks-head">
        <span className="checks-title">Consistency</span>
        <span className={`checks-verdict ${failed ? 'fail' : missing ? 'warn' : 'pass'}`}>
          {failed
            ? `${failed} problem${failed === 1 ? '' : 's'}`
            : missing
              ? 'incomplete'
              : 'all checks passed'}
        </span>
      </div>
      <ul>
        {checks.map((c) => (
          <li key={c.label} className={c.status}>
            <span className="ck-icon" aria-hidden="true">
              {c.status === 'pass' ? '✓' : c.status === 'fail' ? '✕' : '–'}
            </span>
            <span className="ck-body">
              <span className="ck-label">{c.label}</span>
              <span className="ck-detail">{c.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
