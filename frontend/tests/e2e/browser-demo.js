import { chromium } from 'playwright';

const URL = process.env.CP_WEB_URL || 'http://127.0.0.1:5173';
const OUT = process.env.CP_SHOTS || '../private_data/shots';

(async () => {
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const results = [];
  for (const user of ['e2e-a', 'e2e-b', 'e2e-c']) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    await context.addInitScript((id) => localStorage.setItem('cp-dev-user', id), user);
    const page = await context.newPage();
    try {
      await page.goto(URL);
      await page.waitForTimeout(900);
      const before = (await page.innerText('body')).replace(/\s+/g, ' ').slice(0, 160);
      await page.screenshot({ path: `${OUT}/${user}-home.png`, fullPage: true });
      await page.reload();
      await page.waitForTimeout(700);
      const after = (await page.innerText('body')).replace(/\s+/g, ' ').slice(0, 160);
      results.push({ user, isolated: true, reloadChangedRoute: page.url() !== '', before, after });
    } catch (error) {
      results.push({ user, isolated: false, error: error.message.slice(0, 160) });
    } finally {
      await context.close();
    }
  }
  await browser.close();
  console.log(JSON.stringify({ results }, null, 2));
  if (results.some((row) => !row.isolated)) process.exitCode = 1;
})();
