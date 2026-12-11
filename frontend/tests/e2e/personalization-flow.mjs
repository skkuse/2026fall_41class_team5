// Two browser contexts, two users with different onboarding answers -> different Activities lists (dev-header mode).
// Env: CP_WEB_URL, CP_SHOTS (outside git), PW_MODULE (path to playwright index.mjs), PW_CHROMIUM (optional).
const pw = await import(process.env.PW_MODULE || 'playwright');
const URL = process.env.CP_WEB_URL || 'http://127.0.0.1:5173';
const OUT = process.env.CP_SHOTS || '/tmp';
const USERS = {
  'e2e-pers-ai': { interests: ['ai_data'], dept: '소프트웨어학과' },
  'e2e-pers-ex': { interests: ['exchange'], dept: '경영학과' },
};
const browser = await pw.chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
let failed = false;
const fail = (m) => {
  console.error(`FAIL: ${m}`);
  failed = true;
};
const lists = {};
const contexts = {};
try {
  for (const [user, cfg] of Object.entries(USERS)) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await context.addInitScript((id) => localStorage.setItem('cp-dev-user', id), user);
    contexts[user] = context;
    const r = await context.request.post(`${URL}/api/v1/onboarding/complete`, {
      headers: { 'X-Dev-User': user },
      data: { department: cfg.dept, admissionYear: 2024, residence: 'dorm', interests: cfg.interests, hobbies: [], goals: [] },
    });
    if (![200, 409].includes(r.status())) fail(`onboarding ${user}: ${r.status()}`);
  }
  // both contexts are alive at the same time; pages are driven alternately (user switch without any shared storage)
  const pages = {};
  for (const user of Object.keys(USERS)) {
    pages[user] = await contexts[user].newPage();
    await pages[user].goto(`${URL}/activities`);
    await pages[user].getByRole('heading', { name: '활동 탐색' }).waitFor();
    await pages[user].getByRole('tab', { name: '대외활동' }).click().catch(() => pages[user].getByText('대외활동', { exact: true }).first().click());
    await pages[user].waitForTimeout(700);
  }
  for (const user of Object.keys(USERS)) {
    const titles = await pages[user].locator('h3').allInnerTexts();
    lists[user] = titles.slice(0, 6);
    if (titles.length < 3) fail(`${user}: fewer than 3 activity cards`);
    const reasons = await pages[user].locator('li:has(h3)').first().innerText();
    if (!reasons.trim()) fail(`${user}: empty first card`);
    await pages[user].screenshot({ path: `${OUT}/personalization-${user}.png`, fullPage: true });
  }
  const [a, b] = Object.values(lists);
  if (JSON.stringify(a) === JSON.stringify(b)) fail('two users with different onboarding see the same Activities list');
  const apiA = await (await contexts['e2e-pers-ai'].request.get(`${URL}/api/v1/activities/recommendations?category=external`, { headers: { 'X-Dev-User': 'e2e-pers-ai' } })).json();
  const apiB = await (await contexts['e2e-pers-ex'].request.get(`${URL}/api/v1/activities/recommendations?category=external`, { headers: { 'X-Dev-User': 'e2e-pers-ex' } })).json();
  const rank = (res, id) => res.activities.findIndex((x) => x.activityId === id);
  if (!(rank(apiA, 152) < rank(apiB, 152))) fail('ai_data external (152) must rank higher for the ai_data user');
  if (!(rank(apiB, 155) < rank(apiA, 155))) fail('exchange external (155) must rank higher for the exchange user');
  console.log(JSON.stringify({ lists }, null, 1));
} catch (error) {
  fail(String(error.message).slice(0, 300));
} finally {
  await browser.close();
}
if (failed) process.exit(1);
console.log('PERSONALIZATION E2E OK');
