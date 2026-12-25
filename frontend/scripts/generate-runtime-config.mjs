import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

export const PRODUCTION_API_BASE_URL = 'https://orudesk.onrender.com';

export function createRuntimeConfigSource(neonAuthBaseUrl) {
  if (typeof neonAuthBaseUrl !== 'string' || !neonAuthBaseUrl.trim()) {
    throw new Error('ORUDESK_NEON_AUTH_BASE_URL is required for Vercel builds.');
  }

  let parsed;
  try {
    parsed = new URL(neonAuthBaseUrl.trim());
  } catch {
    throw new Error('ORUDESK_NEON_AUTH_BASE_URL must be a valid HTTPS URL.');
  }

  if (
    parsed.protocol !== 'https:' ||
    !parsed.hostname ||
    parsed.username ||
    parsed.password ||
    parsed.search ||
    parsed.hash
  ) {
    throw new Error(
      'ORUDESK_NEON_AUTH_BASE_URL must be HTTPS and contain no credentials, query, or fragment.'
    );
  }

  const config = {
    apiBaseUrl: PRODUCTION_API_BASE_URL,
    neonAuthBaseUrl: parsed.href.replace(/\/+$/, '')
  };
  return `globalThis.ORUDESK_RUNTIME_CONFIG = Object.freeze(${JSON.stringify(config)});\n`;
}

async function main() {
  const source = createRuntimeConfigSource(process.env.ORUDESK_NEON_AUTH_BASE_URL);
  await writeFile(new URL('../js/runtime-config.generated.js', import.meta.url), source, {
    encoding: 'utf8'
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  await main();
}
