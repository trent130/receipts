/** Evidence panel: the claim in words, its evidence, verdict checks, lineage and rewrites. */
import { useEffect, useRef } from 'react'
import type { ClaimDetail } from '../types/app'
import { describeAssertion, formatNumber, verdictLabel } from '../lib/selectors'
import type { Claim } from '../types/contracts'

interface ClaimPanelProps {
  detail: ClaimDetail | null
  onClose: () => void
}

function evidenceLabel(evidence: Claim['evidence'][number]): string {
  if (evidence.kind === 'event') return `event ${evidence.event_id}`
  if (evidence.kind === 'seq_range') return `events ${evidence.from_seq}–${evidence.to_seq}`
  return `snapshot ${evidence.snapshot_id} (as of seq ${evidence.as_of_seq})`
}

export function ClaimPanel({ detail, onClose }: ClaimPanelProps) {
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (detail) closeRef.current?.focus()
  }, [detail])
  if (!detail) return null
  const { claim, latest_verdict: verdict, lineage, verdict_history: history } = detail

  return (
    <section
      className="claim-panel"
      role="dialog"
      aria-modal="true"
      aria-labelledby="claim-panel-title"
      data-testid="claim-panel"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onClose()
      }}
    >
      <header className="claim-panel-header">
        <h2 id="claim-panel-title">
          {claim.claim_id}{' '}
          <span className={`badge ${detail.verified ? 'ok' : 'danger'}`}>
            {detail.verified ? (detail.usable ? 'verified' : 'verified · superseded') : 'not verified'}
          </span>
        </h2>
        <button ref={closeRef} type="button" className="icon-button" onClick={onClose} aria-label="Close evidence panel">
          ×
        </button>
      </header>

      <p className="claim-assertion" data-testid="claim-assertion">
        {describeAssertion(claim.assertion)}
      </p>
      <p className="muted small">
        produced by {claim.produced_by.agent} v{claim.produced_by.agent_version} · as of seq {claim.as_of_seq} · salience{' '}
        {formatNumber(claim.salience)}
      </p>

      <h3>Renderings</h3>
      <ul className="plain-list">
        {claim.renderings.map((rendering) => (
          <li key={rendering.lang}>
            <span className="badge">{rendering.lang}</span> {rendering.text}{' '}
            <span className="muted small">
              ({rendering.origin}
              {rendering.human_reviewed ? ', human reviewed' : ', not human reviewed'})
            </span>
          </li>
        ))}
      </ul>

      <h3>Evidence</h3>
      {claim.evidence.length === 0 ? (
        <p className="muted">No direct evidence; this claim depends on other claims.</p>
      ) : (
        <ul className="plain-list" data-testid="claim-evidence">
          {claim.evidence.map((evidence, index) => (
            <li key={`${evidence.kind}-${index}`}>
              {evidenceLabel(evidence)} {evidence.role ? <span className="muted small">({evidence.role})</span> : null}
            </li>
          ))}
        </ul>
      )}

      <h3>Verdict</h3>
      {verdict === null ? (
        <p className="danger">No verdict exists, so this claim is never shown.</p>
      ) : (
        <div data-testid="claim-verdict">
          <p>
            <span className={`badge ${verdict.status === 'verified' ? 'ok' : 'danger'}`}>{verdictLabel(verdict)}</span>{' '}
            <span className="muted small">
              attempt {verdict.attempt} · verifier v{verdict.verifier.version} · {verdict.latency_ms} ms
            </span>
          </p>
          {detail.recomputed_value !== null && (
            <p data-testid="recomputed-value">
              Recomputed value: <strong>{formatNumber(detail.recomputed_value)}</strong>
            </p>
          )}
          <table className="checks">
            <caption className="visually-hidden">Verifier checks</caption>
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Status</th>
                <th scope="col">Expected</th>
                <th scope="col">Observed</th>
              </tr>
            </thead>
            <tbody>
              {verdict.checks.map((check, index) => (
                <tr key={`${check.check}-${index}`} className={check.status === 'fail' ? 'fail' : undefined}>
                  <td>{check.check.replaceAll('_', ' ')}</td>
                  <td>{check.status}</td>
                  <td>{check.expected === undefined ? '–' : String(check.expected)}</td>
                  <td>
                    {check.observed === undefined ? '–' : String(check.observed)}
                    {check.detail ? <span className="muted small"> · {check.detail}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {verdict.rewrite_hint && <p className="rewrite-hint">Rewrite hint: {verdict.rewrite_hint}</p>}
        </div>
      )}

      <h3>Lineage and rewrites</h3>
      {lineage.length === 0 && history.length <= 1 ? (
        <p className="muted">No lineage; first attempt.</p>
      ) : (
        <>
          <ul className="plain-list" data-testid="claim-lineage">
            {lineage.map((item) => (
              <li key={`${item.relation}-${item.claim_id}`}>
                <span className="badge">{item.relation.replaceAll('_', ' ')}</span> {item.claim_id}{' '}
                <span className="muted small">{item.verified ? 'verified' : 'not verified'}</span>
              </li>
            ))}
          </ul>
          <ol className="plain-list">
            {history.map((attempt) => (
              <li key={attempt.verdict_id}>
                {attempt.verdict_id} · attempt {attempt.attempt} · {verdictLabel(attempt)}
                {attempt.rewrite_hint ? <span className="muted small"> · {attempt.rewrite_hint}</span> : null}
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
