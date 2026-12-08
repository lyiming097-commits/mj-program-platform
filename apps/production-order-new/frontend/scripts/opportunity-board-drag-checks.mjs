import assert from "node:assert/strict";

export async function checkOpportunityBoardDrag(page, { opportunityName, artifacts }) {
  const board = page.getByRole("region", { name: "商机阶段看板", exact: true });
  const card = page.getByRole("article", { name: opportunityName, exact: true });
  const title = card.getByRole("button", { name: `查看商机：${opportunityName}`, exact: true });
  const column = page.getByLabel("在跟线索卡片列表", { exact: true });
  const drawer = page.getByRole("dialog").filter({ has: page.locator("#opportunity-detail-title") });
  const reset = async () => {
    await board.evaluate(el => { el.scrollLeft = 0; });
    await column.evaluate(el => { el.scrollTop = 0; });
    await page.evaluate(() => window.getSelection()?.removeAllRanges());
  };
  const press = async locator => {
    const box = await locator.boundingBox();
    assert.ok(box, "拖动起点应可见");
    const point = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    await page.mouse.move(point.x, point.y);
    await page.mouse.down();
    return point;
  };
  const assertNoAccidentalAction = async () => {
    assert.equal(await drawer.count(), 0, "拖动松手后不应打开商机详情");
    assert.equal(await page.evaluate(() => window.getSelection()?.toString() || ""), "", "拖动不应选中卡片文字");
  };

  // Drag the rendered amount text: the card's stretched title button also
  // covers this area, so testing only the gap between cards misses the bug.
  await reset();
  let point = await press(card.getByText("128,600", { exact: true }));
  await page.mouse.move(point.x - 140, point.y, { steps: 12 });
  await page.mouse.up();
  assert.ok(await board.evaluate(el => el.scrollLeft) >= 130, "应能按住卡片金额横向拖动看板");
  await assertNoAccidentalAction();

  await reset();
  point = await press(title);
  await page.mouse.move(point.x - 120, point.y, { steps: 10 });
  assert.ok(await board.evaluate(el => el.scrollLeft) >= 110, "应能按住卡片标题横向拖动看板");
  await page.screenshot({ path: `${artifacts}/board-card-drag.png` });
  await page.mouse.up();
  await assertNoAccidentalAction();
  // A new click immediately after a drag must still open the card.
  await title.click();
  await drawer.getByText("测试项目概况", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });

  await reset();
  point = await press(title);
  const boardBox = await board.boundingBox();
  await page.mouse.move(boardBox.x - 12, point.y, { steps: 12 });
  const outsideScroll = await board.evaluate(el => el.scrollLeft);
  await page.mouse.move(boardBox.x - 42, point.y, { steps: 4 });
  assert.ok(await board.evaluate(el => el.scrollLeft) >= outsideScroll + 25, "离开看板边界后仍应跟随拖动");
  await page.mouse.up();
  const releasedScroll = await board.evaluate(el => el.scrollLeft);
  await page.mouse.move(point.x, point.y);
  assert.equal(await board.evaluate(el => el.scrollLeft), releasedScroll, "在看板外松手后应停止拖动");
  await assertNoAccidentalAction();

  await reset();
  point = await press(card.getByText("128,600", { exact: true }));
  await page.mouse.move(point.x, point.y - 100, { steps: 10 });
  await page.mouse.up();
  assert.ok(await column.evaluate(el => el.scrollTop) >= 90, "应能按住卡片上下浏览当前阶段");
  assert.equal(await board.evaluate(el => el.scrollLeft), 0, "纵向拖动不应带动横向看板");
  assert.equal(await page.getByLabel("确认商机卡片列表", { exact: true }).evaluate(el => el.scrollTop), 0, "纵向拖动只影响起始阶段");
  await assertNoAccidentalAction();

  await reset();
  point = await press(title);
  await page.mouse.move(point.x - 60, point.y, { steps: 6 });
  await page.mouse.up();
  await title.focus();
  await page.keyboard.press("Enter");
  await drawer.getByText("测试项目概况", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  assert.equal(await title.evaluate(el => document.activeElement === el), true);

  await reset();
  const amountBox = await card.getByText("128,600", { exact: true }).boundingBox();
  await page.mouse.move(amountBox.x + 10, amountBox.y + 5);
  await page.mouse.wheel(0, 140);
  await page.waitForFunction(() => document.querySelector('[aria-label="在跟线索卡片列表"]').scrollTop > 0);
  await reset();
}
