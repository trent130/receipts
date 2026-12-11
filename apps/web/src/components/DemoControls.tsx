/** Demo mode: corrupt a verified claim, show rejection, hint, rewrite and re-verification. */
import { useState } from 'react'
import type { Claim } from '../types/contracts'
import type { DemoOperator, Injection } from '../types/app'

interface DemoControlsProps {
  demoMode: boolean
  candidates: Claim[]
  operators: DemoOperator[]
  injection: Injection | null
  busy?: boolean
  onInject: (payload: { claim_id?: string; operator?: string }) => void
}

function enText(claim: Claim): string {
  return claim.renderings.find((rendering) => rendering.lang === 'en')?.text ?? '(no English rendering)'
}

export function DemoControls({ demoMode, candidates, operators, injection, busy = false, onInject }: DemoControlsProps) {
  const [claimId, setClaimId] = useState('')
  const [operator, setOperator] = useState('')
  if (!demoMode) {
    return (
      <section className="hud" data-testid="demo-controls">
        <h2>Demo controls</h2>
        <p className="muted">Demo mode is off. Set RECEIPTS_DEMO_MODE=1 on the API to enable injection.</p>
      </section>
    )
  }
  return (
    <section className="hud" aria-labelledby="demo-title" data-testid="demo-controls">
      <h2 id="demo-title">Demo controls</h2>
      <div className="demo-form">
        <label>
          Claim
          <select value={claimId} onChange={(event) => setClaimId(event.target.value)} disabled={busy}>
            <option value="">most recent verified</option>
            {candidates.map((claim) => (
              <option key={claim.claim_id} value={claim.claim_id}>
                {claim.claim_id} · {enText(claim).slice(0, 48)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Operator
          <select value={operator} onChange={(event) => setOperator(event.target.value)} disabled={busy}>
            <option value="">auto for the claim</option>
            {operators.map((entry) => (
              <option key={entry.operator} value={entry.operator}>
                {entry.operator} → {entry.failure_code}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() => onInject({ claim_id: claimId || undefined, operator: operator || undefined })}
        >
          Inject a bad claim
        </button>
      </div>

      {injection && (
        <div className="injection" data-testid="injection-result">
          <p>
            <span className="badge danger">{injection.failure_code}</span>{' '}
            <span className="muted small">operator {injection.operator}</span>{' '}
            <span className="badge ok" data-testid="injection-not-shown">
              never shown
            </span>
          </p>
          <h3>Original (verified)</h3>
          <p data-testid="injection-original">{enText(injection.original_claim)}</p>
          <h3>Injected claim</h3>
          <p data-testid="injection-corrupted">{enText(injection.corrupted_claim)}</p>
          <h3>Verifier rejection</h3>
          <p data-testid="injection-rejection">
            {injection.rejection.status} · {injection.rejection.failure_codes.join(', ')}
          </p>
          <p className="rewrite-hint" data-testid="injection-hint">
            Rewrite hint: {injection.rewrite_hint}
          </p>
          <h3>Rewritten claim</h3>
          <p data-testid="injection-rewritten">{enText(injection.rewritten_claim)}</p>
          <h3>Re-verification</h3>
          <p data-testid="injection-verification">
            <span className="badge ok">{injection.verification.status}</span> attempt{' '}
            {injection.verification.attempt}
          </p>
        </div>
      )}
    </section>
  )
}
