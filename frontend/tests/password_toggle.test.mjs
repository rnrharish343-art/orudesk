import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { togglePasswordVisibility } = require('../js/password-toggle.js');

test('password visibility toggles while typing without changing the value', () => {
  const input = { type: 'password', value: 'start-secret' };
  const attributes = new Map([
    ['aria-label', 'Show password'],
    ['aria-pressed', 'false']
  ]);
  const button = {
    innerHTML: '<i data-lucide="eye"></i>',
    setAttribute(name, value) { attributes.set(name, value); }
  };

  assert.equal(togglePasswordVisibility(input, button), true);
  assert.equal(input.type, 'text');
  assert.equal(input.value, 'start-secret');
  assert.equal(attributes.get('aria-label'), 'Hide password');
  assert.equal(attributes.get('aria-pressed'), 'true');
  assert.match(button.innerHTML, /eye-off/);

  input.value += '-typed';
  assert.equal(togglePasswordVisibility(input, button), false);
  assert.equal(input.type, 'password');
  assert.equal(input.value, 'start-secret-typed');
  assert.equal(attributes.get('aria-label'), 'Show password');
  assert.equal(attributes.get('aria-pressed'), 'false');
  assert.match(button.innerHTML, /data-lucide="eye"/);
});

test('authentication markup uses a hidden password and a non-submit accessible toggle', async () => {
  const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  const passwordInputs = [...html.matchAll(/<input\b[^>]*type="password"[^>]*>/gi)];

  assert.equal(passwordInputs.length, 1);
  assert.match(passwordInputs[0][0], /name="password"/);
  assert.match(passwordInputs[0][0], /required/);
  assert.match(html, /<button[^>]*type="button"[^>]*data-password-toggle[^>]*aria-label="Show password"/);
  assert.match(html, /data-lucide="eye"/);
  assert.match(html, /js\/password-toggle\.js/);
});
