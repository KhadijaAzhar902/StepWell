/**
 * A new customer's first visit, in a real browser: sign up, make a key, connect
 * the example agent, start a run, approve the refund and see it finish.
 *
 * Needs a running server with an empty database: node e2e/journey.mjs [folder for screenshots]
 */

import { spawn } from "node:child_process";
import { chromium } from "playwright-core";

const url = process.env.STEPWELL_URL ?? "http://localhost:8000";
const folder = process.argv[2];
const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL ?? "chrome" });
const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
page.setDefaultTimeout(20_000);

const problems = [];
page.on("pageerror", (error) => problems.push(String(error)));
page.on("console", (message) => {
  // The first visit asks who is signed in, and "nobody" is a 401.
  if (message.type() === "error" && !message.text().includes("401")) problems.push(message.text());
});

const shot = (name) => folder && page.screenshot({ path: `${folder}/${name}.png`, fullPage: true });
const open = (name) => page.getByRole("navigation").getByRole("link", { name }).click();
const press = (name) => page.getByRole("button", { name, exact: true }).click();

let worker;
try {
  await page.goto(url);
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Your name").fill("Maya Lindqvist");
  await page.getByLabel("Work email").fill("maya@example.com");
  await page.getByLabel("New password").fill("correct horse battery");
  await page.getByLabel("Team name").fill("Lamp & Loom");
  await shot("1-sign-up");
  await press("Create account");
  await page.getByText("Nothing needs you right now.").waitFor();

  await open("Agents");
  await page.getByText("Create a worker key").waitFor();
  await shot("2-set-up");

  await open("Settings");
  await page.getByLabel("Name", { exact: true }).fill("first worker");
  await press("Create key");
  const key = await page.locator(".secret code").textContent();
  await shot("3-settings");

  worker = spawn(process.env.PYTHON ?? "python", ["../examples/refunds/agent.py", "--scripted"], {
    env: { ...process.env, STEPWELL_URL: url, STEPWELL_API_KEY: key },
    stdio: "inherit",
  });
  await open("Agents");
  await page.getByText("Worker connected").waitFor();
  await shot("4-agents");

  await open("Runs");
  await press("Start a run");
  await page
    .getByLabel("What should it do?")
    .fill("My lamp from order A-1001 arrived broken. Can I have my money back?");
  await press("Start");
  await page.getByText("Allow this?").waitFor();
  await shot("5-waiting-run");

  await open("Inbox");
  await page.getByText("6400").waitFor();
  await shot("6-inbox");
  await page.getByLabel("Note (optional)").fill("Photo checked.");
  await press("Approve");
  await page.getByText("Nothing needs you right now.").waitFor();

  await open("Runs");
  await page.getByRole("cell", { name: "Completed" }).waitFor();
  await shot("7-runs");
  await page.getByRole("link", { name: /My lamp/ }).click();
  await page.getByText("All done! Refunded 64.00").waitFor();
  await page.getByText("decided by maya@example.com").waitFor();
  await shot("8-finished-run");

  await open("Usage");
  await page.getByText("Tokens per day").waitFor();
  await page.getByRole("button", { name: /[1-9][\d,]* tokens/ }).hover();
  await shot("9-usage");

  await page.setViewportSize({ width: 390, height: 800 });
  for (const name of ["Usage", "Settings", "Runs", "Inbox"]) {
    await open(name);
    await page.waitForTimeout(300);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    if (wide) problems.push(`${name} is wider than a phone`);
  }
  await open("Settings");
  await shot("10-phone");

  await page.getByRole("link", { name: "New team" }).click();
  await page.getByLabel("Team name").fill("Second shop");
  await press("Create team");
  await page.getByText("Nothing needs you right now.").waitFor();
  await page.getByLabel("Team", { exact: true }).selectOption("Lamp & Loom");
  await open("Agents");
  await page.getByRole("heading", { name: "refunds" }).waitFor();

  await press("Sign out");
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await page.goBack();
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
} catch (error) {
  await shot("failed");
  throw error;
} finally {
  worker?.kill();
  await browser.close();
}
if (problems.length) throw new Error(problems.join("\n"));
console.log("The whole journey works.");
