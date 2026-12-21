// Drives one capture session in a real Chromium with file-backed capture devices.
const path = require('path');
const puppeteer = require(path.join(__dirname, '..', 'node_modules', 'puppeteer'));

const args = JSON.parse(process.argv[2]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
      '--use-fake-ui-for-media-stream',
      '--use-fake-device-for-media-stream',
      `--use-file-for-fake-video-capture=${args.y4m}`,
      `--use-file-for-fake-audio-capture=${args.wav}`,
      '--autoplay-policy=no-user-gesture-required',
      '--window-size=1280,960',
    ],
  });
  const errors = [];
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 960 });
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text().slice(0, 300));
    });
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 300)));
    page.on('response', (r) => {
      if (r.status() >= 400) errors.push(`http ${r.status()} ${r.url().slice(0, 160)}`);
    });
    await page.goto(args.url, { waitUntil: 'domcontentloaded', timeout: 30000 });

    let result = null;
    const deadline = Date.now() + (args.timeoutMs || 45000);
    while (Date.now() < deadline) {
      result = await page.evaluate(() => window.__result || null).catch(() => null);
      if (result) break;
      await sleep(250);
    }
    if (args.screenshot) {
      await page.screenshot({ path: args.screenshot }).catch(() => {});
    }
    process.stdout.write(JSON.stringify({ result, errors }));
  } catch (e) {
    process.stdout.write(JSON.stringify({ result: null, errors: [...errors, String(e).slice(0, 400)] }));
  } finally {
    await browser.close();
  }
})();
