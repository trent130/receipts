#!/usr/bin/env node
/**
 * Generate TypeScript types from the frozen JSON Schemas in contracts/schemas.
 *
 *   node scripts/gen-types.mjs          write src/types/generated/*.ts and schemas.json
 *   node scripts/gen-types.mjs --check  fail if the committed output is stale
 *
 * The schemas reference each other by URN ($ref: urn:receipts:schema:v1:common#/$defs/X).
 * We rewrite those to local JSON-Pointer definitions before handing each schema to
 * json-schema-to-typescript, so no network access or schema registry is needed.
 */
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { compile } from 'json-schema-to-typescript'

const here = dirname(fileURLToPath(import.meta.url))
const webRoot = resolve(here, '..')
const repoRoot = resolve(webRoot, '..', '..')
const schemaDir = join(repoRoot, 'contracts', 'schemas')
const outDir = join(webRoot, 'src', 'types', 'generated')
const schemasOut = join(webRoot, 'src', 'types', 'schemas.json')
const check = process.argv.includes('--check')

const URN = 'urn:receipts:schema:v1:'
const files = readdirSync(schemaDir).filter((f) => f.endsWith('.schema.json')).sort()
const schemas = files.map((f) => JSON.parse(readFileSync(join(schemaDir, f), 'utf8')))

const pascal = (value) =>
  value
    .split(/[-_]/)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join('')

/** Make every intra-schema ref absolute so cross-schema inlining has full context. */
function qualify(node, name) {
  if (Array.isArray(node)) return node.map((item) => qualify(item, name))
  if (node && typeof node === 'object') {
    if (typeof node.$ref === 'string' && node.$ref.startsWith('#/$defs/')) {
      const { $ref, ...rest } = node
      return { $ref: `${URN}${name}${$ref}`, ...qualify(rest, name) }
    }
    return Object.fromEntries(Object.entries(node).map(([key, value]) => [key, qualify(value, name)]))
  }
  return node
}

const byId = new Map(schemas.map((s) => [s.$id, qualify(s, s.$id.slice(URN.length))]))

/** Rewrite URN refs into local definitions, inlining the referenced subschemas. */
function localize(schema) {
  const definitions = {}
  const walk = (node) => {
    if (Array.isArray(node)) return node.map(walk)
    if (node && typeof node === 'object') {
      if (typeof node.$ref === 'string') {
        const match = /^urn:receipts:schema:v1:([a-z0-9-]+)(?:#\/\$defs\/(.+))?$/.exec(node.$ref)
        if (match) {
          const [, name, def] = match
          const key = def ? `${name}__${def}` : name
          if (!(key in definitions)) {
            definitions[key] = {}
            const target = def ? byId.get(URN + name)?.$defs?.[def] : byId.get(URN + name)
            if (target === undefined) throw new Error(`unresolved schema ref ${node.$ref}`)
            definitions[key] = walk(target)
          }
          const rest = Object.fromEntries(
            Object.entries(node)
              .filter(([k]) => k !== '$ref')
              .map(([k, v]) => [k, walk(v)]),
          )
          return { $ref: `#/definitions/${key}`, ...rest }
        }
      }
      return Object.fromEntries(Object.entries(node).map(([key, value]) => [key, walk(value)]))
    }
    return node
  }
  const resolved = walk(schema)
  if (Object.keys(definitions).length > 0) resolved.definitions = definitions
  return resolved
}

const outputs = new Map()
for (const schema of schemas) {
  const short = schema.$id.slice(URN.length)
  const typeName = pascal(short)
  const resolved = localize(byId.get(schema.$id))
  delete resolved.$defs
  resolved.title ??= typeName
  const types = await compile(resolved, typeName, {
    bannerComment: '',
    style: { singleQuote: true },
    additionalProperties: false,
  })
  outputs.set(join(outDir, `${short}.ts`), types.trimEnd() + '\n')
}

if (!check) {
  mkdirSync(outDir, { recursive: true })
  for (const [path, content] of outputs) writeFileSync(path, content)
  writeFileSync(schemasOut, JSON.stringify(schemas, null, 2) + '\n')
  console.log(`generated ${outputs.size} type files from ${schemas.length} schemas`)
} else {
  const stale = []
  for (const [path, content] of outputs) {
    let current = ''
    try {
      current = readFileSync(path, 'utf8')
    } catch {
      stale.push(path)
      continue
    }
    if (current !== content) stale.push(path)
  }
  let currentSchemas = ''
  try {
    currentSchemas = readFileSync(schemasOut, 'utf8')
  } catch {
    stale.push(schemasOut)
  }
  if (currentSchemas !== JSON.stringify(schemas, null, 2) + '\n') stale.push(schemasOut)
  if (stale.length > 0) {
    console.error('stale generated files, run pnpm gen:types:')
    for (const path of stale) console.error('  ' + path)
    process.exit(1)
  }
  console.log('generated types are up to date')
}
