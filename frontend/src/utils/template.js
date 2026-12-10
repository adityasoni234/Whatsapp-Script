// Mirrors backend/app/services/templating.py so the editor can give instant feedback. The backend is authoritative.
export const VARIABLES = ['name', 'first_name', 'phone']
const VAR_RE = /\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g

export function extractVariables(body) {
  const out = []
  for (const m of (body || '').matchAll(VAR_RE)) if (!out.includes(m[1])) out.push(m[1])
  return out
}

export function templateProblems(body) {
  const problems = []
  if (!body || !body.trim()) problems.push('Template is empty')
  const unknown = extractVariables(body).filter((v) => !VARIABLES.includes(v))
  if (unknown.length) problems.push(`Unknown variables: ${unknown.map((v) => `{{${v}}}`).join(', ')}`)
  const stripped = (body || '').replace(VAR_RE, '')
  if (stripped.includes('{{') || stripped.includes('}}')) problems.push("Malformed placeholder: unmatched '{{' or '}}'")
  if ((body || '').length > 4000) problems.push('Template exceeds 4000 characters')
  return problems
}

export function renderPreview(body, values) {
  const empty = []
  const unknown = []
  const text = (body || '').replace(VAR_RE, (full, v) => {
    if (!VARIABLES.includes(v)) { if (!unknown.includes(v)) unknown.push(v); return full }
    const val = (values[v] ?? '').toString().trim()
    if (!val) { if (!empty.includes(v)) empty.push(v); return full }
    return val
  })
  return { text, empty, unknown }
}
