// Browser check of the /timetable flow at 390px: generate -> save -> reload -> (API restart) -> still saved.
// Usage (API in real mode with CP_DB on a file, web on :5173):  node timetable-flow.mjs generate | verify
// Env: CP_WEB_URL, CP_SHOTS (screenshot dir, must be outside git), PW_MODULE (path to playwright), PW_CHROMIUM.
const pw = await import(process.env.PW_MODULE || 'playwright');
const URL = process.env.CP_WEB_URL || 'http://127.0.0.1:5173';
const OUT = process.env.CP_SHOTS || '../private_data/shots';
const USER = process.env.CP_E2E_USER || 'e2e-timetable';
const phase = process.argv[2] || 'generate';

const browser = await pw.chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
await context.addInitScript((id) => localStorage.setItem('cp-dev-user', id), USER);
const page = await context.newPage();
const fail = (message) => {
  console.error(`FAIL: ${message}`);
  process.exitCode = 1;
};
const result = { phase };
try {
  // real mode starts un-onboarded; 409 ONBOARDING_ALREADY_DONE on later runs is fine
  await context.request.post(`${URL}/api/v1/onboarding/complete`, {
    headers: { 'X-Dev-User': USER },
    data: { department: '소프트웨어학과', admissionYear: 2024, residence: 'commute', commuteMinutes: 35, interests: ['ai_data'], hobbies: [], goals: [] },
  });
  await page.goto(`${URL}/timetable`);
  await page.getByRole('heading', { name: '저장한 시간표' }).waitFor();
  if (phase === 'generate') {
    await page.getByRole('button', { name: '시간표 만들기' }).click();
    await page.getByRole('button', { name: '이 시간표 저장' }).waitFor({ timeout: 15000 });
    result.sourceNote = (await page.getByTestId('source-note').innerText()).replace(/\s+/g, ' ');
    if (!/source: (real:everytime_2026-2|synthetic)/.test(result.sourceNote)) fail('no source label shown');
    result.noHorizontalScroll = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
    if (!result.noHorizontalScroll) fail('horizontal overflow at 390px');
    await page.screenshot({ path: `${OUT}/timetable-generated.png`, fullPage: true });
    await page.getByRole('button', { name: '이 시간표 저장' }).click();
    // a previous run may already have saved one -> overwrite dialog
    const overwrite = page.getByRole('button', { name: '덮어쓰기' });
    if (await overwrite.isVisible({ timeout: 1500 }).catch(() => false)) await overwrite.click();
    await page.getByText('저장했어요.').waitFor({ timeout: 5000 });
    await page.reload();
    await page.getByRole('heading', { name: '저장한 시간표' }).waitFor();
  }
  await page.waitForTimeout(800);
  const saved = await page.locator('section[aria-label="저장한 시간표"] article').count();
  result.savedCountAfter = saved;
  if (saved < 1) fail(`no saved timetable visible after ${phase === 'generate' ? 'reload' : 'API restart'}`);
  await page.screenshot({ path: `${OUT}/timetable-${phase}-saved.png`, fullPage: true });
} catch (error) {
  fail(String(error.message).slice(0, 300));
} finally {
  await browser.close();
}
console.log(JSON.stringify(result, null, 2));
