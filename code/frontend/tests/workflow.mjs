import { test } from "node:test";
import assert from "node:assert/strict";

import { readFile } from "node:fs/promises";
import { chromium } from "playwright";
const origin = process.env.CDA_TEST_URL ?? "http://127.0.0.1:5173";
const catalog = await readFile(
  new URL("../../../dataset/sample_marketing_requests.csv", import.meta.url),
  "utf8",
);
const [header, first, second] = catalog.trim().split(/\r?\n/);
const upload = [
  header.replace("case_id", "Client ID") + ",Archive",
  first + ",case_01",
  second.replace("case_02", "client2") + ",case_02",
  first.replace("case_01", "unknown") + ",",
].join("\n");
test(
  "Real CSV, corrections, batch, replay, evaluator and verified downloads",
  { timeout: 180000 },
  async (t) => {
    const browser = await chromium.launch({
      channel: process.env.CDA_BROWSER ?? "chrome",
      headless: true,
    });
    t.after(() => browser.close());
    const page = await browser.newPage({
      viewport: { width: 1320, height: 900 },
    });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.setDefaultTimeout(30000);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const link = (name) => page.getByRole("link", { name, exact: true });
    try {
      await page.goto(origin);
      await link("Campaign Processing").click();
      await button("Charcoal & Beige").click();
      await page.locator("input[type=file]").setInputFiles({
        name: "bad.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("abc"),
      });
      await page.getByText("Choose a .csv file.").waitFor();
      const files = await page.evaluateHandle((csv) => {
        const transfer = new DataTransfer();
        transfer.items.add(
          new File([csv], "requests.csv", { type: "text/csv" }),
        );
        return transfer;
      }, upload);
      await page
        .locator("label")
        .filter({ has: page.locator("input[type=file]") })
        .dispatchEvent("drop", { dataTransfer: files });
      await page.getByText(/Missing required columns/).waitFor();
      await button("Use challenge column names").click();
      await page.getByLabel(/Client case ID/).selectOption("Client ID");
      await page.getByLabel(/Archive case ID/).selectOption("Archive");
      await page.getByText("2 valid · 1 rejected").waitFor();
      await button("Review and start").click();
      await button("Start batch").click();
      await page
        .getByText(/Finished · 2 completed/)
        .waitFor({ timeout: 60000 });
      const id = new URL(page.url()).searchParams.get("batchId");
      assert.match(id, /^[0-9a-f]{32}$/);
      await page.getByLabel("Search results").fill("client2");
      assert.equal(await link("case_01").count(), 0);
      for (const name of ["Export filtered", "Export all results"]) {
        const pending = page.waitForEvent("download");
        await button(name).click();
        const file = await pending;
        const csv = await readFile(await file.path(), "utf8");
        assert.ok(file.suggestedFilename().includes(id));
        assert.ok(csv.includes(id) && csv.includes(",client2,case_02,"));
        assert.equal(
          csv.includes(",case_01,case_01,"),
          name === "Export all results",
        );
      }
      await link("New batch").click();
      await page.locator(`a[href="/processing?batchId=${id}"]`).click();
      await link("client2").click();
      await page.reload();
      await page.getByText(/Archive evidence from case_02/).waitFor();
      await page.getByText("Placement decisions and constraints").waitFor();
      await page.getByText(/Performance evidence \(/).click();
      await page.getByText("Inspect served media and clearance").click();
      await page.getByText("Audit trail and citations").click();
      await link("Review evaluation").click();
      await page.getByText("All submitted cases passed").waitFor();
      await page.getByText(/client2 · PASS/).click();
      await page
        .locator("details[open]")
        .getByText(/Passed — Source records/)
        .waitFor();
      await page.getByLabel("Verdict").selectOption("FAIL");
      await page.getByText("No matching cases").waitFor();
      await page.getByLabel("Verdict").selectOption("PASS");
      await link("View decisions and export").click();
      await button("Pitch Black").click();
      await link("New batch").click();
      await button("Challenge samples").click();
      await page.getByText("37 valid · 0 rejected").waitFor();
      await button("Review and start").click();
      await button("Start batch").click();
      await page
        .getByText(/Finished · 37 completed/)
        .waitFor({ timeout: 70000 });
      await page.getByLabel("Sort by").selectOption("allocated");
      await button("Ascending").click();
      await button("Descending").waitFor();
      await button("Next").first().click();
      await page.getByText(/Page 2 of 3/).waitFor();
      const pending = page.waitForEvent("download");
      await button("Export all results").click();
      const csv = await readFile(await (await pending).path(), "utf8");
      assert.ok(
        csv.startsWith("case_id,allocations_json,unallocated_budget_usd,"),
      );
      assert.equal(csv.trim().split("\n").length, 38);
      await link("New batch").click();
      const mixed = [
        header,
        first.replace(
          "Boston",
          "Compare peer reference extract delivery_999999999. Boston",
        ),
        second.replace("IKEA", "Prepare a new still-image ad. IKEA"),
      ].join("\n");
      await page.locator("input[type=file]").setInputFiles({
        name: "mixed.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(mixed),
      });
      await page.getByText("2 valid · 0 rejected").waitFor();
      await button("Review and start").click();
      await button("Start batch").click();
      await page.getByText(/Finished · 1 completed · 1 failed/).waitFor();
      await page.getByLabel("Processing status").selectOption("failed");
      await page.getByText(/Decision could not/).waitFor();
      assert.equal(await link("case_02").count(), 0);
      await link("Open evaluator").click();
      await page.getByText("Evaluation failed", { exact: true }).waitFor();
      await page.getByLabel("Verdict").selectOption("FAIL");
      await page.getByText(/case_02 · FAIL/).click();
      await page.getByText(/Failed — missing new creative/).waitFor();
      assert.deepEqual(errors, []);
    } catch (error) {
      console.error(
        page.url(),
        errors,
        (await page.locator("body").innerText()).slice(0, 1400),
      );
      throw error;
    }
  },
);

test(
  "Scored requests through the application",
  { timeout: 300000, skip: process.env.CDA_FULL_TEST !== "1" },
  async (t) => {
    const browser = await chromium.launch({
      channel: process.env.CDA_BROWSER ?? "chrome",
      headless: true,
    });
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.goto(origin + "/processing");
    const button = (name) => page.getByRole("button", { name, exact: true });
    await button("Scored requests").click();
    await page.getByText("500 valid · 0 rejected").waitFor();
    await button("Review and start").click();
    await button("Start batch").click();
    await page
      .getByText(/Finished · 500 completed/)
      .waitFor({ timeout: 260000 });
    await page.getByText(/500 passed evaluation/).waitFor();
    const download = page.waitForEvent("download");
    await button("Export all results").click();
    const data = await readFile(await (await download).path(), "utf8");
    assert.equal(data.trim().split("\n").length, 501);
    assert.equal(
      data.split("\n")[0],
      (
        await readFile(
          new URL("../../../dataset/output.csv", import.meta.url),
          "utf8",
        )
      ).trim(),
    );
  },
);
