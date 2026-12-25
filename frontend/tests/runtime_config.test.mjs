import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import { createRuntimeConfigSource, PRODUCTION_API_BASE_URL } from '../scripts/generate-runtime-config.mjs';

const configSource = await readFile(new URL('../js/config.js', import.meta.url), 'utf8');

function resolveConfig({ pageUrl, runtimeConfig = {}, apiMeta = '', authMeta = '' }) {
  const window = {
    location: {
      href: pageUrl,
      origin: new URL(pageUrl).origin,
      hostname: new URL(pageUrl).hostname
    }
  };
  const meta = {
    'meta[name="orudesk-api-base"]': apiMeta,
    'meta[name="orudesk-neon-auth-base"]': authMeta
  };
  const context = vm.createContext({
    window,
    URL,
    document: {
      querySelector: selector => meta[selector] ? { content: meta[selector] } : null
    }
  });
  context.ORUDESK_RUNTIME_CONFIG = runtimeConfig;
  vm.runInContext(configSource, context);
  return window.OruDeskConfig;
}

test('production config uses Render API and ignores localhost API overrides', () => {
  const config = resolveConfig({
    pageUrl: 'https://orudesk.vercel.app/',
    runtimeConfig: { apiBaseUrl: 'http://localhost:8000' }
  });

  assert.equal(config.apiBaseUrl, PRODUCTION_API_BASE_URL);
});

test('local development keeps its origin default and accepts its local API override', () => {
  const config = resolveConfig({
    pageUrl: 'http://localhost:5173/',
    runtimeConfig: {
      apiBaseUrl: 'http://localhost:8000',
      neonAuthBaseUrl: 'https://auth.example.test/neondb/auth'
    }
  });

  assert.equal(config.apiBaseUrl, 'http://localhost:8000');
  assert.equal(config.neonAuthBaseUrl, 'https://auth.example.test/neondb/auth');
});

test('production runtime config is generated only from a supplied safe Neon Auth URL', () => {
  const source = createRuntimeConfigSource('https://auth.example.test/neondb/auth/');
  const context = vm.createContext({});
  vm.runInContext(source, context);

  assert.equal(context.ORUDESK_RUNTIME_CONFIG.apiBaseUrl, PRODUCTION_API_BASE_URL);
  assert.equal(
    context.ORUDESK_RUNTIME_CONFIG.neonAuthBaseUrl,
    'https://auth.example.test/neondb/auth'
  );
  assert.throws(() => createRuntimeConfigSource(''), /ORUDESK_NEON_AUTH_BASE_URL is required/);
  assert.throws(() => createRuntimeConfigSource('http://auth.example.test/auth'), /must be HTTPS/);
});

test('Vercel config loads before local overrides and shared app config', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  const generatedIndex = html.indexOf('js/runtime-config.generated.js');
  const localIndex = html.indexOf('js/runtime-config.local.js');
  const configIndex = html.indexOf('js/config.js');

  assert.ok(generatedIndex >= 0 && generatedIndex < localIndex);
  assert.ok(localIndex < configIndex);
});
