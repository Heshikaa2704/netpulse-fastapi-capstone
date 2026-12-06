export class PermissionError extends Error {}

export async function authenticatedFetch(path: string, token: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(path, { ...options, headers })
  if (response.status === 401) window.dispatchEvent(new CustomEvent('netpulse:expired', { detail: token }))
  if (response.status === 403) throw new PermissionError('Permission denied')
  return response
}