/** Transparency and latency HUDs. The unverified-shown counter must read zero. */
import { useState } from 'react'
import { formatNumber } from '../lib/selectors'
import type { HudBuckets, HudCounters, LatencyStats } from '../types/app'

interface TransparencyHudProps {
  counters: HudCounters
  violations?: string[]
  /** Ids behind each counter; when present the counters become clickable. */
  buckets?: HudBuckets
  onOpenClaim?: (claimId: string) => void
}

type CounterKey = keyof HudBuckets

const COUNTER_TEST_IDS: Record<CounterKey, string> = {
  verified: 'claims-verified',
  rejected: 'claims-rejected',
  rewritten: 'claims-rewritten',
  shown: 'claims-shown',
  overlays: 'overlays-shown',
  unverified: 'unverified-shown',
}

export function TransparencyHud({
  counters,
  violations = [],
  buckets,
  onOpenClaim,
}: TransparencyHudProps) {
  const [open, setOpen] = useState<CounterKey | null>(null)
  const zero = counters.unverified_shown === 0
  const entries: { key: CounterKey; label: string; value: number }[] = [
    { key: 'verified', label: 'Verified', value: counters.claims_verified },
    { key: 'rejected', label: 'Rejected', value: counters.claims_rejected },
    { key: 'rewritten', label: 'Rewritten', value: counters.claims_rewritten },
    { key: 'shown', label: 'Shown', value: counters.claims_shown },
    { key: 'overlays', label: 'Overlays', value: counters.overlays_shown },
    { key: 'unverified', label: 'Unverified shown', value: counters.unverified_shown },
  ]
  return (
    <section className="hud" aria-labelledby="transparency-title" data-testid="transparency-hud">
      <h2 id="transparency-title">Transparency</h2>
      <dl className="hud-grid">
        {entries.map(({ key, label, value }) => {
          const danger = key === 'unverified' && !zero
          const expanded = open === key
          return (
            <div
              key={key}
              className={key === 'unverified' ? (danger ? 'hud-danger' : 'hud-ok') : undefined}
            >
              <dt>{label}</dt>
              <dd
                data-testid={COUNTER_TEST_IDS[key]}
                data-zero={key === 'unverified' ? String(zero) : undefined}
              >
                {buckets ? (
                  <button
                    type="button"
                    className="hud-counter"
                    aria-label={`${label}: ${value}`}
                    aria-expanded={expanded}
                    aria-controls={`hud-drill-${key}`}
                    onClick={() => setOpen(expanded ? null : key)}
                  >
                    {value}
                  </button>
                ) : (
                  value
                )}
              </dd>
            </div>
          )
        })}
      </dl>
      {open && buckets && (
        <ul id={`hud-drill-${open}`} className="hud-drill" data-testid={`hud-drill-${open}`}>
          {buckets[open].length === 0 && <li className="muted">none</li>}
          {buckets[open].map((id) => (
            <li key={id}>
              {onOpenClaim && open !== 'overlays' ? (
                <button type="button" className="link-button" onClick={() => onOpenClaim(id)}>
                  {id}
                </button>
              ) : (
                id
              )}
            </li>
          ))}
        </ul>
      )}
      {!zero && (
        <p className="danger" data-testid="unverified-warning">
          Unverified claims reached the screen: {counters.unverified_shown_claim_ids.join(', ')}
        </p>
      )}
      {violations.length > 0 && (
        <div className="contract-violations" data-testid="contract-violations">
          <h3>Contract violations</h3>
          <ul>
            {violations.map((violation, index) => (
              <li key={`${violation}-${index}`}>{violation}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

interface LatencyHudProps {
  latency: LatencyStats
  clientP50?: number | null
}export function LatencyHud({ latency, clientP50 = null }: LatencyHudProps) {
  return (
    <section className="hud" aria-labelledby="latency-title" data-testid="latency-hud">
      <h2 id="latency-title">Event-to-overlay latency</h2>
      <dl className="hud-grid">
        <div>
          <dt>p50</dt>
          <dd data-testid="latency-p50">{formatNumber(latency.p50_ms)} ms</dd>
        </div>
        <div>
          <dt>p95</dt>
          <dd data-testid="latency-p95">{formatNumber(latency.p95_ms)} ms</dd>
        </div>
        <div>
          <dt>Last</dt>
          <dd data-testid="latency-last">{formatNumber(latency.last_ms)} ms</dd>
        </div>
        <div>
          <dt>Client p50</dt>
          <dd data-testid="latency-client">{formatNumber(clientP50)} ms</dd>
        </div>
      </dl>
      <h3>Per stage (p50)</h3>
      <dl className="hud-grid stages">
        {Object.entries(latency.stages_p50_ms).map(([stage, value]) => (
          <div key={stage}>
            <dt>{stage}</dt>
            <dd data-testid={`stage-${stage}`}>{formatNumber(value)} ms</dd>
          </div>
        ))}
      </dl>
      <p className="muted small">
        Measured from the overlay's own latency fields ({latency.count} overlays) plus the browser receive time.
      </p>
    </section>
  )
}

interface HudsProps {
  counters: HudCounters
  latency: LatencyStats
  violations?: string[]
  clientP50?: number | null
  buckets?: HudBuckets
  onOpenClaim?: (claimId: string) => void
}

/** Both HUDs together, as laid out in the sidebar. */
export function Huds({
  counters,
  latency,
  violations = [],
  clientP50 = null,
  buckets,
  onOpenClaim,
}: HudsProps) {
  return (
    <div className="huds">
      <TransparencyHud
        counters={counters}
        violations={violations}
        buckets={buckets}
        onOpenClaim={onOpenClaim}
      />
      <LatencyHud latency={latency} clientP50={clientP50} />
    </div>
  )
}
