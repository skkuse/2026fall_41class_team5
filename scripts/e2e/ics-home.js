// Browser check: synthetic .ics -> unified events -> home, as user beta-c (its imported events are deleted at the end).
// PW=<playwright module> [EXE=<chromium>] [BASE=http://127.0.0.1:5175] node scripts/e2e/ics-home.js <ics dir> [shot dir]
const { chromium } = require(process.env.PW || 'playwright');
const fs = require('fs');
const BASE = process.env.BASE || 'http://127.0.0.1:5175';
const [dir, shots] = process.argv.slice(2);
let failures = 0;
const check = (ok, name, extra = '') => {
  if (!ok) failures += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${ok ? '' : extra}`);
};

(async () => {
  const browser = await chromium.launch(process.env.EXE ? { executablePath: process.env.EXE } : {});
  const open = async (user, viewport) => {
    const context = await browser.newContext({ viewport, timezoneId: 'Asia/Seoul' });
    await context.addInitScript((u) => localStorage.setItem('cp-dev-user', u), user);
    return context.newPage();
  };
  const page = await open('beta-c', { width: 1440, height: 900 });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('response', (r) => r.status() >= 500 && errors.push(`${r.status()} ${r.url()}`));

  const importFile = async (path) => {
    await page.goto(`${BASE}/campus-life`);
    await page.locator('input[type=file]').setInputFiles(path);
    const status = page.getByRole('status').filter({ hasText: /가져|iCalendar|ICS/ });
    await status.first().waitFor();
    return status.first().innerText();
  };
  const homeDeadlines = async (p, shot) => {
    await p.goto(`${BASE}/`);
    const section = p.locator('#deadlines');
    await section.waitFor();
    if (shots && shot) await p.screenshot({ path: `${shots}/${shot}.png`, fullPage: true });
    return section.innerText();
  };

  let message = await importFile(`${dir}/first.ics`);
  check(message.startsWith('3개'), 'first import stores 3', message);
  let home = await homeDeadlines(page, 'home-first-1440');
  check(home.includes('[합성] 보고서 제출') && home.includes('[합성] 퀴즈'), 'home lists imported deadlines', home);
  check(home.includes('가져온 파일'), 'home labels the source', home);

  message = await importFile(`${dir}/first.ics`);
  home = await homeDeadlines(page);
  check(message.startsWith('3개') && home.split('[합성] 보고서 제출').length === 2, 're-import does not duplicate', home);

  const before = home;
  message = await importFile(`${dir}/second.ics`);
  check(message.startsWith('2개') && message.includes('취소된 1개'), 'second import: 2 stored, 1 removed', message);
  home = await homeDeadlines(page, 'home-second-1440');
  check(!home.includes('[합성] 퀴즈'), 'cancelled event left the home', home);
  const row = (text) => text.split('[합성] 보고서 제출')[1]?.split('[합성]')[0];
  check(row(home) !== row(before), 'moved deadline is shown with its new date', `${row(before)} / ${row(home)}`);
  check(home.includes('[합성] 팀 회의'), 'alarm did not rename the meeting', home);

  const other = await open('beta-a', { width: 1440, height: 900 });
  check(!(await homeDeadlines(other)).includes('[합성]'), 'another user sees none of them');

  const phone = await open('beta-c', { width: 390, height: 844 });
  check((await homeDeadlines(phone, 'home-390')).includes('[합성] 보고서 제출'), 'phone home shows it');
  const wide = await phone.evaluate(() => document.documentElement.scrollWidth);
  check(wide <= 390, 'no horizontal scroll on phone', String(wide));

  fs.writeFileSync(`${dir}/not-a-calendar.ics`, '<html>login</html>');
  message = await importFile(`${dir}/not-a-calendar.ics`);
  check(message.includes('iCalendar 형식'), 'wrong content explains itself', message);

  await page.getByRole('button', { name: '가져온 일정 삭제' }).click();
  await page.getByRole('button', { name: '삭제 확인' }).click();
  await page.getByRole('status').filter({ hasText: '삭제했어요' }).waitFor();
  check(!(await homeDeadlines(page)).includes('[합성]'), 'delete removes imported events from home');
  check(errors.length === 0, 'no page errors or 5xx', errors.join(' | '));

  console.log(failures ? `FAILURES ${failures}` : 'ALL PASS');
  await browser.close();
  process.exit(failures ? 1 : 0);
})();
