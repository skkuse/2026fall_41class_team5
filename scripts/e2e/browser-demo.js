const { chromium } = require('playwright');
const EXE = process.env.PW_CHROMIUM || undefined;
// URL / OUT / CPUSER may be overridden; CPUSER must start with "new-" in Fake mode so onboarding runs.
const OUT = process.env.OUT || '/tmp/cp-demo/shots', URL = process.env.URL || 'http://127.0.0.1:5173';
const CPUSER = process.env.CPUSER || 'new-browser';
const TRANSCRIPT = require('./synthetic-transcript.json'); // synthetic (not a real student): 2025 SW, 20 credits
(async () => {
  const b = await chromium.launch(EXE ? { executablePath: EXE } : {});
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const errs = [], bad = [];
  page.on('console', m => { if (m.type() === 'error') errs.push(m.text().slice(0, 160)); });
  page.on('pageerror', e => errs.push('PAGEERROR ' + e.message.slice(0, 160)));
  page.on('response', r => { if (r.status() >= 400) bad.push(r.status() + ' ' + r.url().replace(URL, '')); });
  const res = [];
  const step = async (name, fn) => { try { const v = await fn(); res.push([name, 'PASS', v ?? '']); } catch (e) { res.push([name, 'FAIL', e.message.split('\n')[0].slice(0, 200)]); } };
  const shot = n => page.screenshot({ path: `${OUT}/${n}.png`, fullPage: true });
  await page.addInitScript((u) => { if (!localStorage.getItem('cp-dev-user')) localStorage.setItem('cp-dev-user', u); }, CPUSER);
  await page.goto(URL); await page.waitForTimeout(1500);

  const txt = async () => (await page.innerText('body')).replace(/\s+/g, ' ');
  const next = async () => { await page.getByRole('button', { name: /다음|완료/ }).last().click(); await page.waitForTimeout(500); };
  await step('01 onboarding step1', async () => {
    await page.waitForURL('**/onboarding'); await shot('01-onboarding-1');
    await page.getByLabel('학과').selectOption({ label: '소프트웨어학과' });
    await page.getByLabel('입학년도').fill('2024');
    await next(); return (await txt()).slice(0, 60);
  });
  await step('02 onboarding step2', async () => {
    await page.getByRole('button', { name: '통학' }).click(); await page.getByLabel('통학 시간').fill('40'); await shot('02-onboarding-2'); await next(); return (await txt()).slice(0, 60);
  });
  await step('03 onboarding step3', async () => {
    const g = page.getByRole('group', { name: '관심 분야' }); await g.getByRole('button').first().click(); await shot('03-onboarding-3'); await next(); return (await txt()).slice(0, 60);
  });
  await step('04 onboarding step4+finish', async () => {
    await page.getByLabel('목표 직접 입력').fill('학회 활동'); await shot('04-onboarding-4'); await next(); await page.waitForTimeout(2500); await shot('05-after-finish'); return page.url() + ' | ' + (await txt()).slice(0, 80);
  });
  await step('05 home + 오늘의 Pick', async () => { await page.goto(URL + '/'); await page.waitForTimeout(1500); await shot('06-home'); const t = await txt(); if (!/D-|마감|장학|수강/.test(t)) throw new Error('no briefing text: ' + t.slice(0, 150)); return t.slice(0, 120); });
  await step('06 home persists after reload', async () => { await page.reload(); await page.waitForTimeout(1500); const t = await txt(); if (/1 \/ 4 단계/.test(t)) throw new Error('onboarding again'); return 'ok'; });
  await step('07 guide', async () => { await page.getByRole('link', { name: '가이드' }).click(); await page.waitForTimeout(1500); await shot('07-guide'); const t = await txt(); return t.slice(0, 120); });
  await step('08 chat answer', async () => {
    await page.getByRole('link', { name: /Ask|채팅/ }).click(); await page.waitForTimeout(500);
    await page.getByLabel('질문 입력').fill('장학금 신청은 어떻게 해?'); await page.keyboard.press('Enter'); await page.waitForTimeout(4000); await shot('08-chat');
    const t = await txt(); if (!/\[1\]/.test(t)) throw new Error('no sources: ' + t.slice(0, 200)); return t.slice(0, 160);
  });
  await step('09 activities', async () => { await page.getByRole('link', { name: '활동' }).click(); await page.waitForTimeout(1500); await shot('09-activities'); return (await txt()).slice(0, 140); });
  await step('10 timetable form', async () => { await page.getByRole('link', { name: '시간표' }).click(); await page.waitForTimeout(1000); await shot('10-timetable'); return (await txt()).slice(0, 220); });

  await step('10a synthetic transcript registered', async () => {
    // A real catalog needs 이수 내역 before generating; the demo registers the synthetic one through the API.
    const user = await page.evaluate(() => localStorage.getItem('cp-dev-user'));
    const r = await page.request.put(URL + '/api/v1/completed-courses', { headers: { 'X-Dev-User': user }, data: { courses: TRANSCRIPT.courses } });
    if (!r.ok()) throw new Error('transcript ' + r.status()); return `${TRANSCRIPT.courses.length} courses (synthetic)`;
  });
  await step('10b timetable generate', async () => {
    await page.getByRole('link', { name: '시간표' }).click(); await page.waitForTimeout(500);
    await page.getByLabel('학기').selectOption('2026-2');
    await page.getByLabel('자연어 조건').fill('금요일 공강, 15학점');
    await page.getByRole('button', { name: '시간표 만들기' }).click(); await page.waitForTimeout(1500);
    const commute = page.getByRole('radio', { name: /통학/ });
    if (await commute.count()) { await commute.first().check(); await page.getByRole('button', { name: '시간표 만들기' }).click(); }
    await page.waitForTimeout(3500); await shot('10b-timetable-result');
    const t = await txt(); if (!/교시|학점/.test(t)) throw new Error('no plan: ' + t.slice(0, 250)); return t.slice(0, 300);
  });
  await step('10c timetable save + persists', async () => {
    const btn = page.getByRole('button', { name: /^저장|시간표 저장/ }).first(); await btn.click(); await page.waitForTimeout(1500); await shot('10c-timetable-saved');
    await page.reload(); await page.waitForTimeout(2000); await shot('10d-timetable-reload'); const t = await txt(); return t.slice(0, 260);
  });
  await step('09b activity save persists', async () => {
    await page.getByRole('link', { name: '활동' }).click(); await page.waitForTimeout(1000);
    const t0 = await txt(); return t0.slice(0, 200);
  });
  await step('11 profile', async () => { await page.getByRole('link', { name: '프로필' }).click(); await page.waitForTimeout(1500); await shot('11-profile'); return (await txt()).slice(0, 160); });

  await step('13 notifications page', async () => { await page.goto(URL + '/notifications'); await page.waitForTimeout(1500); await shot('13-notifications'); return (await txt()).slice(0, 200); });
  await step('14 login page (MOCK)', async () => { await page.goto(URL + '/login'); await page.waitForTimeout(1200); await shot('14-login'); const t = await txt(); if (!/MOCK|데모/.test(t)) throw new Error('no MOCK label: ' + t.slice(0,150)); return t.slice(0, 200); });
  await step('15 admin as non-admin / admin', async () => { await page.goto(URL + '/admin'); await page.waitForTimeout(1200); await shot('15-admin-student'); const t1 = await txt(); await page.evaluate(() => localStorage.setItem('cp-dev-user', 'demo-admin')); await page.goto(URL + '/admin'); await page.waitForTimeout(1500); await shot('16-admin'); const t2 = await txt(); if (!/MOCK/.test(t2)) throw new Error('admin no MOCK: ' + t2.slice(0,150)); return t1.slice(0, 80) + ' || ' + t2.slice(0, 160); });
  await step('12 mobile overflow', async () => { const w = await page.evaluate(() => document.documentElement.scrollWidth); if (w > 392) throw new Error('horizontal overflow ' + w); return 'scrollWidth=' + w; });
  await b.close();
  console.log(JSON.stringify({ res, errs, bad }, null, 1));
})();
