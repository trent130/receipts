/** Evidence chip: the claim ids and event ids behind an overlay or recap section. */
interface EvidenceChipProps {
  claimIds: string[]
  eventIds?: string[]
  onOpen: () => void
  compact?: boolean
}

export function EvidenceChip({ claimIds, eventIds = [], onOpen, compact = false }: EvidenceChipProps) {
  const label = [
    claimIds.length > 0 ? `claims ${claimIds.join(', ')}` : null,
    eventIds.length > 0 ? `events ${eventIds.join(', ')}` : null,
  ]
    .filter(Boolean)
    .join('; ')
  return (
    <button
      type="button"
      className={`evidence-chip${compact ? ' compact' : ''}`}
      onClick={onOpen}
      aria-label={`Open evidence: ${label || 'no citations'}`}
      title={label || 'Open evidence'}
      data-testid="evidence-chip"
    >
      <span aria-hidden="true">◆</span>
      <span className="evidence-chip-text">{compact ? `${claimIds.length + eventIds.length} sources` : label || 'evidence'}</span>
    </button>
  )
}
