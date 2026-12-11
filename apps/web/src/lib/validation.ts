/** Development-time validation of every incoming contract document (requirement 8.2). */
import Ajv2020 from 'ajv/dist/2020'
import schemas from '../types/schemas.json'

export type DocKind =
  | 'event'
  | 'claim'
  | 'verdict'
  | 'overlay'
  | 'profile'
  | 'matchstate'
  | 'recap'
  | 'snapshot'

const SCHEMA_IDS: Record<DocKind, string> = {
  event: 'urn:receipts:schema:v1:event',
  claim: 'urn:receipts:schema:v1:claim',
  verdict: 'urn:receipts:schema:v1:verdict',
  overlay: 'urn:receipts:schema:v1:overlay',
  profile: 'urn:receipts:schema:v1:profile',
  matchstate: 'urn:receipts:schema:v1:match-state',
  recap: 'urn:receipts:schema:v1:recap',
  snapshot: 'urn:receipts:schema:v1:snapshot',
}

export const VALIDATION_ENABLED: boolean =
  import.meta.env.DEV || import.meta.env.MODE === 'test' || import.meta.env.VITE_VALIDATE === '1'

const ajv = new Ajv2020({ strict: false, allErrors: true, validateFormats: false })
for (const schema of schemas) ajv.addSchema(schema)

/** [] means valid (or validation disabled outside development). */
export function validateDoc(kind: DocKind, doc: unknown): string[] {
  if (!VALIDATION_ENABLED) return []
  const validate = ajv.getSchema(SCHEMA_IDS[kind])
  if (!validate) return [`${kind}: no validator registered`]
  if (validate(doc)) return []
  return (validate.errors ?? []).map((error) => {
    const extra = (error.params as { additionalProperty?: string }).additionalProperty
    const detail = extra ? `must not have additional property ${extra}` : (error.message ?? 'invalid')
    return `${kind}${error.instancePath || '/'}: ${detail}`
  })
}
