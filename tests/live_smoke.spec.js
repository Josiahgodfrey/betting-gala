// Live smoke tests against the running container: http://127.0.0.1:8000
// Run: npx playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
const { test, expect } = require('@playwright/test');

const BASE = 'http://127.0.0.1:8000';
const DATE = '2026-11-29';
const dataRows = page => page.locator('table tr:has(td)');
const pickRows = page => page.locator('table').first().locator('tr:has(td)');

test.describe.configure({ mode: 'serial' });

// Owner login for the protected app. Supply it at run time; it is never stored in the repo:
//   E2E_USERNAME=... E2E_PASSWORD=... npx playwright test tests/live_smoke.spec.js
const USER = process.env.E2E_USERNAME;
const PASS = process.env.E2E_PASSWORD;

async function signIn(page, password = PASS) {
  expect(USER && PASS, 'set E2E_USERNAME and E2E_PASSWORD to the owner login').toBeTruthy();
  await page.goto(BASE + '/login');
  await page.locator('#username').fill(USER);
  await page.locator('#password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

test.beforeEach(async ({ page }, testInfo) => {
  if (!testInfo.title.startsWith('auth:')) {
    await signIn(page);
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
  }
});

test('auth: every page redirects to sign-in without a session', async ({ page }) => {
  for (const path of ['/', '/top', '/bets?date=2026-11-29', '/picks', '/docs', '/openapi.json', '/signup']) {
    await page.goto(BASE + path);
    await expect(page).toHaveURL(/\/login(\?|$)/);
  }
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(page.locator('a[href="/top"]')).toHaveCount(0);           // no app nav leaks
  await expect(page.getByText(/sign up|register|create (an )?account/i)).toHaveCount(0);
  const post = await page.request.post(`${BASE}/data/reload`, { maxRedirects: 0 });
  expect(post.status()).toBe(303);
  expect(post.headers()['location']).toBe('/login');
  await page.screenshot({ path: 'artifacts/login.png', fullPage: true });
});

test('auth: wrong password is refused', async ({ page }) => {
  await signIn(page, PASS + '-wrong');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.locator('p.err')).toHaveText('Wrong username or password.');
  await page.goto(BASE + '/picks');
  await expect(page).toHaveURL(/\/login\?next=/);
});

test('auth: owner signs in, returns to the page asked for, and signs out', async ({ page }) => {
  await page.goto(`${BASE}/bets?date=2026-11-29`);
  await page.locator('#username').fill(USER);
  await page.locator('#password').fill(PASS);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(`${BASE}/bets?date=2026-11-29`);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto(BASE + '/top');
  await expect(page).toHaveURL(/\/login\?next=/);
});

test('home page renders catalog and navigation', async ({ page }) => {
  await page.goto(BASE + '/');
  await expect(page).toHaveTitle(/1X2 Predictor/);
  await expect(page.locator('a[href="/top"]')).toBeVisible();
  await expect(page.locator('a[href="/fixtures"]')).toBeVisible();
  await expect(page.locator('a[href="/match"]')).toBeVisible();
  await expect(page.locator('a[href="/picks"]')).toBeVisible();
  const leagueRows = await dataRows(page).count();
  expect(leagueRows).toBeGreaterThanOrEqual(16);
  await page.screenshot({ path: 'artifacts/home.png', fullPage: true });
});

test('top picks ranks five matches and exposes controls', async ({ page }) => {
  test.setTimeout(90000); // first cold fit across 38 leagues can take ~30s
  await page.goto(`${BASE}/top?date=${DATE}&max_n=5`);
  await expect(page.getByRole('heading', { name: /Top picks/ })).toBeVisible();
  await expect(page.locator('#date')).toHaveValue(DATE);
  await expect(page.locator('#max_n')).toHaveValue('5');
  await expect(page.locator('#min_fair')).toHaveValue('1.15');
  await expect(page.locator('#min_edge')).toHaveValue('2.0');
  await expect(page.locator('#min_price')).toHaveValue('1.2');
  await expect(page.locator('#bankroll')).toHaveValue('1000');
  await expect(page.locator('#rank_by')).toHaveValue('edge');
  await expect(pickRows(page)).toHaveCount(5);
  await expect(page.locator('.err')).toHaveCount(0);
  const cells = await pickRows(page).first().locator('td').allTextContents();
  expect(cells).toHaveLength(18);
  expect(cells[5]).toMatch(/%$/); // model probability
  expect(cells[9]).toMatch(/pp$/); // edge in percentage points
  expect(['BET', 'TRACK']).toContain(cells[14]);
  await expect(page.getByRole('heading', { name: /Staking scenarios/ })).toBeVisible();
  await page.screenshot({ path: 'artifacts/top5.png', fullPage: true });
});

test('min fair odds control re-ranks and includes near-certainties', async ({ page }) => {
  await page.goto(`${BASE}/top?date=${DATE}&max_n=3&rank_by=probability`);
  await page.locator('#max_n').fill('3');
  await page.locator('#min_fair').fill('1.01');
  await page.locator('#rank_by').selectOption('probability');
  await page.getByRole('button', { name: /Rank matches/ }).click();
  await expect(page).toHaveURL(/min_fair=1\.01/);
  await expect(pickRows(page)).toHaveCount(3);
  const first = await pickRows(page).first().locator('td').allTextContents();
  expect(parseFloat(first[5])).toBeGreaterThan(95);
  expect(first[4]).toContain('O0.5');
});

test('bet gate tracks rows that fail the edge threshold', async ({ page }) => {
  await page.goto(`${BASE}/top?date=${DATE}&max_n=3&min_edge_pp=50&min_price=1.01`);
  const decisions = await pickRows(page).locator('td:nth-child(15)').allTextContents();
  expect(decisions.length).toBeGreaterThan(0);
  expect(decisions.every(d => d.trim() === 'TRACK')).toBe(true);
  const reasons = await pickRows(page).locator('td:nth-child(16)').allTextContents();
  expect(reasons[0]).toContain('edge < 50.0pp');
});

test('pick log shows logged picks, reference price and CLV', async ({ page }) => {
  await page.goto(`${BASE}/picks`);
  await expect(page.getByRole('heading', { name: /Pick log/ })).toBeVisible();
  const rows = page.locator('.wrap table tr:has(td)');
  expect(await rows.count()).toBeGreaterThanOrEqual(1);
  const cells = await rows.first().locator('td').allTextContents();
  expect(cells).toHaveLength(17);
  expect(['Open', 'Settled']).toContain(cells[9]);
  expect(['BET', 'TRACK']).toContain(cells[10]);
  expect(['latest', 'close']).toContain(cells[13]);
  await expect(page.getByRole('button', { name: /Refresh results/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Stratified CLV/ })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /Include TRACK/ })).toBeVisible();
  await expect(page.getByText(/inconclusive \(N<30\)/).first()).toBeVisible();
  await expect(page.locator('.err')).toHaveCount(0);
  await page.screenshot({ path: 'artifacts/picks.png', fullPage: true });
});

