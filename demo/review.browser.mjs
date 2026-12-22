// Optional browser regressions. Serve the static export locally as described in README.md.
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import {after, before, test} from "node:test";

const {chromium} = createRequire(import.meta.url)("playwright");
const url = "http://127.0.0.1:8894/";
let browser;
before(async () => { browser = await chromium.launch({channel:"chrome"}); });
after(async () => { await browser?.close(); });

async function open(t, width = 1440, motion = "no-preference") {
    const phone = width < 900;
    const page = await browser.newPage({
        viewport:{width, height:phone ? 844 : 900}, hasTouch:phone, isMobile:phone,
        colorScheme:"light", reducedMotion:motion
    });
    t.after(() => page.close());
    page.setDefaultTimeout(5000);
    await page.goto(url);
    await page.locator(".athlete").first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    return page;
}

test("keyboard steps from the focused athlete and keeps the selected source on return", async t => {
    const page = await open(t);
    const rows = page.locator(".athlete");
    await rows.first().focus();
    await page.keyboard.press("Tab");
    await page.keyboard.press("ArrowDown");
    assert.match(await page.innerText("#athlete-title"), /Emma/);
    await page.keyboard.press("Enter");
    assert.equal(await page.evaluate(() => document.activeElement.matches("button.session")), true);
    await page.keyboard.press("Enter");
    await page.locator("dialog[open]").waitFor();
    await page.keyboard.press("Escape");
    assert.equal(await page.evaluate(() => document.activeElement.matches("button.session")), true);
    await page.selectOption("#sort", "name");
    assert.match(await page.innerText("#athlete-title"), /Emma/);
    await page.fill("#find", "emm");
    assert.equal(await rows.count(), 1);
    assert.equal(await page.evaluate(() => document.activeElement.selectionStart), 3);
});

test("rapid changes preserve controls, action focus and chart identity on a no-op", async t => {
    const page = await open(t);
    const kept = await page.evaluate(() => {
        const rows = [...document.querySelectorAll(".athlete")];
        const controls = [...document.querySelectorAll("#athlete-title, #reviewed, .session, [data-lift], #values, #rate i")];
        for (let i=0; i<30; i++) rows[i % 5].click();
        const point = document.querySelector(".point");
        rows[4].click();
        document.querySelector('[data-lift="0"]').click();
        return rows.concat(controls,point).every(node => node.isConnected);
    });
    assert.ok(kept);
    await page.click("#reset");
    for (let i=0; i<10; i++) {
        await page.click("#reviewed");
        assert.equal(await page.locator(".athlete").count(), 9-i);
        assert.equal(await page.evaluate(() => document.activeElement.matches("#reviewed, [data-clear]")), true);
    }
    await page.click("[data-filter=reviewed]");
    assert.equal(await page.locator(".athlete").count(), 10);
    await page.click("#reviewed");
    await page.click("[data-filter=pending]");
    assert.equal(await page.locator(".athlete").count(), 1);
});

test("a missing athlete cannot silently become another mobile review on a week change", async t => {
    const page = await open(t,390);
    await page.tap("[data-athlete=A01]");
    await page.tap("#earlier");
    assert.ok(await page.isVisible("#roster"));
    assert.ok(!await page.isVisible("#reviewed"));
    assert.match(await page.innerText("#toast"), /Nora/);
    await page.tap("[data-athlete=A04]");
    await page.tap("#later");
    assert.match(await page.innerText("#athlete-title"), /Adam/);
    await page.tap("#back");
    await page.tap("[data-filter=all]");
    const row = page.locator("[data-athlete=A15]");
    await row.scrollIntoViewIfNeeded();
    const y = await page.evaluate(() => scrollY);
    assert.ok(y > 0);
    await row.tap();
    await page.tap("#back");
    assert.equal(await page.evaluate(() => scrollY), y);
    assert.ok(await row.evaluate(node => document.activeElement === node));
});

test("tap the visible missing marker below the scale, including at the narrowest width", async t => {
    for (const width of [320,390]) {
        const page = await open(t,width);
        await page.tap("[data-athlete=A02]");
        await page.tap('[data-lift="2"]');
        await page.evaluate(() => scrollTo(0,document.documentElement.scrollHeight));
        const marker = await page.locator(".gap .dot").boundingBox();
        const plot = await page.locator(".plot").boundingBox();
        const bar = await page.locator(".actions").boundingBox();
        assert.ok(marker.y >= plot.y+plot.height && marker.y+marker.height < bar.y);
        await page.touchscreen.tap(marker.x+marker.width/2,marker.y+marker.height/2);
        await page.locator("dialog[open]").waitFor();
        assert.match(await page.innerText("tr.focus"),/2120/);
        assert.match(await page.innerText(".source-name"),/No report/);
    }
});

test("reduced motion, single tooltip and filtered log maintain the correct context", async t => {
    const page = await open(t,1440,"reduce");
    await page.click('[data-lift="1"]');
    await page.click("#theme");
    assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
    const points = page.locator(".point");
    await points.first().hover();
    await points.nth(1).focus();
    await page.keyboard.press("Tab");
    assert.equal(await page.locator(".tip:visible").count(),1);
    assert.ok(await points.nth(2).locator(".tip").isVisible());
    await page.click("[data-nav=log]");
    const first = await page.locator("button.log-row").first().elementHandle();
    await page.fill("#log-search","kovacs");
    assert.equal(await page.locator("button.log-row:visible").count(),4);
    assert.ok(await first.evaluate(e => e.isConnected));
    await page.fill("#log-search","no such athlete");
    assert.match(await page.innerText("#records"),/No matching/);
    assert.equal(await page.locator("button.log-row").count(),0);
    await page.fill("#log-search","");
    assert.equal(await page.locator("button.log-row").count(),100);
    assert.ok(await first.evaluate(e => e === document.querySelector("button.log-row")));
});

test("two CSV imports with identical row keys refresh both the roster and source", async t => {
    const page = await open(t);
    const lines = readFileSync(new URL("./sample.csv",import.meta.url),"utf8").trimEnd().split(/\r?\n/);
    for (const rpe of [10,9]) {
        lines[2102] = lines[2102].split(",").slice(0,11).concat(String(rpe)).join(",");
        await page.click("#sheet");
        await page.setInputFiles("#csv",{name:"fixture.csv", mimeType:"text/csv", buffer:Buffer.from(lines.join("\n"))});
        await page.locator("dialog").waitFor({state:"hidden"});
        assert.ok((await page.innerText("[data-athlete=A01]")).includes("+"+(rpe-7.5)));
        await page.locator("button.session").first().click();
        assert.ok((await page.innerText("tr.focus")).includes("7.5 → "+rpe));
        await page.click("#close");
    }
});
