// Mocked unit & integration tests for OruDesk frontend auth + API clients.
// These tests use mocked fetch implementations — they do NOT hit live Neon Auth or production DBs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { createAuthClient } = require('../js/auth.js');
const { createApiClient } = require('../js/api.js');

const AUTH_BASE = 'https://ep-test.neonauth.us-east-2.aws.neon.tech/neondb/auth';
const API_BASE = 'http://localhost:8000';

function makeFakeJwt(expOffsetSeconds = 900, sub = '11111111-1111-4111-8111-111111111111') {
  const header = Buffer.from(JSON.stringify({ alg: 'EdDSA', typ: 'JWT', kid: 'k1' })).toString('base64url');
  const payload = Buffer.from(
    JSON.stringify({
      sub,
      iss: 'https://ep-test.neonauth.us-east-2.aws.neon.tech',
      aud: 'https://ep-test.neonauth.us-east-2.aws.neon.tech',
      exp: Math.floor(Date.now() / 1000) + expOffsetSeconds
    })
  ).toString('base64url');
  return `${header}.${payload}.fake-signature`;
}

function jsonResponse(body, { status = 200, headers = {} } = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers }
  });
}

test('1. Successful login stores user in memory and captures JWT with credentials: include', async () => {
  const calls = [];
  const jwt = makeFakeJwt();
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      if (url === `${AUTH_BASE}/sign-in/email`) {
        return jsonResponse(
          {
            user: { id: '11111111-1111-4111-8111-111111111111', name: 'Asha Rao', email: 'asha@example.com' },
            session: { id: 'sess-1', expiresAt: '2026-12-30T00:00:00Z' }
          },
          { headers: { 'set-auth-jwt': jwt } }
        );
      }
      throw new Error(`Unexpected URL: ${url}`);
    }
  });

  const state = await auth.signIn({ email: 'asha@example.com', password: 'secret-password' });
  assert.equal(state.authenticated, true);
  assert.equal(state.user.name, 'Asha Rao');
  assert.equal(state.user.email, 'asha@example.com');
  assert.equal(calls[0].init.credentials, 'include');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(await auth.getAccessToken(), jwt);
});

test('2. Invalid login throws invalid_credentials error and stays unauthenticated', async () => {
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async () => jsonResponse({ message: 'Invalid email or password.' }, { status: 401 })
  });

  await assert.rejects(
    () => auth.signIn({ email: 'asha@example.com', password: 'wrong' }),
    error => error.code === 'invalid_credentials' && error.status === 401
  );
  assert.equal(auth.getState().authenticated, false);
});

test('2a. Sign-up still submits the password unchanged to Neon Auth', async () => {
  const calls = [];
  const password = 'Typed-password-123!';
  const jwt = makeFakeJwt();
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return jsonResponse(
        {
          user: { id: 'signup-user', name: 'Asha Rao', email: 'asha@example.com' },
          session: { id: 'signup-session' }
        },
        { headers: { 'set-auth-jwt': jwt } }
      );
    }
  });

  const state = await auth.signUp({ name: 'Asha Rao', email: 'asha@example.com', password });

  assert.equal(state.authenticated, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, `${AUTH_BASE}/sign-up/email`);
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.credentials, 'include');
  assert.equal(JSON.parse(calls[0].init.body).password, password);
});

test('3. Session restoration after refresh uses GET /get-session and fetches JWT from /token', async () => {
  const calls = [];
  const jwt = makeFakeJwt();
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      if (url === `${AUTH_BASE}/get-session`) {
        return jsonResponse({
          user: { id: '11111111-1111-4111-8111-111111111111', name: 'Asha Rao', email: 'asha@example.com' },
          session: { id: 'sess-1' }
        });
      }
      if (url === `${AUTH_BASE}/token`) {
        return jsonResponse({ token: jwt });
      }
      throw new Error(`Unexpected URL: ${url}`);
    }
  });

  const restored = await auth.getSession();
  assert.equal(restored.authenticated, true);
  assert.equal(restored.user.email, 'asha@example.com');
  const token = await auth.getAccessToken();
  assert.equal(token, jwt);
  assert.equal(calls[0].url, `${AUTH_BASE}/get-session`);
  assert.equal(calls[0].init.credentials, 'include');
  assert.equal(calls[1].url, `${AUTH_BASE}/token`);
  assert.equal(calls[1].init.credentials, 'include');
});

test('4. Logout calls POST /sign-out and clears memory session and JWT', async () => {
  const calls = [];
  const jwt = makeFakeJwt();
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      if (url === `${AUTH_BASE}/sign-in/email`) {
        return jsonResponse(
          { user: { id: 'u1', email: 'u1@example.com' }, session: { id: 's1' } },
          { headers: { 'set-auth-jwt': jwt } }
        );
      }
      if (url === `${AUTH_BASE}/sign-out`) {
        return jsonResponse({ success: true });
      }
      throw new Error(`Unexpected URL: ${url}`);
    }
  });

  await auth.signIn({ email: 'u1@example.com', password: 'pw' });
  const { error } = await auth.signOut();
  assert.equal(error, null);
  assert.equal(auth.getState().authenticated, false);
  assert.equal(calls[1].url, `${AUTH_BASE}/sign-out`);
  assert.equal(calls[1].init.credentials, 'include');
  await assert.rejects(() => auth.getAccessToken(), err => err.code === 'unauthenticated');
});

test('5. Unauthenticated API request is blocked and triggers unauthorized handler', async () => {
  let unauthorizedCalled = false;
  let apiFetchCalled = false;
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async () => { throw new Error('Should not be called'); }
  });
  const api = createApiClient({
    baseUrl: API_BASE,
    auth,
    onUnauthorized: () => { unauthorizedCalled = true; },
    fetchImpl: async () => { apiFetchCalled = true; return jsonResponse([]); }
  });

  await assert.rejects(() => api.listBusinesses(), err => err.status === 401 && err.code === 'unauthenticated');
  assert.equal(unauthorizedCalled, true);
  assert.equal(apiFetchCalled, false);
});

