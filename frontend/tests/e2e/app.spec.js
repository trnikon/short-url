const { test, expect } = require('@playwright/test');

test('redirects unauthenticated users to login', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText('Login')).toBeVisible();
});

test('logs in with secure cookie, shortens a URL, expires it, and logs out', async ({ page, context }) => {
  await page.goto('/login');

  await page.getByTestId('login-username').fill('admin');
  await page.getByTestId('login-password').fill('playwright-admin-password');
  await page.getByTestId('login-submit').click();

  await expect(page.getByTestId('dashboard-title')).toBeVisible();
  await expect(page.getByTestId('empty-state')).toBeVisible();

  const cookies = await context.cookies('http://127.0.0.1:8000');
  const sessionCookie = cookies.find((cookie) => cookie.name === 'url_shortener_session');
  expect(sessionCookie).toBeTruthy();
  expect(sessionCookie.httpOnly).toBeTruthy();

  await page.getByTestId('shorten-input').fill('https://playwright.dev/docs/intro');
  await page.getByTestId('shorten-submit').click();

  await expect(page.getByTestId('feedback')).toContainText('URL shortened successfully.');
  await expect(page.getByTestId('urls-table')).toContainText('https://playwright.dev/docs/intro');
  await expect(page.getByTestId('urls-table')).toContainText('active');

  await page.getByTestId('expire-button').click();

  await expect(page.getByTestId('feedback')).toContainText('URL expired and list refreshed.');
  await expect(page.getByTestId('urls-table')).toContainText('expired');

  await page.getByTestId('logout-button').click();
  await expect(page).toHaveURL(/\/login$/);
});

