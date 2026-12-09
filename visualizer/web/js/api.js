// The visualizer's only door to Norn: its own server, which calls the real command.
async function request(path, options = {}) {
  const response = await fetch(path, { cache: 'no-store', ...options });
  const body = await response.json().catch(() => ({ error: 'BAD_RESPONSE' }));
  return { status: response.status, body };
}

export const get = (path) => request(path).then((r) => r.body);

export const post = (path, data = {}) => request(path, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'X-Norn-UI': '1' },
  body: JSON.stringify(data),
}).then((r) => r.body);
