// Prints each synthetic contract (fixtures/contracts/*.json) to a PDF with Chrome, one PDF page per
// benchmark page, so the benchmark exercises the real PDF extraction (rtl.py) like an upload.
//
//   npm install --prefix /tmp/pw playwright-core@1.49.1
//   PLAYWRIGHT_CORE=/tmp/pw/node_modules/playwright-core/index.mjs node scripts/chat-eval/arabic_long/render_pdfs.mjs
//
// Needs a local Google Chrome (CHROME_PATH to override). The generated PDFs are committed, so
// running the benchmark doesn't need this step.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = await import(process.env.PLAYWRIGHT_CORE ?? "playwright-core");
const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.join(here, "fixtures", "contracts");
const target = path.join(here, "fixtures", "pdf");
fs.mkdirSync(target, { recursive: true });

const escape = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
});
const page = await browser.newPage();
for (const file of fs.readdirSync(source).filter((f) => f.endsWith(".json")).sort()) {
  const output = path.join(target, file.replace(".json", ".pdf"));
  if (fs.existsSync(output) && !process.env.FORCE) continue; // FORCE=1 re-renders everything
  const contract = JSON.parse(fs.readFileSync(path.join(source, file), "utf8"));
  const pages = contract.pages
    .map((text) => `<section>${text.split("\n").map((line) => `<p>${escape(line)}</p>`).join("")}</section>`)
    .join("");
  await page.setContent(`<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>
    @page { size: A4; margin: 16mm 18mm; }
    body { font-family: Arial, sans-serif; font-size: 10pt; line-height: 1.5; margin: 0; }
    section { break-after: page; } section:last-child { break-after: auto; }
    p { margin: 0 0 5pt; text-align: justify; }
  </style></head><body>${pages}</body></html>`);
  await page.pdf({ path: output, format: "A4", printBackground: false });
  console.log(file, contract.pages.length, "pages");
}
await browser.close();
