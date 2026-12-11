const { chromium } = require("playwright");
const fs = require("fs");

const URL = process.env.CP_WEB_URL || "http://127.0.0.1:5175";
const OUT = process.env.CP_SHOTS || "docs/screenshots/beta";
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const browser = await chromium.launch(
    process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {},
  );
  const results = [];
  const check = async (name, fn) => {
    try {
      await fn();
      results.push(`${name}: PASS`);
    } catch (e) {
      results.push(`${name}: FAIL ${e.message}`);
      throw e;
    }
  };
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
  });
  await context.addInitScript(() =>
    localStorage.setItem("cp-dev-user", "beta-a"),
  );
  const page = await context.newPage();
  const api = (method, path, body, user = "beta-a") =>
    page.evaluate(
      async ({ method, path, body, user }) => {
        const response = await fetch(`/api/v1${path}`, {
          method,
          headers: { "Content-Type": "application/json", "X-Dev-User": user },
          body: body === undefined ? undefined : JSON.stringify(body),
        });
        if (!response.ok)
          throw new Error(`${method} ${path} -> ${response.status}`);
        return response.status === 204 ? null : response.json();
      },
      { method, path, body, user },
    );
  await page.goto(URL + "/campus-life");
  await page.waitForTimeout(1000);
  await check("unified today synthetic event types", async () => {
    const text = await page.innerText("body");
    if (!text.includes("Unified Today") || !text.includes("SYNTHETIC"))
      throw new Error("beta page or synthetic badge missing");
    for (const label of ["과제", "시험", "학사 일정"])
      if (!text.includes(label)) throw new Error(`${label} missing`);
  });
  await page.screenshot({ path: `${OUT}/campus-life-390.png`, fullPage: true });
  await check("personal event create edit delete", async () => {
    const created = await api("POST", "/events/personal", {
      title: "E2E 개인 일정",
      startAt: "2026-12-03T19:00:00+09:00",
    });
    const edited = await api("PUT", `/events/personal/${created.eventId}`, {
      title: "E2E 개인 일정 수정",
      startAt: "2026-12-03T20:00:00+09:00",
    });
    if (edited.title !== "E2E 개인 일정 수정")
      throw new Error("edit not reflected");
    await api("DELETE", `/events/personal/${created.eventId}`);
  });
  await check("create meetup apply accept reject cancel close", async () => {
    const meetup = await api("POST", "/social/meetups", {
      title: "E2E 밥약",
      date: "2026-12-05",
      time: "12:30",
      campus: "인문사회",
      capacity: 3,
      interestTags: ["coding"],
      exchange: true,
    });
    const application = await api(
      "POST",
      `/social/meetups/${meetup.meetupId}/applications`,
      undefined,
      "beta-b",
    );
    await api(
      "PATCH",
      `/social/meetups/${meetup.meetupId}/applications/${application.applicationId}`,
      { status: "rejected" },
    );
    const second = await api(
      "POST",
      `/social/meetups/${meetup.meetupId}/applications`,
      undefined,
      "beta-c",
    );
    await api(
      "DELETE",
      `/social/meetups/${meetup.meetupId}/applications/${second.applicationId}`,
      undefined,
      "beta-c",
    );
    const third = await api(
      "POST",
      `/social/meetups/${meetup.meetupId}/applications`,
      undefined,
      "beta-d",
    );
    await api(
      "PATCH",
      `/social/meetups/${meetup.meetupId}/applications/${third.applicationId}`,
      { status: "accepted" },
    );
    const closed = await api(
      "POST",
      `/social/meetups/${meetup.meetupId}/close`,
    );
    if (closed.status !== "closed") throw new Error("close not reflected");
  });
  await check("lounge visibility and block/report", async () => {
    const lounge = await api("GET", "/social/lounge", undefined, "beta-c");
    if (lounge.profiles.some((item) => item.userId === "beta-d"))
      throw new Error("blocked profile visible");
    await api("POST", "/social/report/beta-d", {
      reason: "E2E synthetic report",
    });
  });
  await page.reload();
  await page.waitForTimeout(800);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.screenshot({
    path: `${OUT}/campus-life-1280.png`,
    fullPage: true,
  });
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  if (width > 1280) throw new Error(`horizontal overflow ${width}`);
  await browser.close();
  console.log(results.join("\n"));
})().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
