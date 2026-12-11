/** Timed overlays by kind and slot. Render payloads only; never recompute content. */
import type { Claim, Overlay } from '../types/contracts'
import type { OverlayEnvelope } from '../types/app'
import { formatMetricValue, formatNumber, overlayClaimIds, overlayEventIds, selectActiveOverlays, filterReviewed } from '../lib/selectors'
import { EvidenceChip } from './EvidenceChip'

export interface OverlayLayerProps {
  overlays: OverlayEnvelope[]
  clockMs: number
  claims: Map<string, Claim>
  teamNames?: Map<string, string>
  playerPositions?: Map<string, { x: number; y: number }>
  demoMode?: boolean
  onChipClick?: (claimIds: string[], eventIds: string[]) => void
}

type LowerThird = Extract<Overlay, { kind: 'lower_third' }>
type StatCard = Extract<Overlay, { kind: 'stat_card' }>
type MomentumBar = Extract<Overlay, { kind: 'momentum_bar' }>
type PlayerTag = Extract<Overlay, { kind: 'player_tag' }>

export const MOMENTUM_TRANSITION = 'width 480ms cubic-bezier(0.2, 0.8, 0.2, 1)'

/**
 * One persistent element per team so successive momentum documents *animate*
 * instead of remounting: React keeps the row and fill nodes (keyed by team id,
 * never by overlay id) and only the width style changes, which the CSS
 * transition interpolates. Each team has its own scale; nothing is normalized.
 */
function MomentumBars({ items, teamNames }: { items: OverlayEnvelope[]; teamNames: Map<string, string> }) {
  const current = items[0]
  if (!current) return null
  const overlay = current.overlay as MomentumBar
  return (
    <div className="momentum" data-testid={`overlay-${overlay.overlay_id}`}>
      <div className="momentum-title">{overlay.payload.metric.replaceAll('_', ' ')}</div>
      {overlay.payload.values.map((entry) => (
        <div className="momentum-row" key={entry.team_id} data-testid={`momentum-row-${entry.team_id}`}>
          <span className="momentum-team">{teamNames.get(entry.team_id) ?? entry.team_id}</span>
          <div className="momentum-track" aria-hidden="true">
            <div
              className="momentum-fill"
              style={{ width: `${entry.value}%`, transition: MOMENTUM_TRANSITION }}
              data-testid={`momentum-${entry.team_id}`}
              data-value={entry.value}
            />
          </div>
          <span className="momentum-value">{formatNumber(entry.value)}</span>
        </div>
      ))}
      <div className="momentum-note">Independent scale per team, not a share of 100.</div>
    </div>
  )
}

export function OverlayLayer({
  overlays,
  clockMs,
  claims,
  teamNames = new Map(),
  playerPositions = new Map(),
  demoMode = true,
  onChipClick = () => undefined,
}: OverlayLayerProps) {
  const visible = filterReviewed(overlays, demoMode)
  const active = selectActiveOverlays(clockMs, visible)
  const byKind = (kind: string) => active.filter((item) => item.overlay.kind === kind)

  return (
    <div className="overlay-layer" data-testid="overlay-layer">
      <div className="overlay-slot slot-momentum" data-testid="slot-momentum">
        <MomentumBars items={byKind('momentum_bar')} teamNames={teamNames} />
      </div>

      <div className="overlay-slot slot-tag" data-testid="slot-tag">
        {byKind('player_tag').map((item) => {
          const overlay = item.overlay as PlayerTag
          const position = playerPositions.get(overlay.payload.player_id)
          if (!position) return null
          const left = `${(position.x / 105) * 100}%`
          const top = `${((68 - position.y) / 68) * 100}%`
          return (
            <div
              key={overlay.overlay_id}
              className="player-tag"
              style={{ left, top }}
              data-testid={`tag-${overlay.payload.player_id}`}
            >
              <span className="player-tag-name">{overlay.payload.player_id}</span>
              {overlay.payload.indicator && (
                <span className="player-tag-indicator" data-testid="tag-indicator">
                  {overlay.payload.indicator.metric === 'speed_kmh'
                    ? `${formatMetricValue(overlay.payload.indicator.observed, 'kmh')}`
                    : `${formatMetricValue(overlay.payload.indicator.observed, 'km')}`}
                </span>
              )}
            </div>
          )
        })}
      </div>

      <div className="overlay-slot slot-stat" data-testid="slot-stat">
        {byKind('stat_card').map((item) => {
          const overlay = item.overlay as StatCard
          const claimIds = overlayClaimIds(overlay)
          const eventIds = overlayEventIds(overlay, claims)
          return (
            <div key={overlay.overlay_id} className="stat-card" data-testid={`overlay-${overlay.overlay_id}`}>
              <div className="stat-card-title">Match numbers</div>
              <dl>
                {overlay.payload.metrics.map((metric) => (
                  <div className="stat-row" key={metric.claim_id}>
                    <dt>
                      {metric.subject.entity_id} · {metric.metric.replaceAll('_', ' ')}
                    </dt>
                    <dd>{formatMetricValue(metric.value, metric.unit)}</dd>
                  </div>
                ))}
              </dl>
              <EvidenceChip claimIds={claimIds} eventIds={eventIds} onOpen={() => onChipClick(claimIds, eventIds)} />
            </div>
          )
        })}
      </div>

      <div className="overlay-slot slot-lower" data-testid="slot-lower">
        {byKind('lower_third').map((item) => {
          const overlay = item.overlay as LowerThird
          const claimIds = overlayClaimIds(overlay)
          const eventIds = overlayEventIds(overlay, claims)
          return (
            <div key={overlay.overlay_id} className="lower-third" data-testid={`overlay-${overlay.overlay_id}`}>
              <div className="lower-third-kicker">{overlay.payload.kicker.replaceAll('_', ' ')}</div>
              <p className="lower-third-text">{overlay.payload.text}</p>
              <div className="lower-third-footer">
                {!item.human_reviewed && !demoMode && (
                  <span className="review-marker" title="Machine generated, not human reviewed">
                    unreviewed
                  </span>
                )}
                <EvidenceChip claimIds={claimIds} eventIds={eventIds} onOpen={() => onChipClick(claimIds, eventIds)} />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
