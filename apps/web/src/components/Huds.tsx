/** Transparency and latency HUDs. The unverified-shown counter must read zero. */
import { formatNumber } from '../lib/selectors'
import type { HudCounters, LatencyStats } from '../types/app'

interface TransparencyHudProps {
  counters: HudCounters
  violations?: string[]
}

export function TransparencyHud({ counters, violations = [] }: TransparencyHudProps) {
  const zero = counters.unverified_shown === 0
  return (
    <section className="hud" aria-labelledby="transparency-title" data-testid="transparency-hud">
      <h2 id="transparency-title">Transparency</h2>
      <dl className="hud-grid">
        <div>
          <dt>Verified</dt>
          <dd data-testid="claims-verified">{counters.claims_verified}</dd>
        </div>
        <div>
          <dt>Rejected</dt>
          <dd data-testid="claims-rejected">{counters.claims_rejected}</dd>
        </div>
        <div>
          <dt>Rewritten</dt>
          <dd data-testid="claims-rewritten">{counters.claims_rewritten}</dd>
        </div>
        <div>
          <dt>Shown</dt>
          <dd data-testid="claims-shown">{counters.claims_shown}</dd>
        </div>
        <div>
          <dt>Overlays</dt>
          <dd data-testid="overlays-shown">{counters.overlays_shown}</dd>
        </div>
        <div className={zero ? 'hud-ok' : 'hud-danger'}>
          <dt>Unverified shown</dt>
          <dd data-testid="unverified-shown" data-zero={zero}>
            {counters.unverified_shown}
          </dd>
        </div>
      </dl>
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
}

/** Both HUDs together, as laid out in the sidebar. */
export function Huds({ counters, latency, violations = [], clientP50 = null }: HudsProps) {
  return (
    <div className="huds">
      <TransparencyHud counters={counters} violations={violations} />
      <LatencyHud latency={latency} clientP50={clientP50} />
    </div>
  )
}
