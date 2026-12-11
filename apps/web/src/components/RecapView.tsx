/** Half-time / full-time recap, section by section, each with its evidence chip. */
import type { Claim, Recap } from '../types/contracts'
import { overlayEventIdsForClaims } from '../lib/recap'
import { EvidenceChip } from './EvidenceChip'

interface RecapViewProps {
  recap: Recap | null
  claims: Map<string, Claim>
  onChipClick: (claimIds: string[], eventIds: string[]) => void
}

export function RecapView({ recap, claims, onChipClick }: RecapViewProps) {
  if (!recap) return <p className="muted">No recap yet.</p>
  return (
    <section className="recap" aria-labelledby="recap-title" data-testid="recap-view">
      <h2 id="recap-title">
        {recap.kind === 'half_time' ? 'Half-time recap' : 'Full-time recap'}{' '}
        <span className="badge">{recap.lang}</span>
      </h2>
      {recap.sections.map((section, index) => {
        const eventIds = overlayEventIdsForClaims(section.claim_ids, claims)
        return (
          <article className="recap-section" key={`${section.heading}-${index}`}>
            <h3>{section.heading.replaceAll('_', ' ')}</h3>
            <p>{section.text}</p>
            <EvidenceChip claimIds={section.claim_ids} eventIds={eventIds} onOpen={() => onChipClick(section.claim_ids, eventIds)} />
          </article>
        )
      })}
    </section>
  )
}
