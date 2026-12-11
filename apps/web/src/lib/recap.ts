/** Evidence helpers shared by recap sections and overlays. */
import type { Claim } from '../types/contracts'

/** Event ids behind a set of claims, following `depends_on` (causal claims cite no events directly). */
export function overlayEventIdsForClaims(claimIds: string[], claims: Map<string, Claim>): string[] {
  const ids = new Set<string>()
  const visit = (claimId: string, depth: number): void => {
    if (depth > 4) return
    const claim = claims.get(claimId)
    if (!claim) return
    for (const evidence of claim.evidence) {
      if (evidence.kind === 'event') ids.add(evidence.event_id)
      if (evidence.kind === 'seq_range') {
        for (let seq = evidence.from_seq; seq <= evidence.to_seq; seq += 1) {
          ids.add(`ev_${String(seq).padStart(7, '0')}`)
        }
      }
    }
    for (const dependency of claim.depends_on) visit(dependency, depth + 1)
  }
  for (const claimId of claimIds) visit(claimId, 0)
  return [...ids].sort()
}
