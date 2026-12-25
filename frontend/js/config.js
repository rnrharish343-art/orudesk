// A host may set ORUDESK_RUNTIME_CONFIG before this script, or provide the
// same values through meta tags. Capacitor can inject ORUDESK_RUNTIME_CONFIG.
(() => {
  const runtimeConfig = globalThis.ORUDESK_RUNTIME_CONFIG;
  const localHosts = new Set(['localhost', '127.0.0.1', '::1']);
  const isLocalDevelopment = localHosts.has(window.location.hostname);
  const productionApiBaseUrl = 'https://orudesk.onrender.com';
  const pickConfigured = (...values) =>
    values.find(value => typeof value === 'string' && value.trim())?.trim() || '';

  const apiMeta = document.querySelector('meta[name="orudesk-api-base"]')?.content;
  const configuredApiBase = pickConfigured(runtimeConfig?.apiBaseUrl, apiMeta);

  function normalizeApiBaseUrl(rawUrl) {
    if (!rawUrl) return '';
    try {
      const parsed = new URL(rawUrl, window.location.href);
      if (
        !parsed.hostname ||
        parsed.username ||
        parsed.password ||
        parsed.search ||
        parsed.hash ||
        (!isLocalDevelopment &&
          (parsed.protocol !== 'https:' || localHosts.has(parsed.hostname.toLowerCase())))
      ) {
        return '';
      }
      return parsed.href.replace(/\/+$/, '');
    } catch {
      return '';
    }
  }

  const defaultApiBaseUrl = isLocalDevelopment
    ? window.location.origin
    : productionApiBaseUrl;
  const apiBaseUrl = normalizeApiBaseUrl(configuredApiBase) || defaultApiBaseUrl;

  const authMeta = document.querySelector('meta[name="orudesk-neon-auth-base"]')?.content;
  const configuredAuthBase = pickConfigured(runtimeConfig?.neonAuthBaseUrl, authMeta);

  function normalizeHttpsBaseUrl(rawUrl) {
    if (!rawUrl) return '';
    try {
      const parsed = new URL(rawUrl);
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
      return rawUrl.replace(/\/+$/, '');
    } catch {
      return '';
    }
  }

  const neonAuthBaseUrl = normalizeHttpsBaseUrl(configuredAuthBase);
  const neonAuthConfigError =
    configuredAuthBase && !neonAuthBaseUrl
      ? 'Neon Auth base URL must be a valid HTTPS URL without credentials, query parameters, or fragments.'
      : '';

  Object.defineProperty(window, 'OruDeskConfig', {
    value: Object.freeze({
      apiBaseUrl,
      neonAuthBaseUrl,
      neonAuthConfigError
    }),
    configurable: false,
    writable: false
  });
})();
