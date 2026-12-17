/** Same-origin API. Application key is kept in memory, never browser storage. */
let apiKey = '';
let workspace = '';
export function setWorkspace(value) { workspace = value; }
export function setApiKey(value) { apiKey = value; }
export async function api(path, body) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 300000);
  try {
    const response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', ...(apiKey ? { 'X-API-Key': apiKey } : {}), ...(workspace ? { 'X-Workspace': workspace } : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }), signal: controller.signal,
    });
    let result;
    try { result = await response.json(); }
    catch {
      if (!response.ok) { const error = new Error(`Backend HTTP ${response.status}. Please retry when the provider is available.`); error.status = response.status; throw error; }
      throw new Error('The backend returned an invalid response.');
    }
    if (!response.ok) {
      if (response.status === 401) { const error = new Error('Enter a valid workspace access key.'); error.status = 401; throw error; }
      const message = typeof result.detail === 'string' ? result.detail : 'Check the form fields and try again.';
      throw new Error(message);
    }
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('Request timed out. Refresh before retrying to check whether the operation completed.');
    throw error;
  } finally { clearTimeout(timeout); }
}
