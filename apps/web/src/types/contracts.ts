/**
 * App-facing names for the generated contract types.
 * Generated from contracts/schemas by scripts/gen-types.mjs; never hand-edit
 * the files under ./generated.
 */
export type { MatchEventV1 as MatchEvent } from './generated/event'
export type { TimedOverlayInstructionV1 as Overlay } from './generated/overlay'
export type { ClaimWithEvidenceV1 as Claim } from './generated/claim'
export type { VerifierVerdictV1 as Verdict } from './generated/verdict'
export type { PersonalizationProfileV1 as Profile } from './generated/profile'
export type { MatchStateV1 as MatchState } from './generated/match-state'
export type { MatchRecapV1 as Recap } from './generated/recap'
export type { StatsSnapshotV1 as Snapshot } from './generated/snapshot'
export type { VerifierEvalLabelV1 as EvalLabel } from './generated/eval-label'
export type { EvalSetManifestV1 as EvalManifest } from './generated/eval-manifest'
export type { ReceiptsSharedDefinitionsV1 as Common } from './generated/common'

export type {
  Event__MatchMetadataPayload,
  Event__TrackingFrameEvent,
  Event__TrackingFramePayload,
} from './generated/event'
export type {
  Overlay__LowerThirdOverlay,
  Overlay__LowerThirdPayload,
  Overlay__MomentumBarOverlay,
  Overlay__PlayerTagOverlay,
  Overlay__StatCardOverlay,
} from './generated/overlay'
export type { Claim__Rendering } from './generated/claim'
export type { Common__MetricId } from './generated/claim'
