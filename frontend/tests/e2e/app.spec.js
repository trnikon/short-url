const { test, expect } = require('@playwright/test');
const fs = require('fs');
const path = require('path');

const readDotEnv = () => {
  const envPath = path.resolve(__dirname, '../../..', '.env');
  if (!fs.existsSync(envPath)) {
    return {};
  }

  return fs
    .readFileSync(envPath, 'utf8')
    .split(/\r?\n/)
    .reduce((acc, line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#') || !trimmed.includes('=')) {
        return acc;
      }
      const index = trimmed.indexOf('=');
      const key = trimmed.slice(0, index).trim();
      acc[key] = trimmed.slice(index + 1).trim();
      return acc;
    }, {});
};

const envValues = readDotEnv();
const adminUsername = process.env.ADMIN_USERNAME || envValues.ADMIN_USERNAME || 'admin';
const adminPassword = process.env.ADMIN_PASSWORD || envValues.ADMIN_PASSWORD || 'admin123';

test('redirects unauthenticated users to login', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText('Login')).toBeVisible();
});

test('logs in with secure cookie, shortens a URL, expires it, and logs out', async ({ page, context }) => {
  const targetUrl = `https://playwright.dev/docs/intro?e2e=${Date.now()}`;

  await page.goto('/login');

  await page.getByTestId('login-username').fill(adminUsername);
  await page.getByTestId('login-password').fill(adminPassword);
  await page.getByTestId('login-submit').click();

  await expect(page.getByTestId('dashboard-title')).toBeVisible();
  await expect(page.getByTestId('empty-state').or(page.getByTestId('urls-table'))).toBeVisible();

  const cookies = await context.cookies('http://127.0.0.1:8000');
  const sessionCookie = cookies.find((cookie) => cookie.name === 'url_shortener_session');
  expect(sessionCookie).toBeTruthy();
  expect(sessionCookie.httpOnly).toBeTruthy();

  await page.getByTestId('shorten-input').fill(targetUrl);
  await page.getByTestId('shorten-submit').click();

  const createdRow = page.locator('tr', { hasText: targetUrl });

  await expect(page.getByTestId('feedback')).toContainText('URL shortened successfully.');
  await expect(createdRow).toContainText(targetUrl);
  await expect(createdRow).toContainText(/http:\/\/(localhost|127\.0\.0\.1):8000\/[0-9A-Za-z]{6}/);
  await expect(createdRow).toContainText('active');

  await createdRow.getByTestId('expire-button').click();

  await expect(page.getByTestId('feedback')).toContainText('URL expired and list refreshed.');
  await expect(createdRow).toContainText('expired');

  await page.getByTestId('logout-button').click();
  await expect(page).toHaveURL(/\/login$/);
});

