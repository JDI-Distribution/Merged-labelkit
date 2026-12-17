export class LabelKitHttpError extends Error {
  constructor(message, { status = 0, payload = null, url = '' } = {}) {
    super(message);
    this.name = 'LabelKitHttpError';
    this.status = status;
    this.payload = payload;
    this.url = url;
  }
}

export async function request(resource, options = {}, timeoutMs = 60000) {
  const controller = new AbortController();
  const externalSignal = options.signal;
  externalSignal?.throwIfAborted();
  const abort = () => controller.abort(externalSignal?.reason);
  externalSignal?.addEventListener('abort', abort, { once: true });
  const timer = timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    return await fetch(resource, { ...options, signal: controller.signal });
  } catch (error) {
    if (externalSignal?.aborted) throw error;
    if (error?.name === 'AbortError') {
      throw new LabelKitHttpError(`Request timed out after ${Math.round(timeoutMs / 1000)} seconds.`, { url: String(resource) });
    }
    throw error;
  } finally {
    clearTimeout(timer);
    externalSignal?.removeEventListener('abort', abort);
  }
}

async function checkedResponse(resource, options, timeoutMs) {
  const response = await request(resource, options, timeoutMs);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new LabelKitHttpError(payload.detail || payload.message || `Request failed with status ${response.status}.`, {
      status: response.status,
      payload,
      url: String(resource),
    });
  }
  return response;
}

export async function json(resource, options = {}, timeoutMs = 60000) {
  const response = await checkedResponse(resource, options, timeoutMs);
  return response.json().catch(() => ({}));
}

export async function blob(resource, options = {}, timeoutMs = 120000) {
  return (await checkedResponse(resource, options, timeoutMs)).blob();
}


export const apiClient = Object.freeze({ request, response: checkedResponse, json, blob, LabelKitHttpError });
globalThis.LabelKitAPI = apiClient;

function runtime() {
  return globalThis.__labelKitState?.runtime || {};
}

export function has(permission, config = runtime()) {
  return !!config?.permissions?.[permission];
}

export function allowBrowserCache(config = runtime()) {
  return config?.allow_browser_local_cache !== false;
}

export function allowLocalFallback(config = runtime()) {
  return config?.allow_local_json_fallback !== false;
}

export function userLabel(config = runtime()) {
  const user = config?.user || {};
  return user.email || user.name || 'Signed in';
}


export const permissions = Object.freeze({
  has,
  allowBrowserCache,
  allowLocalFallback,
  userLabel,
});

globalThis.LabelKitPermissions = permissions;

const activeUrls = new Set();

export function create(blob) {
  if (!(blob instanceof Blob)) throw new TypeError('A Blob is required to create a preview URL.');
  const url = URL.createObjectURL(blob);
  activeUrls.add(url);
  return url;
}

export function release(url) {
  if (!url) return;
  URL.revokeObjectURL(url);
  activeUrls.delete(url);
}

export function replace(previousUrl, blob) {
  if (previousUrl) release(previousUrl);
  return create(blob);
}

export function releaseAll() {
  [...activeUrls].forEach(release);
}


export const previewManager = Object.freeze({ create, release, replace, releaseAll });
globalThis.LabelKitPreview = previewManager;

globalThis.addEventListener?.('pagehide', releaseAll);
