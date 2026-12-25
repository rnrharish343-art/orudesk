// Neon Auth (Managed Better Auth) browser client.
// Relies on Neon Auth's HttpOnly session cookie via credentials: 'include'.
// Short-lived EdDSA JWTs are kept strictly in memory (never in localStorage or window globals).
// Never logs tokens, passwords, or secrets.
(() => {
  const TOKEN_REFRESH_MARGIN_MS = 30 * 1000;

  class AuthError extends Error {
    constructor(code, message, status = 0) {
      super(message);
      this.name = 'AuthError';
      this.code = code;
      this.status = status;
    }
  }

  function decodeJwtExpMs(token) {
    if (typeof token !== 'string') return 0;
    const parts = token.split('.');
    if (parts.length !== 3) return 0;
    try {
      const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
      const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
      const payload = JSON.parse(atob(padded));
      return typeof payload.exp === 'number' ? payload.exp * 1000 : 0;
    } catch {
      return 0;
    }
  }

  function normalizeUser(rawUser) {
    if (!rawUser || typeof rawUser !== 'object') return null;
    const id = typeof rawUser.id === 'string' ? rawUser.id : '';
    const email = typeof rawUser.email === 'string' ? rawUser.email : '';
    const name = typeof rawUser.name === 'string' && rawUser.name.trim()
      ? rawUser.name.trim()
      : email;
    if (!id && !email) return null;
    return {
      id,
      name,
      email,
      emailVerified: Boolean(rawUser.emailVerified),
      image: typeof rawUser.image === 'string' ? rawUser.image : ''
    };
  }

  function validateHttpsBaseUrl(rawUrl) {
    if (typeof rawUrl !== 'string' || !rawUrl.trim()) return '';
    try {
      const parsed = new URL(rawUrl.trim());
      if (
        parsed.protocol !== 'https:' ||
        !parsed.hostname ||
        parsed.username ||
        parsed.password ||
        parsed.search ||
        parsed.hash
      ) {
        return '';
      }
      return rawUrl.trim().replace(/\/+$/, '');
    } catch {
      return '';
    }
  }

  async function readJsonSafely(response) {
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) return null;
    try {
      return await response.json();
    } catch {
      return null;
    }
  }

  function createAuthClient({ baseUrl = '', configError = '', fetchImpl = (...args) => fetch(...args), nowImpl = () => Date.now() } = {}) {
    const validatedBaseUrl = validateHttpsBaseUrl(baseUrl);
    let activeUser = null;
    let activeSession = null;
    let accessToken = '';
    let accessTokenExpMs = 0;
    let tokenRequestPromise = null;
    const listeners = new Set();

    function notify() {
      const snapshot = getState();
      listeners.forEach(listener => {
        try {
          listener(snapshot);
        } catch {
          // Listener errors must not break auth state transitions.
        }
      });
    }

    function setToken(token) {
      if (typeof token !== 'string' || !token.trim()) return;
      accessToken = token.trim();
      accessTokenExpMs = decodeJwtExpMs(accessToken);
    }

    function clearMemorySession({ emit = true } = {}) {
      activeUser = null;
      activeSession = null;
      accessToken = '';
      accessTokenExpMs = 0;
      if (emit) notify();
    }

    function getState() {
      return {
        configured: Boolean(validatedBaseUrl),
        configError: configError || (validatedBaseUrl ? '' : 'Neon Auth is not configured for this frontend.'),
        authenticated: Boolean(activeUser),
        user: activeUser ? { ...activeUser } : null,
        session: activeSession ? { ...activeSession } : null
      };
    }

    function ensureConfigured() {
      if (validatedBaseUrl) return;
      throw new AuthError(
        'unconfigured',
        configError || 'Neon Auth is not configured. Set orudesk-neon-auth-base to your Neon Auth HTTPS URL.'
      );
    }

    function captureAuthResponse(response, data) {
      const headerJwt = response.headers.get('set-auth-jwt');
      if (headerJwt) setToken(headerJwt);
      if (data && typeof data === 'object') {
        if (typeof data.token === 'string' && data.token.split('.').length === 3) {
          setToken(data.token);
        } else if (typeof data.session?.access_token === 'string') {
          setToken(data.session.access_token);
        }
      }
    }

    async function requestAuth(path, options = {}) {
      ensureConfigured();
      const headers = {
        Accept: 'application/json',
        ...options.headers
      };
      if (options.body !== undefined) {
        headers['Content-Type'] = 'application/json';
      }

      let response;
      try {
        response = await fetchImpl(`${validatedBaseUrl}${path}`, {
          method: options.method || 'GET',
          credentials: 'include',
          headers,
          body: options.body !== undefined ? JSON.stringify(options.body) : undefined
        });
      } catch {
        throw new AuthError(
          'network',
          'Could not reach the authentication service. Check your connection and Neon Auth trusted origins.'
        );
      }

      const data = await readJsonSafely(response);
      return { response, data };
    }

    function extractAuthErrorMessage(data, fallback) {
      if (data && typeof data === 'object') {
        if (typeof data.message === 'string' && data.message.trim()) return data.message.trim();
        if (typeof data.error === 'string' && data.error.trim()) return data.error.trim();
        if (typeof data.error?.message === 'string' && data.error.message.trim()) {
          return data.error.message.trim();
        }
      }
      return fallback;
    }

    function isTokenUsable() {
      if (!accessToken) return false;
      if (!accessTokenExpMs) return true;
      return accessTokenExpMs - nowImpl() > TOKEN_REFRESH_MARGIN_MS;
    }

    async function fetchJwtToken() {
      if (tokenRequestPromise) return tokenRequestPromise;

      tokenRequestPromise = (async () => {
        const { response, data } = await requestAuth('/token', { method: 'GET' });
        if (response.status === 401 || response.status === 403) {
          clearMemorySession();
          throw new AuthError('session_expired', 'Your session has expired. Please sign in again.', response.status);
        }
        if (!response.ok) {
          throw new AuthError(
            'server',
            extractAuthErrorMessage(data, 'Unable to retrieve an authentication token.'),
            response.status
          );
        }

        const headerJwt = response.headers.get('set-auth-jwt');
        const bodyJwt = typeof data?.token === 'string' ? data.token : '';
        const jwt = headerJwt || bodyJwt;
        if (!jwt) {
          throw new AuthError('server', 'Authentication service did not return a JWT token.', response.status);
        }

        setToken(jwt);
        return accessToken;
      })().finally(() => {
        tokenRequestPromise = null;
      });

      return tokenRequestPromise;
    }

    async function getSession() {
      const { response, data } = await requestAuth('/get-session', { method: 'GET' });
      if (response.status === 401 || response.status === 403) {
        clearMemorySession();
        return null;
      }
      if (!response.ok) {
        throw new AuthError(
          'server',
          extractAuthErrorMessage(data, 'Unable to verify your current session.'),
          response.status
        );
      }

      captureAuthResponse(response, data);
      const user = normalizeUser(data?.user);
      if (!user || !data?.session) {
        clearMemorySession();
        return null;
      }

      activeUser = user;
      activeSession = {
        id: typeof data.session.id === 'string' ? data.session.id : '',
        expiresAt: data.session.expiresAt || null
      };
      notify();
      return getState();
    }

    async function signIn({ email, password }) {
      const cleanEmail = String(email || '').trim();
      const rawPassword = String(password || '');
      if (!cleanEmail || !rawPassword) {
        throw new AuthError('validation', 'Enter both your email address and password.');
      }

      const { response, data } = await requestAuth('/sign-in/email', {
        method: 'POST',
        body: { email: cleanEmail, password: rawPassword }
      });

      if (response.status === 401 || response.status === 403) {
        throw new AuthError(
          'invalid_credentials',
          extractAuthErrorMessage(data, 'Invalid email or password.'),
          response.status
        );
      }
      if (response.status === 429) {
        throw new AuthError('rate_limited', 'Too many sign-in attempts. Please wait and try again.', 429);
      }
      if (!response.ok) {
        throw new AuthError(
          'server',
          extractAuthErrorMessage(data, 'Unable to sign in right now. Please try again.'),
          response.status
        );
      }

      accessToken = '';
      accessTokenExpMs = 0;
      captureAuthResponse(response, data);

      const user = normalizeUser(data?.user);
      if (!user) {
        // Hydrate from /get-session if the sign-in response omitted user details.
        const restored = await getSession();
        if (!restored?.authenticated) {
          throw new AuthError('server', 'Sign-in succeeded but no active session was returned.', response.status);
        }
        return restored;
      }

      activeUser = user;
      activeSession = data?.session
        ? {
            id: typeof data.session.id === 'string' ? data.session.id : '',
            expiresAt: data.session.expiresAt || null
          }
        : null;
      notify();
      return getState();
    }

    async function signUp({ name, email, password }) {
      const cleanName = String(name || '').trim();
      const cleanEmail = String(email || '').trim();
      const rawPassword = String(password || '');
      if (!cleanName || !cleanEmail || !rawPassword) {
        throw new AuthError('validation', 'Enter your name, email address, and password.');
      }

      const { response, data } = await requestAuth('/sign-up/email', {
        method: 'POST',
        body: { name: cleanName, email: cleanEmail, password: rawPassword }
      });

      if (response.status === 409 || response.status === 422) {
        throw new AuthError(
          'conflict',
          extractAuthErrorMessage(data, 'Could not create an account with those details.'),
          response.status
        );
      }
      if (response.status === 429) {
        throw new AuthError('rate_limited', 'Too many requests. Please wait and try again.', 429);
      }
      if (!response.ok) {
        throw new AuthError(
          'server',
          extractAuthErrorMessage(data, 'Unable to create your account right now.'),
          response.status
        );
      }

      accessToken = '';
      accessTokenExpMs = 0;
      captureAuthResponse(response, data);

      const user = normalizeUser(data?.user);
      if (!user || !data?.session) {
        const restored = await getSession();
        if (!restored?.authenticated) {
          return {
            ...getState(),
            requiresVerification: true
          };
        }
        return restored;
      }

      activeUser = user;
      activeSession = {
        id: typeof data.session.id === 'string' ? data.session.id : '',
        expiresAt: data.session.expiresAt || null
      };
      notify();
      return getState();
    }

    async function signOut() {
      let remoteError = null;
      if (validatedBaseUrl) {
        try {
          const { response } = await requestAuth('/sign-out', {
            method: 'POST',
            body: {}
          });
          if (!response.ok && response.status !== 401 && response.status !== 404) {
            remoteError = new AuthError('server', 'Signed out locally, but could not notify the auth server.', response.status);
          }
        } catch (error) {
          remoteError = error;
        }
      }
      clearMemorySession();
      return { error: remoteError };
    }

    async function getAccessToken({ forceRefresh = false } = {}) {
      ensureConfigured();
      if (!forceRefresh && isTokenUsable()) {
        return accessToken;
      }
      if (!activeUser && !forceRefresh) {
        throw new AuthError('unauthenticated', 'Please sign in to continue.', 401);
      }
      return fetchJwtToken();
    }

    function onAuthChange(listener) {
      if (typeof listener !== 'function') return () => {};
      listeners.add(listener);
      return () => listeners.delete(listener);
    }

    return Object.freeze({
      AuthError,
      getState,
      getSession,
      signIn,
      signUp,
      signOut,
      getAccessToken,
      clearSession: clearMemorySession,
      onAuthChange
    });
  }

  const runtimeExports = { createAuthClient, AuthError };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = runtimeExports;
  }
  if (typeof window !== 'undefined') {
    const config = window.OruDeskConfig || {};
    window.OruDeskAuthFactory = Object.freeze(runtimeExports);
    window.OruDeskAuth = createAuthClient({
      baseUrl: config.neonAuthBaseUrl || '',
      configError: config.neonAuthConfigError || ''
    });
  }
})();
