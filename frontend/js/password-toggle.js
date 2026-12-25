// Small shared helper for accessible password visibility controls.
(() => {
  function togglePasswordVisibility(input, button) {
    if (!input || !button) return false;

    const isVisible = input.type === 'password';
    input.type = isVisible ? 'text' : 'password';
    button.setAttribute('aria-label', isVisible ? 'Hide password' : 'Show password');
    button.setAttribute('aria-pressed', String(isVisible));
    button.innerHTML = `<i data-lucide="${isVisible ? 'eye-off' : 'eye'}" aria-hidden="true"></i>`;
    return isVisible;
  }

  const runtimeExports = Object.freeze({ togglePasswordVisibility });
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = runtimeExports;
  }
  if (typeof window !== 'undefined') {
    window.OruDeskPasswordToggle = runtimeExports;
  }
})();
