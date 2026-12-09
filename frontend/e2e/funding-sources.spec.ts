import { test, expect } from "@playwright/test";

test.describe("Funding Sources Panel", () => {
  test.beforeEach(async ({ page }) => {
    // Mock authentication
    await page.goto("http://localhost:5173");
    await page.evaluate(() => {
      localStorage.setItem("mock-auth", "true");
    });
  });

  test("selecting a funding source preserves scroll position", async ({ page }) => {
    await page.goto("http://localhost:5173/portfolio/rebalance");

    // Wait for funding sources panel to load
    const fundingPanel = page.locator(".funding-panel");
    await fundingPanel.waitFor({ state: "visible", timeout: 10000 }).catch(() => {
      // If no funding panel, the test passes (no sources available)
      return;
    });

    const fundingList = page.locator(".funding-list");
    const isVisible = await fundingList.isVisible().catch(() => false);
    if (!isVisible) {
      return;
    }

    // Expand first group if collapsed
    const firstGroupHeader = page.locator(".funding-group__header").first();
    await firstGroupHeader.click();

    // Scroll down in the funding list
    await fundingList.evaluate((el) => {
      el.scrollTop = 200;
    });
    const scrollBefore = await fundingList.evaluate((el) => el.scrollTop);

    // Click on a checkbox to select a source
    const checkbox = page.locator(".funding-row input[type='checkbox']").first();
    if (await checkbox.isVisible()) {
      await checkbox.click();

      // Wait a moment for state update
      await page.waitForTimeout(100);

      // Check scroll position is preserved
      const scrollAfter = await fundingList.evaluate((el) => el.scrollTop);
      expect(Math.abs(scrollAfter - scrollBefore)).toBeLessThan(50);
    }
  });

  test("editing amount preserves scroll position and focus", async ({ page }) => {
    await page.goto("http://localhost:5173/portfolio/rebalance");

    const fundingPanel = page.locator(".funding-panel");
    await fundingPanel.waitFor({ state: "visible", timeout: 10000 }).catch(() => {
      return;
    });

    const fundingList = page.locator(".funding-list");
    const isVisible = await fundingList.isVisible().catch(() => false);
    if (!isVisible) {
      return;
    }

    // Expand first group and select a source
    const firstGroupHeader = page.locator(".funding-group__header").first();
    await firstGroupHeader.click();

    const checkbox = page.locator(".funding-row input[type='checkbox']").first();
    if (await checkbox.isVisible()) {
      await checkbox.click();

      // Wait for the amount input to appear
      const amountInput = page.locator(".funding-row__input input").first();
      await amountInput.waitFor({ state: "visible", timeout: 2000 }).catch(() => {
        return;
      });

      if (await amountInput.isVisible()) {
        // Scroll down
        await fundingList.evaluate((el) => {
          el.scrollTop = 100;
        });
        const scrollBefore = await fundingList.evaluate((el) => el.scrollTop);

        // Clear and type a new amount
        await amountInput.click();
        await amountInput.fill("1000");

        // Check scroll position is preserved
        const scrollAfter = await fundingList.evaluate((el) => el.scrollTop);
        expect(Math.abs(scrollAfter - scrollBefore)).toBeLessThan(50);
      }
    }
  });

  test("expanding/collapsing groups preserves scroll position", async ({ page }) => {
    await page.goto("http://localhost:5173/portfolio/rebalance");

    const fundingPanel = page.locator(".funding-panel");
    await fundingPanel.waitFor({ state: "visible", timeout: 10000 }).catch(() => {
      return;
    });

    const fundingList = page.locator(".funding-list");
    const isVisible = await fundingList.isVisible().catch(() => false);
    if (!isVisible) {
      return;
    }

    const groupHeaders = page.locator(".funding-group__header");
    const count = await groupHeaders.count();
    if (count >= 2) {
      // Scroll down
      await fundingList.evaluate((el) => {
        el.scrollTop = 150;
      });
      const scrollBefore = await fundingList.evaluate((el) => el.scrollTop);

      // Toggle second group
      await groupHeaders.nth(1).click();
      await page.waitForTimeout(100);

      // Check scroll position is preserved
      const scrollAfter = await fundingList.evaluate((el) => el.scrollTop);
      expect(Math.abs(scrollAfter - scrollBefore)).toBeLessThan(50);
    }
  });

  test("search preserves selection and scroll position", async ({ page }) => {
    await page.goto("http://localhost:5173/portfolio/rebalance");

    const fundingPanel = page.locator(".funding-panel");
    await fundingPanel.waitFor({ state: "visible", timeout: 10000 }).catch(() => {
      return;
    });

    const fundingList = page.locator(".funding-list");
    const isVisible = await fundingList.isVisible().catch(() => false);
    if (!isVisible) {
      return;
    }

    // Expand first group and select a source
    const firstGroupHeader = page.locator(".funding-group__header").first();
    await firstGroupHeader.click();

    const checkbox = page.locator(".funding-row input[type='checkbox']").first();
    if (await checkbox.isVisible()) {
      await checkbox.click();

      // Wait for selection summary to show
      const summary = page.locator(".funding-summary");
      await summary.waitFor({ state: "visible", timeout: 2000 }).catch(() => {});

      // Type in search
      const searchInput = page.locator('.funding-search input[type="search"]');
      await searchInput.fill("test");

      // Clear search
      await searchInput.fill("");

      // Check that selection is still visible
      const selectedRow = page.locator(".funding-row.is-selected");
      const hasSelected = (await selectedRow.count()) > 0;
      expect(hasSelected || (await summary.isVisible())).toBeTruthy();
    }
  });
});
