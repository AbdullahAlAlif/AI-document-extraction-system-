export async function api(path, options = {}) {
  const response = await fetch('/api' + path, options)
  if (!response.ok) {
    let message = 'Request failed (' + response.status + ')'
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (body.detail) message = 'Please check the submitted values.'
    } catch { /* Keep the HTTP status when the response is not JSON. */ }
    throw new Error(message)
  }
  return response.json()
}

export function jsonRequest(method, body) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function statusLabel(status) {
  return ({ queued: 'Queued', processing: 'Processing', completed: 'Completed',
    needs_review: 'Needs review', failed: 'Failed', ready: 'Ready',
    pending: 'Pending', indexing: 'Indexing' })[status] || status || 'Unknown'
}
