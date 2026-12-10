// Capture README screenshots from a running Unrenewed site (demo data).
//
//   node scripts/screenshots.cjs http://127.0.0.1:8000 docs/images [scale]
//
// Needs Playwright (npm i -D playwright, or a global install). Pages are chosen
// from the site itself so the script works on any demo database.
"use strict";
const { chromium } = require("playwright");
const { mkdir } = require("node:fs/promises");


async function main() {
  const base = (process.argv[2] || "http://127.0.0.1:8000").replace(/\/$/, "");
  const out = process.argv[3] || "docs/images";
  const scale = Number(process.argv[4] || 2);
  await mkdir(out, { recursive: true });

  const browser = await chromium.launch();

  async function shoot(name, path, { width = 1280, height = 900, full = false, dark = false, prepare } = {}) {
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor: scale,
      colorScheme: dark ? "dark" : "light",
    });
    await page.goto(base + path, { waitUntil: "networkidle" });
    if (prepare) await prepare(page);
    await page.screenshot({ path: `${out}/${name}.png`, fullPage: full });
    console.log(`${out}/${name}.png  <-  ${path}`);
    await page.close();
  }

  async function api(path) {
    const res = await fetch(base + path);
    if (!res.ok) throw new Error(`${path}: ${res.status}`);
    return res.json();
  }

  // Pick showcase records: a likely-public-domain registration with a clean parse,
  // and a renewed one.
  const unrenewed = await api("/api/search?kind=registration&renewed=false&year_from=1938&year_to=1938&limit=50");
  const free = unrenewed.results.find((r) => r.verdict.status === "likely_public_domain") || unrenewed.results[0];
  const renewed = await api("/api/search?kind=registration&renewed=true&year_from=1938&year_to=1938&limit=5");
  const queue = await api("/api/search?q=&limit=1");

  const waitForViewer = async (page) => {
    await page.waitForSelector('.viewer[data-ready="true"]', { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(1200);
  };

  await shoot("home", "/", { height: 1000 });
  await shoot("search", `/search?q=${encodeURIComponent(free.title.split(" ").slice(-2).join(" "))}`, { height: 860 });
  await shoot("search-unrenewed", "/search?kind=registration&renewed=no&from=1938&to=1939", { height: 1100 });
  await shoot("record", `/record/${free.id}`, { height: 1250, prepare: waitForViewer });
  if (renewed.results.length) {
    await shoot("record-renewed", `/record/${renewed.results[0].id}`, { height: 1250, prepare: waitForViewer });
  }
  await shoot("record-dark", `/record/${free.id}`, { height: 1250, dark: true, prepare: waitForViewer });
  await shoot("public-domain-day", "/public-domain-day/2027", { height: 1000 });
  await shoot("proofread", "/proofread", { height: 1000 });
  await shoot("coverage", "/coverage", { height: 900 });
  await shoot("mobile-record", `/record/${free.id}`, { width: 390, height: 844, prepare: waitForViewer });
  void queue;

  await browser.close();

}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