test('near-close collector reports its budget without API errors', async ({ page }) => {
  await page.goto(`${BASE}/picks`);
  await page.getByRole('button', { name: /Collect near-close prices/ }).click();
  await expect(page.getByRole('heading', { name: /Pick log/ })).toBeVisible();
  await expect(page.getByText(/Close pull:/)).toBeVisible();
  expect((await page.locator('.err').allTextContents()).join(' ')).not.toMatch(/HTTP|daily limit/);
});

test('backtest reports confidence intervals and a locked holdout', async ({ page }) => {
  await page.goto(`${BASE}/backtest?league=BRA%3ASerie%20A`);
  await expect(page.getByRole('heading', { name: 'Backtest' })).toBeVisible();
  await expect(page.getByText(/Value-betting verdict/)).toBeVisible();
  await expect(page.getByText(/95% CI/).first()).toBeVisible();
  await expect(page.getByText(/locked holdout:/)).toBeVisible();
  await expect(page.getByRole('heading', { name: /Calibration by closing-price bucket/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Stratified value bets/ })).toBeVisible();
  await expect(page.getByText(/Fixed 5% edge/)).toBeVisible();
  await page.screenshot({ path: 'artifacts/backtest.png', fullPage: true });
});

test('fixtures page filters mapped rows and toggles visible selection', async ({ page }) => {
  await page.goto(`${BASE}/fixtures?date=${DATE}`);
  await expect(page.getByRole('heading', { name: /Live fixtures/ })).toBeVisible();
  const all = dataRows(page);
  expect(await all.count()).toBeGreaterThan(800);
  await expect(page.locator('#all')).not.toBeChecked();
  const mapped = page.locator('tr[data-mapped="true"] input.pick-row');
  const unmapped = page.locator('tr[data-mapped="false"] input.pick-row');
  expect(await mapped.count()).toBeGreaterThan(0);
  expect(await unmapped.count()).toBeGreaterThan(0);
  await expect(mapped.first()).toBeChecked();
  await expect(unmapped.first()).toBeDisabled();

  await page.locator('#mapped-only').check();
  expect(await page.locator('tr[data-mapped="false"]:visible').count()).toBe(0);
  await page.locator('#league-filter').selectOption({ label: 'Serie A' });
  const visible = all.filter({ visible: true });
  expect(await visible.count()).toBeGreaterThan(0);
  expect(await visible.count()).toBeLessThan(await all.count());
  await page.locator('#all').uncheck();
  expect(await page.locator('tr[data-mapped="true"]:visible input.pick-row:checked').count()).toBe(0);
  await page.locator('#all').check();
  expect(await page.locator('tr[data-mapped="true"]:visible input.pick-row:checked').count()).toBeGreaterThan(0);
  await page.screenshot({ path: 'artifacts/fixtures.png', fullPage: true });
});

