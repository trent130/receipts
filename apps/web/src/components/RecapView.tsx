/** Half-time / full-time recap, section by section, each with its evidence chip. */
import type { Claim, Recap } from '../types/contracts'
import { overlayEventIdsForClaims } from '../lib/recap'
import { EvidenceChip } from './EvidenceChip'

export type RecapKind = 'half_time' | 'full_time'

interface RecapViewProps {
  recap: Recap | null
  claims: Map<string, Claim>
  onChipClick: (claimIds: string[], eventIds: string[]) => void
  selectedKind?: RecapKind
  onSelectKind?: (kind: RecapKind) => void
}

export function RecapView({
  recap,
  claims,
  onChipClick,
  selectedKind = 'half_time',
  onSelectKind,
}: RecapViewProps) {
  return (
    <section className="recap" aria-labelledby="recap-title" data-testid="recap-view">
      <h2 id="recap-title">
        {recap ? (recap.kind === 'half_time' ? 'Half-time recap' : 'Full-time recap') : 'Recap'}{' '}
        {recap && <span className="badge">{recap.lang}</span>}
      </h2>
      <div className="recap-tabs" role="tablist" aria-label="Recap kind">
        {(['half_time', 'full_time'] as RecapKind[]).map((kind) => (
          <button
            key={kind}
            id={`recap-tab-${kind}`}
            type="button"
            role="tab"
            aria-controls="recap-panel"
            aria-selected={selectedKind === kind}
            className={selectedKind === kind ? 'chip active' : 'chip'}
            onClick={() => onSelectKind?.(kind)}
          >
            {kind === 'half_time' ? 'Half-time' : 'Full-time'}
          </button>
        ))}
      </div>
      <div
        id="recap-panel"
        role="tabpanel"
        aria-labelledby={`recap-tab-${selectedKind}`}
        data-testid="recap-panel"
      >
        {!recap && <p className="muted">No recap yet for this point in the match.</p>}
        {recap?.sections.map((section, index) => {
          const eventIds = overlayEventIdsForClaims(section.claim_ids, claims)
          return (
            <article className="recap-section" key={`${section.heading}-${index}`}>
              <h3>{section.heading.replaceAll('_', ' ')}</h3>
              <p>{section.text}</p>
              <EvidenceChip claimIds={section.claim_ids} eventIds={eventIds} onOpen={() => onChipClick(section.claim_ids, eventIds)} />
            </article>
          )
        })}
      </div>
    </section>
  )
}
