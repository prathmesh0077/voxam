let csrf

export async function api(path, method = 'GET', body, contentType) {
  const headers = {}
  if (method !== 'GET') headers['X-CSRF-Token'] = csrf
  if (body && !(body instanceof FormData)) headers['Content-Type'] = contentType || 'application/json'
  const response = await fetch('/api' + path, {
    method, headers, body: body && headers['Content-Type'] === 'application/json' ? JSON.stringify(body) : body,
    signal: AbortSignal.timeout(12000),
  })
  const text = await response.text()
  let result
  if (text) {
    try { result = JSON.parse(text) }
    catch { throw new Error('Voxam returned an unexpected response.') }
  }
  if (!response.ok) throw new Error(result?.detail || result?.message || 'The request could not be completed.')
  if (result?.csrf) csrf = result.csrf
  return result
}

export const date = value => value ? new Date(value).toLocaleString([], {
  dateStyle: 'medium', timeStyle: 'short',
}) : '—'

export const readable = value => (value || '').toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