test('6. Expired JWT refreshes once via /token; persistent 401 clears session', async () => {
  const oldJwt = makeFakeJwt(-60);
  const freshJwt = makeFakeJwt(900);
  const authCalls = [];
  const apiCalls = [];
  let unauthorizedCount = 0;

  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async url => {
      authCalls.push(url);
      if (url === `${AUTH_BASE}/sign-in/email`) {
        return jsonResponse(
          { user: { id: 'u1', email: 'u1@example.com' }, session: { id: 's1' } },
          { headers: { 'set-auth-jwt': oldJwt } }
        );
      }
      if (url === `${AUTH_BASE}/token`) {
        return jsonResponse({ token: freshJwt });
      }
      throw new Error(`Unexpected auth URL: ${url}`);
    }
  });

  await auth.signIn({ email: 'u1@example.com', password: 'pw' });

  // First API call sees expired client JWT, proactively refreshes via /token and succeeds.
  let forceFail401 = false;
  const api = createApiClient({
    baseUrl: API_BASE,
    auth,
    onUnauthorized: () => { unauthorizedCount += 1; },
    fetchImpl: async (url, init) => {
      apiCalls.push({ url, authHeader: init.headers.Authorization, credentials: init.credentials });
      if (forceFail401) return jsonResponse({ detail: 'Invalid or expired bearer token' }, { status: 401 });
      return jsonResponse([{ id: 'b1', name: 'Store 1', business_type: 'retail', role: 'owner' }]);
    }
  });

  const businesses = await api.listBusinesses();
  assert.equal(businesses.length, 1);
  assert.equal(apiCalls[0].authHeader, `Bearer ${freshJwt}`);
  assert.equal(apiCalls[0].credentials, 'omit');

  // Now simulate server returning 401 even after refresh -> clears session.
  forceFail401 = true;
  await assert.rejects(() => api.listBusinesses(), err => err.status === 401 && err.code === 'session_expired');
  assert.equal(auth.getState().authenticated, false);
  assert.equal(unauthorizedCount, 1);
});

test('7-10. Business membership scenarios: none, multiple, switching, roles, and 403', async () => {
  const jwt = makeFakeJwt(900);
  const auth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async url => {
      if (url === `${AUTH_BASE}/sign-in/email`) {
        return jsonResponse(
          { user: { id: 'u2', email: 'multi@example.com' }, session: { id: 's2' } },
          { headers: { 'set-auth-jwt': jwt } }
        );
      }
      throw new Error(`Unexpected auth URL: ${url}`);
    }
  });
  await auth.signIn({ email: 'multi@example.com', password: 'pw' });

  const bizList = [
    { id: 'b-owner', name: 'Kaveri Store', business_type: 'retail', role: 'owner' },
    { id: 'b-admin', name: 'Narmada Textiles', business_type: 'retail', role: 'admin' },
    { id: 'b-member', name: 'Deccan Craft', business_type: 'retail', role: 'member' }
  ];
  let mode = 'empty';
  let unauthorizedCalled = false;

  const api = createApiClient({
    baseUrl: API_BASE,
    auth,
    onUnauthorized: () => { unauthorizedCalled = true; },
    fetchImpl: async url => {
      if (url === `${API_BASE}/businesses` && mode === 'empty') {
        return jsonResponse([]);
      }
      if (url === `${API_BASE}/businesses` && mode === 'multiple') {
        return jsonResponse(bizList);
      }
      if (url === `${API_BASE}/businesses/b-admin`) {
        return jsonResponse(bizList[1]);
      }
      if (url === `${API_BASE}/businesses/b-member`) {
        return jsonResponse(bizList[2]);
      }
      if (url === `${API_BASE}/businesses/b-forbidden`) {
        return jsonResponse({ detail: 'You are not a member of this business' }, { status: 403 });
      }
      throw new Error(`Unexpected API URL: ${url}`);
    }
  });

  // 7. No business membership
  assert.deepEqual(await api.listBusinesses(), []);

  // 8. Multiple businesses with distinct roles
  mode = 'multiple';
  const list = await api.listBusinesses();
  assert.deepEqual(list.map(b => b.role), ['owner', 'admin', 'member']);

  // 9 & 10. Switching businesses & verifying membership role from backend
  const adminBiz = await api.getBusiness('b-admin');
  assert.equal(adminBiz.id, 'b-admin');
  assert.equal(adminBiz.role, 'admin');

  const memberBiz = await api.getBusiness('b-member');
  assert.equal(memberBiz.role, 'member');

  // 403 must NOT log out the authenticated user
  await assert.rejects(
    () => api.getBusiness('b-forbidden'),
    err => err.status === 403 && err.code === 'forbidden'
  );
  assert.equal(unauthorizedCalled, false);
  assert.equal(auth.getState().authenticated, true);
});

test('Config safety: non-HTTPS Neon Auth URL is rejected and network errors map cleanly', async () => {
  const insecureAuth = createAuthClient({ baseUrl: 'http://insecure.example.test' });
  assert.equal(insecureAuth.getState().configured, false);
  await assert.rejects(() => insecureAuth.getSession(), err => err.code === 'unconfigured');

  const networkFailAuth = createAuthClient({
    baseUrl: AUTH_BASE,
    fetchImpl: async () => { throw new TypeError('Failed to fetch'); }
  });
  await assert.rejects(() => networkFailAuth.getSession(), err => err.code === 'network');
});
