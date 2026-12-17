/** Same-origin API. Application key is kept in memory, never browser storage. */
let apiKey = '';
export function setApiKey(value) { apiKey = value; }
export async function api(path, body) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 300000);
  try {
    const response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', ...(apiKey ? { 'X-API-Key': apiKey } : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }), signal: controller.signal,
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401) throw new Error('Authentication required. Open Settings and enter your application API key.');
      const message = typeof result.detail === 'string' ? result.detail : 'Check the form fields and try again.';
      throw new Error(message);
    }
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('Request timed out. Refresh before retrying to check whether the operation completed.');
    throw error;
  } finally { clearTimeout(timeout); }
}
