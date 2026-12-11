// Browser E2E of REAL auth (dev outbox mode): signup -> code from outbox -> onboarding gate -> logout -> relogin.
// Usage: node auth-flow.mjs signup | restart-check | relogin   (run by run-auth-e2e.sh against an isolated API + DB)
// Env: CP_WEB_URL, CP_OUTBOX_DIR, CP_SHOTS, PW_MODULE (path to playwright-core), PW_CHROMIUM (browser binary).
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const pw = await import(process.env.PW_MODULE || 'playwright');
const URL = process.env.CP_WEB_URL || 'http://127.0.0.1:5173';
const OUTBOX = process.env.CP_OUTBOX_DIR;
const EMAIL = 'e2e.auth@skku.edu';
const PASSWORD = 'E2e-pass1!';
const phase = process.argv[2] || 'signup';
const STATE = process.env.CP_E2E_STATE; // cookie jar carried across phases (a "browser restart")

const fail = (m) => {
  console.error(`FAIL: ${m}`);
  process.exitCode = 1;
};
const check = (cond, m) => cond || fail(m);

function codeFor(email) {
  const files = readdirSync(OUTBOX).filter((f) => f.endsWith('.json')).sort().reverse();
  for (const f of files) {
    const mail = JSON.parse(readFileSync(join(OUTBOX, f), 'utf8'));
    if (mail.to === email) return mail.body.match(/\b(\d{6})\b/)[1];
  }
  throw new Error('no mail in outbox');
}

const browser = await pw.chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
const context = await browser.newContext({
  viewport: { width: 390, height: 844 },
  ...(phase !== 'signup' && STATE ? { storageState: STATE } : {}),
});
const page = await context.newPage();
const submit = (name) => page.getByRole('button', { name, exact: true });
try {
  if (phase === 'signup') {
    await page.goto(`${URL}/`);
    await page.waitForURL('**/login');
    check(!(await page.getByText('MOCK').count()), 'MOCK banner must not show in real mode');
    check(!(await page.getByText('데모 학생으로 시작').count()), 'demo accounts must not show in real mode');
    await page.getByRole('button', { name: '회원가입', exact: true }).click();
    await page.getByLabel('학교 이메일').fill(EMAIL);
    await submit('인증 코드 받기').click();
    const notice = page.getByRole('status').filter({ hasText: '인증 코드를 보냈어요' });
    await notice.waitFor();
    check(!/\d{6}/.test(await notice.innerText()), 'the code must not be shown in the UI');
    await page.getByLabel('인증 코드 6자리').fill(codeFor(EMAIL));
    await page.locator('input[type=password]').fill(PASSWORD);
    await submit('회원가입').click();
    await page.waitForURL('**/onboarding'); // authenticated, not yet onboarded
    // token hygiene: HttpOnly cookie only; nothing secret reachable from JS
    const cookies = await context.cookies();
    const sess = cookies.find((c) => c.name === 'cp_session');
    check(sess && sess.httpOnly && sess.sameSite === 'Lax', 'session cookie must be HttpOnly + SameSite=Lax');
    const exposed = await page.evaluate(
      (t) => JSON.stringify([document.cookie, { ...localStorage }, { ...sessionStorage }]).includes(t),
      sess.value,
    );
    check(!exposed, 'session token must not be readable from JavaScript/web storage');
    await context.storageState({ path: STATE });
    console.log('signup OK');
  } else if (phase === 'restart-check') {
    await page.goto(`${URL}/profile`); // API was restarted: the session must survive (SQLite)
    await page.waitForURL('**/onboarding');
    console.log('session survived API restart OK');
  } else {
    await page.goto(`${URL}/login`);
    await page.getByTestId('session-status').waitFor();
    await page.getByRole('button', { name: '로그아웃' }).click();
    await page.waitForFunction(() => !document.querySelector('[data-testid=session-status]'));
    await page.goto(`${URL}/`);
    await page.waitForURL('**/login'); // logged out: guarded route bounces
    await page.getByLabel('학교 이메일').fill(EMAIL);
    await page.locator('input[type=password]').fill('Wrong-pass1!');
    await submit('로그인').click();
    await page.getByRole('alert').waitFor();
    await page.locator('input[type=password]').fill(PASSWORD);
    await submit('로그인').click();
    await page.waitForURL('**/onboarding'); // relogin OK (fake onboarding state: not onboarded)
    console.log('logout + relogin OK');
  }
} catch (e) {
  fail(e.message.split('\n')[0]);
  if (process.env.CP_SHOTS) await page.screenshot({ path: join(process.env.CP_SHOTS, `auth-${phase}-fail.png`) });
} finally {
  await browser.close();
}
