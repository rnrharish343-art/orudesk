// A host may set ORUDESK_RUNTIME_CONFIG before this script, or provide the
// same values through meta tags. Capacitor can inject ORUDESK_RUNTIME_CONFIG.
(() => {
  const runtimeConfig = globalThis.ORUDESK_RUNTIME_CONFIG;
  const pickConfigured = (...values) =>
    values.find(value => typeof value === 'string' && value.trim())?.trim() || '';

  const apiMeta = document.querySelector('meta[name="orudesk-api-base"]')?.content;
  const configuredApiBase = pickConfigured(runtimeConfig?.apiBaseUrl, apiMeta);
  const apiBaseUrl = new URL(configuredApiBase || window.location.origin, window.location.href)
    .href.replace(/\/+$/, '');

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
