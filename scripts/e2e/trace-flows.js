// Walk two user flows on the running beta and report where they break. Uses user beta-c; removes what it adds.
//   add a course -> see it on home      ;  verified notice on home -> open the source page (one real page load)
// PW=<playwright module> [EXE=<chromium>] [BASE=...] [SOURCE=1 to open the notice page] node scripts/e2e/trace-flows.js [shot dir]
const { chromium } = require(process.env.PW || 'playwright');
const BASE = process.env.BASE || 'http://127.0.0.1:5175';
const shots = process.argv[2];
const log = (...a) => console.log(...a);

(async () => {
  const browser = await chromium.launch(process.env.EXE ? { executablePath: process.env.EXE } : {});
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const w = viewport.width;
    const context = await browser.newContext({ viewport, timezoneId: 'Asia/Seoul' });
    await context.addInitScript(() => localStorage.setItem('cp-dev-user', 'beta-c'));
    const page = await context.newPage();
    const bad = [];
    page.on('response', (r) => r.status() >= 400 && bad.push(`${r.status()} ${r.url().replace(BASE, '')}`));
    page.on('pageerror', (e) => bad.push(e.message));
    const shot = (name) => shots && page.screenshot({ path: `${shots}/${name}-${w}.png` });
    const api = (path, method = 'GET') =>
      page.evaluate(
        async ([p, m]) => (await fetch(`/api/v1${p}`, { method: m, headers: { 'X-Dev-User': 'beta-c' } })).json(),
        [path, method],
      );
    log(`\n=== ${w}px`);
    await page.goto(`${BASE}/`);
    await page.locator('#deadlines').waitFor();
    for (const item of (await api('/timetables/beta/draft')).items) await api(`/timetables/beta/draft/${item.id}`, 'DELETE');
    await page.reload();
    const link = page.getByRole('link', { name: '시간표에서 강의 담기' });
    await link.waitFor();
    log('1 home has "add a course" link:', await link.count());
    await link.click();
    await page.waitForLoadState('networkidle');
    log('2 landed on', page.url().replace(BASE, ''));
    await shot('trace-timetable');
    const today = '일월화수목금토'[new Date(Date.now() + 9 * 3600e3).getUTCDay()];
    const found = await api('/timetables/beta/courses?limit=100');
    const addable = found.items.filter((c) => c.addable);
    const onToday = addable.find((c) => c.times.some((t) => t.day === today));
    const offToday = addable.find((c) => !c.times.some((t) => t.day === today));
    log(`3 source=${found.source} catalog=${found.total} first100 addable=${addable.length} today=${today}`);
    const search = page.getByRole('textbox', { name: '강의 검색어' });
    log('4 search box visible without extra tap:', await search.isVisible());
    if (!(await search.isVisible())) {
      const buttons = await page.getByRole('group', { name: '모바일 보기 전환' }).getByRole('button').allInnerTexts();
      log('  mobile view switch:', buttons.join(' / '));
      await page.getByRole('group', { name: '모바일 보기 전환' }).getByRole('button', { name: /검색/ }).click();
    }
    for (const [label, course] of [['other-day', offToday], ['today', onToday]]) {
      if (!course) {
        log(`5 no ${label} course in the first 100`);
        continue;
      }
      await search.fill(course.name);
      await page.getByRole('button', { name: '검색', exact: true }).click();
      await page.waitForLoadState('networkidle');
      await page.getByText(course.name).first().click();
      const detail = page.locator(`[aria-label="${course.name} 상세"]`);
      await detail.waitFor();
      const buttons = detail.getByRole('button');
      const texts = await buttons.allInnerTexts();
      const add = buttons.filter({ hasText: /담기|추가/ }).first();
      log(`5 ${label}: days=${[...new Set(course.times.map((t) => t.day))].join('')} buttons=${texts.join('/')}`);
      if (await add.count()) await add.click();
      await page.waitForTimeout(800);
      const names = (await api('/timetables/beta/draft')).items.map((c) => c.id);
      log(`  saved=${names.includes(course.id)}`);
      await page.goto(`${BASE}/`);
      await page.locator('#deadlines').waitFor();
      const panel = await page.getByRole('region', { name: '오늘의 시간표' }).innerText();
      log(`6 ${label}: shown on home=${panel.includes(course.name)} | home says: ${panel.replace(/\s+/g, ' ').slice(0, 110)}`);
      await shot(`trace-home-${label}`);
      await page.goto(`${BASE}/timetable`);
      await page.waitForLoadState('networkidle');
      if (!(await search.isVisible()))
        await page.getByRole('group', { name: '모바일 보기 전환' }).getByRole('button', { name: /검색/ }).click();
    }
    for (const item of (await api('/timetables/beta/draft')).items) await api(`/timetables/beta/draft/${item.id}`, 'DELETE');

    await page.goto(`${BASE}/`);
    const notices = await api('/campus/notices');
    const all = [...notices.school, ...notices.opportunities];
    log(`7 verified notices from API: school=${notices.school.length} opportunities=${notices.opportunities.length}`);
    await page.getByRole('region', { name: '학사·장학 공지' }).waitFor();
    let linked = 0;
    for (const n of all) linked += await page.locator(`a[href="${n.url}"][target="_blank"]`).count();
    log(`8 notice links on home: ${linked} of ${all.length}`);
    if (process.env.SOURCE && w === 1440 && all.length) {
      const item = all[0];
      const [popup] = await Promise.all([
        context.waitForEvent('page'),
        page.locator(`a[href="${item.url}"]`).first().click(),
      ]);
      await popup.waitForLoadState('domcontentloaded');
      const body = (await popup.locator('body').innerText()).replace(/\s+/g, '');
      log(`9 opened ${new URL(popup.url()).host}: title found on page=${body.includes(item.title.replace(/\s+/g, ''))}`);
      await popup.close();
    }
    log('http errors / page errors:', bad.length ? [...new Set(bad)].join(' | ') : 'none');
    await context.close();
  }
  await browser.close();
})();
