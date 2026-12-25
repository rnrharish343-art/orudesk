// Centralized authenticated FastAPI client.
// Attaches Neon Auth Bearer JWTs, retries once after refreshing on 401,
// and leaves backend authorization (403) as the final authority.
(() => {
  class ApiError extends Error {
    constructor(status, code, message, data = null) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.code = code;
      this.data = data;
    }
  }

  async function readJsonSafely(response) {
    if (response.status === 204) return null;
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) return null;
    try {
      return await response.json();
    } catch {
      return null;
    }
  }

  function extractDetail(data, fallback) {
    if (typeof data?.detail === 'string' && data.detail.trim()) return data.detail.trim();
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const first = data.detail[0];
      if (typeof first?.msg === 'string') return first.msg;
    }
    if (typeof data?.message === 'string' && data.message.trim()) return data.message.trim();
    return fallback;
  }

  function createApiClient({
    baseUrl = '',
    auth,
    fetchImpl = (...args) => fetch(...args),
    onUnauthorized = () => {}
  } = {}) {
    const normalizedBase = String(baseUrl || '').trim().replace(/\/+$/, '');
    let unauthorizedHandler = onUnauthorized;

    function setUnauthorizedHandler(handler) {
      unauthorizedHandler = typeof handler === 'function' ? handler : () => {};
    }

    function notifyUnauthorized(error) {
      try {
        unauthorizedHandler(error);
      } catch {
        // Ignore UI handler errors.
      }
    }

    async function request(path, { method = 'GET', body, requiresAuth = true, _retried = false } = {}) {
      if (!normalizedBase) {
        throw new ApiError(0, 'unconfigured', 'API base URL is not configured.');
      }

      const headers = {
        Accept: 'application/json'
      };

      if (requiresAuth) {
        if (!auth || typeof auth.getAccessToken !== 'function') {
          const error = new ApiError(401, 'unauthenticated', 'Authentication client is unavailable.');
          notifyUnauthorized(error);
          throw error;
        }

        let token;
        try {
          token = await auth.getAccessToken({ forceRefresh: _retried });
        } catch (authError) {
          const status = authError?.status || 401;
          const code = authError?.code || 'unauthenticated';
          const error = new ApiError(
            code === 'network' ? 0 : status,
            code,
            authError?.message || 'Please sign in to continue.'
          );
          if (code === 'session_expired' || code === 'unauthenticated') {
            notifyUnauthorized(error);
          }
          throw error;
        }

        headers.Authorization = `Bearer ${token}`;
      }

      if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
      }

      const normalizedPath = path.startsWith('/') ? path : `/${path}`;
      let response;
      try {
        // allow_credentials is false on FastAPI; send only the Authorization header.
        response = await fetchImpl(`${normalizedBase}${normalizedPath}`, {
          method,
          credentials: 'omit',
          headers,
          body: body !== undefined ? JSON.stringify(body) : undefined
        });
      } catch {
        throw new ApiError(0, 'network', 'Network error. Could not reach the OruDesk API.');
      }

      const data = await readJsonSafely(response);

      if (response.status === 401 && requiresAuth) {
        if (!_retried && auth?.getState?.().authenticated) {
          return request(path, { method, body, requiresAuth, _retried: true });
        }
        if (typeof auth?.clearSession === 'function') {
          auth.clearSession();
        }
        const error = new ApiError(
          401,
          'session_expired',
          extractDetail(data, 'Your session has expired. Please sign in again.'),
          data
        );
        notifyUnauthorized(error);
        throw error;
      }

      if (response.status === 403) {
        throw new ApiError(
          403,
          'forbidden',
          extractDetail(data, 'You do not have permission to perform this action.'),
          data
        );
      }

      if (response.status === 503) {
        throw new ApiError(
          503,
          'unavailable',
          extractDetail(data, 'The service is temporarily unavailable.'),
          data
        );
      }

      if (!response.ok) {
        throw new ApiError(
          response.status,
          response.status === 422 ? 'validation' : 'server',
          extractDetail(data, `Request failed with status ${response.status}.`),
          data
        );
      }

      return data;
    }

    return Object.freeze({
      ApiError,
      request,
      setUnauthorizedHandler,
      health: () => request('/health', { requiresAuth: false }),
      listBusinesses: () => request('/businesses'),
      getBusiness: businessId => request(`/businesses/${encodeURIComponent(businessId)}`),
      createBusiness: payload => request('/businesses', { method: 'POST', body: payload })
    });
  }

  const runtimeExports = { createApiClient, ApiError };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = runtimeExports;
  }
  if (typeof window !== 'undefined') {
    window.OruDeskApiFactory = Object.freeze(runtimeExports);
    window.OruDeskApi = createApiClient({
      baseUrl: window.OruDeskConfig?.apiBaseUrl || '',
      auth: window.OruDeskAuth
    });
  }
})();