test('fixtures predict posts a mapped match and returns odds-backed results', async ({ page }) => {
  await page.goto(`${BASE}/fixtures?date=${DATE}`);
  await page.locator('#mapped-only').check();
  const cached = page.locator('input.pick-row[value="1492471"]'); // Botafogo vs Bahia, cached
  await expect(cached).toBeEnabled();
  await cached.check();
  await page.getByRole('button', { name: /Predict selected/ }).click();
  await expect(page.getByRole('heading', { name: 'Predictions' })).toBeVisible();
  await expect(dataRows(page).first()).toContainText('model+odds');
  await expect(page.locator('h2', { hasText: 'Top' })).toBeVisible();
});

test('market value finder calculates EV from entered odds', async ({ page }) => {
  await page.goto(`${BASE}/match?league=BRA%3ASerie+A&home=Botafogo+RJ&away=Bahia`);
  await expect(page.getByRole('heading', { name: 'Market value finder' })).toBeVisible();
  const row = page.locator('tr', { hasText: 'Over 2.5 goals' });
  await expect(row).toBeVisible();
  await row.locator('input').fill('2.00');
  await page.getByRole('button', { name: /Calculate EV/ }).click();
  await expect(row.locator('td').last()).not.toBeEmpty();
});

test('manual predict form returns probabilities and slips', async ({ page }) => {
  await page.goto(BASE + '/');
  await page.locator('select[name="league"]').first().selectOption('BRA:Serie A');
  await page.locator('select[name="home"]').first().selectOption('Botafogo RJ');
  await page.locator('select[name="away"]').first().selectOption('Bahia');
  await page.locator('input[name="oh"]').first().fill('2.00');
  await page.locator('input[name="od"]').first().fill('3.50');
  await page.locator('input[name="oa"]').first().fill('3.25');
  await page.getByRole('button', { name: 'Predict', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Predictions' })).toBeVisible();
  await expect(page.locator('h2', { hasText: 'Top' })).toBeVisible();
  await page.screenshot({ path: 'artifacts/predict.png', fullPage: true });
});

test('my bets page lists a day of logged picks to choose from', async ({ page }) => {
  // Render only: saving would write into the real my_bets record.
  await page.goto(`${BASE}/bets?date=${DATE}`);
  await expect(page.getByRole('heading', { name: /^My bets/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: `Bets for ${DATE}` })).toBeVisible();
  expect(await page.locator('input[name="bet"]').count()).toBeGreaterThan(0);
  await expect(page.getByRole('button', { name: /Save my bets/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /You vs the system/ })).toBeVisible();
  await expect(page.locator('.err')).toHaveCount(0);
  await page.screenshot({ path: 'artifacts/bets.png', fullPage: true });
});

// Last: this clears cached model fits, so keep it after the timing-sensitive pages.
test('reload CSVs reports played rows without API calls', async ({ page }) => {
  test.setTimeout(120000);
  await page.goto(BASE + '/');
  await expect(page.getByRole('button', { name: /Reload CSVs/ })).toBeVisible();
  const response = await page.request.post(`${BASE}/data/reload`);
  expect(response.ok()).toBeTruthy();
  expect(await response.text()).toMatch(/Reloaded \d+ played match rows/);
});
