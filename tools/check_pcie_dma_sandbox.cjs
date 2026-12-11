const fs = require("fs");
const path = require("path");
const { chromium } = require("../.browser-tools/node_modules/playwright");

const root = path.resolve(__dirname, "..");
const target = path.join(root, "docs", "B. 总线协议", "D. 专用网络总线", "html", "10.3-pcie-dma-cache-sandbox.html");
const chromePath = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

// 1) 语法检查：抽出内联 <script> 交给 node --check
const html = fs.readFileSync(target, "utf8");
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { throw new Error("no inline script found"); }
const tmp = path.join(process.env.TEMP || ".", "sandbox-check.js");
fs.writeFileSync(tmp, m[1], "utf8");
const { execFileSync } = require("child_process");
execFileSync(process.execPath, ["--check", tmp], { stdio: "inherit" });
console.log("[OK] 内联 <script> 通过 node --check 语法校验");

(async () => {
  const browser = await chromium.launch({ executablePath: chromePath, headless: true });
  const page = await browser.newPage({ viewport: { width: 1180, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (msg) => { if (msg.type() === "error") errors.push(msg.text()); });
  await page.goto("file:///" + target.replace(/\\/g, "/"));
  await page.waitForTimeout(300);

  const measure = async (label) => {
    const info = await page.evaluate(() => ({
      scrollH: document.documentElement.scrollHeight,
      bodyH: document.body.getBoundingClientRect().height,
      innerH: window.innerHeight
    }));
    console.log(`[HEIGHT] ${label}: scrollHeight=${info.scrollH} body=${Math.round(info.bodyH)}`);
    return info;
  };

  await measure("场景1 步骤1");
  for (let s = 0; s < 5; s++) {
    await page.click("#presets .preset[data-sc='" + s + "']");
    await measure("场景" + (s + 1) + " 步骤1");
    for (let k = 0; k < 4; k++) await page.click("#btn-next");
    await measure("场景" + (s + 1) + " 末步");
  }

  // 交互自检：自动播放、重置、上一步
  await page.click("#presets .preset[data-sc='1']");
  await page.click("#btn-play");
  await page.waitForTimeout(2600);
  const afterPlay = await page.textContent("#step-num");
  console.log("[PLAY] 自动播放后步骤：" + afterPlay);
  await page.click("#btn-play");
  await page.click("#btn-reset");
  console.log("[RESET] 重置后步骤：" + await page.textContent("#step-num"));

  const dark = await browser.newPage({ viewport: { width: 1180, height: 900 }, colorScheme: "dark" });
  await dark.goto("file:///" + target.replace(/\\/g, "/"));
  await dark.waitForTimeout(300);
  const darkH = await dark.evaluate(() => document.documentElement.scrollHeight);
  console.log(`[HEIGHT] 深色模式 scrollHeight=${darkH}`);
  await dark.screenshot({ path: path.join(root, "reviews", "evidence", "B-D.10", "10.3-pcie-dma-cache-sandbox-dark.png"), fullPage: true });

  await page.screenshot({ path: path.join(root, "reviews", "evidence", "B-D.10", "10.3-pcie-dma-cache-sandbox-light.png"), fullPage: true });

  if (errors.length) {
    console.log("[FAIL] 页面报错：" + JSON.stringify(errors));
    process.exitCode = 1;
  } else {
    console.log("[OK] 页面无 pageerror / console.error");
  }
  await browser.close();
})();
