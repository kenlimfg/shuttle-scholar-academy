import { openMoreDestination } from './helpers/navigation.js';
import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type Page,
  type PlaywrightTestArgs,
  type Response,
  type Route,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import {
  AttendanceStatus,
  attendanceFor,
  openAttendanceLesson,
  readAttendanceRoster,
  saveAttendance,
  type AttendanceParticipant,
  type AttendanceRoster,
} from './helpers/attendance.js';
import {
  billsForStudent,
  generateCharges,
  openBillingMonth,
  parseBill,
  prepareBillingMonth,
  readBillingMonth,
  type Bill,
  type BillingCharge,
  type BillingMonth,
  type BillingReceipt,
} from './helpers/billing.js';
import { CatalogCollection, readCatalogRecord, sessionCsrfToken } from './helpers/catalog.js';
import { generateBilling, reconciliationMonth } from './helpers/reconciliation.js';
import {
  BillingFrequency,
  PlanningScenario,
  createPlanningFixture,
  lessonsForSlot,
  participantFor,
  planningMonth,
  updateFixtureFee,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
  type PlanningStudent,
} from './helpers/planning.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

function billCard(page: Page, bill: Bill): Locator {
  return page.locator(`[data-bill-id="${bill.id}"]`);
}

function markPaidButton(page: Page, bill: Bill): Locator {
  return billCard(page, bill).getByRole('button', { name: 'Mark paid', exact: true });
}

function settledCard(page: Page, bill: Bill): Locator {
  return page.getByRole('region', { name: /^Paid\b/ }).locator(`[data-bill-id="${bill.id}"]`);
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
}

async function settleBill(page: Page, bill: Bill): Promise<Bill> {
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/bills/${bill.id}/settle` &&
      response.request().method() === 'POST',
  );
  await markPaidButton(page, bill).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseBill(payload);
}

test('prepares a monthly bill with a paid carryover, copies its net amount, and records only the transfer', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[0];
  const sourceMonth: string = reconciliationMonth(testInfo, '11');
  const billMonth: string = reconciliationMonth(testInfo, '12');
  const source: MonthlyPlan = await prepareBillingMonth(page.request, sourceMonth, fixture);
  const missed: PlannedLesson = lessonsForSlot(source, fixture.slot.id)[0];
  const original: Bill = billsForStudent(
    await generateBilling(page.request, sourceMonth),
    student.id,
  )[0];
  const headers: Record<string, string> = { 'X-CSRF-Token': await sessionCsrfToken(page.request) };
  const settled: APIResponse = await page.request.post(`/api/v1/bills/${original.id}/settle`, {
    headers,
    data: { version: original.version, request_key: `monthly-carryover-${original.id}` },
  });
  expect(settled.status()).toBe(200);
  const roster: AttendanceRoster = await readAttendanceRoster(page.request, missed.id);
  const notice: APIResponse = await page.request.post(
    `/api/v1/participants/${participantFor(missed, student.id).id}/advance-notice`,
    {
      headers,
      data: {
        version: roster.version,
        bill_version: parseBill(await settled.json()).version,
        carry_over: true,
      },
    },
  );
  expect(notice.status()).toBe(200);

  await prepareBillingMonth(page.request, billMonth, fixture);
  await openBillingMonth(page, billMonth);
  const bill: Bill = billsForStudent(await generateCharges(page, billMonth), student.id)[0];
  expect(bill).toMatchObject({
    total_minor: 26000,
    credited_minor: 6500,
    balance_minor: 19500,
    receipts: [],
  });
  expect(bill.charges).toHaveLength(4);
  const card: Locator = billCard(page, bill);
  await expect(card).toContainText('November');
  await expect(card).toContainText('195');
  // Exercise manual copy on LAN browsers without clipboard access.
  await page.evaluate((): void => {
    Object.defineProperty(navigator, 'clipboard', { value: undefined });
  });
  await card.getByRole('button', { name: 'Copy message', exact: true }).click();
  await expect(page.getByRole('textbox', { name: /message/i })).toHaveValue(/November.*195/s);
  expect(billsForStudent(await readBillingMonth(page.request, billMonth), student.id)).toEqual([
    bill,
  ]);

  const paid: Bill = await settleBill(page, bill);
  expect(paid).toMatchObject({
    total_minor: 26000,
    credited_minor: 6500,
    received_minor: 19500,
    balance_minor: 0,
  });
  expect(paid.receipts).toHaveLength(1);
  await expect(settledCard(page, paid)).toBeVisible();
  await expect(settledCard(page, paid).getByRole('button', { name: 'Copy message' })).toHaveCount(
    0,
  );
});

test('bills four included snapshotted lessons, records a partial receipt, and settles independently of attendance', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[0];
  const excludedStudent: PlanningStudent = fixture.students[1];
  const month: string = planningMonth(testInfo, PlanningScenario.BillingMonthly);
  const plan: MonthlyPlan = await prepareBillingMonth(
    page.request,
    month,
    fixture,
    excludedStudent.id,
  );
  const firstLesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  await updateFixtureFee(page.request, fixture, 9900);
  await openBillingMonth(page, month);
  const generated: BillingMonth = await generateCharges(page, month);
  const bills: readonly Bill[] = billsForStudent(generated, student.id);
  expect(bills).toHaveLength(1);
  const bill: Bill = bills[0];
  expect(bill).toMatchObject({
    billing_frequency: BillingFrequency.Monthly,
    total_minor: 26000,
    received_minor: 0,
    balance_minor: 26000,
    receipts: [],
  });
  expect(bill.charges).toHaveLength(4);
  expect(bill.charges.every((charge: BillingCharge): boolean => charge.amount_minor === 6500)).toBe(
    true,
  );
  const excludedBills: readonly Bill[] = billsForStudent(generated, excludedStudent.id);
  expect(excludedBills).toHaveLength(3);
  expect(
    excludedBills.flatMap((entry: Bill): readonly BillingCharge[] => entry.charges),
  ).not.toEqual(expect.arrayContaining([expect.objectContaining({ lesson_id: firstLesson.id })]));
  const regenerated: BillingMonth = await generateCharges(page, month);
  expect(billsForStudent(regenerated, student.id)).toEqual(bills);
  expect(billsForStudent(regenerated, excludedStudent.id)).toEqual(excludedBills);
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, excludedStudent.id),
  ).toMatchObject({ recurring_slot_ids: [fixture.slot.id] });

  const card: Locator = billCard(page, bill);
  await expect(card).toContainText('S$260 to pay');
  await expect(markPaidButton(page, bill)).toBeEnabled();
  await card.getByRole('button', { name: 'Advanced', exact: true }).click();
  await card.getByRole('button', { name: 'Record partial payment', exact: true }).click();
  await page.getByLabel('Amount received (SGD)', { exact: true }).fill('100');
  await page.getByRole('checkbox', { name: 'Choose charge allocations', exact: true }).check();
  await page.locator(`#allocation-${bill.charges[0].id}`).fill('65');
  await page.locator(`#allocation-${bill.charges[1].id}`).fill('35');
  for (const charge of bill.charges.slice(2)) {
    await page.locator(`#allocation-${charge.id}`).fill('0');
  }
  const partialPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/bills/${bill.id}/receipts` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save receipt', exact: true }).click();
  const partialResponse: Response = await partialPromise;
  expect(partialResponse.status()).toBe(200);
  const partialPayload: unknown = await partialResponse.json();
  const partial: Bill = parseBill(partialPayload);
  expect(partial).toMatchObject({
    total_minor: 26000,
    received_minor: 10000,
    balance_minor: 16000,
  });
  expect(partial.receipts).toHaveLength(1);
  expect(partial.receipts[0].allocations).toEqual(
    expect.arrayContaining([
      { charge_id: bill.charges[0].id, amount_minor: 6500 },
      { charge_id: bill.charges[1].id, amount_minor: 3500 },
    ]),
  );
  await expect(markPaidButton(page, bill)).toBeEnabled();
  await expect(card).toContainText('S$160 to pay');
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('billing-partial-receipt.png'),
    fullPage: true,
  });

  const paid: Bill = await settleBill(page, partial);
  expect(paid).toMatchObject({ total_minor: 26000, received_minor: 26000, balance_minor: 0 });
  expect(paid.receipts).toHaveLength(2);
  expect(
    paid.receipts.map((receipt: BillingReceipt): number => receipt.amount_minor).sort(),
  ).toEqual([10000, 16000]);
  await expect(settledCard(page, paid)).toBeVisible();
  const beforeAttendance: AttendanceRoster = await readAttendanceRoster(
    page.request,
    firstLesson.id,
  );
  const participant: AttendanceParticipant = attendanceFor(beforeAttendance, student.id);
  expect(participant.attendance_status).toBe(AttendanceStatus.Unmarked);
  await openAttendanceLesson(page, month, firstLesson.id);
  await page
    .getByLabel(`Attendance for ${student.name}`, { exact: true })
    .selectOption(AttendanceStatus.Absent);
  const afterAttendance: AttendanceRoster = await saveAttendance(page, participant.id);
  expect(attendanceFor(afterAttendance, student.id).attendance_status).toBe(
    AttendanceStatus.Absent,
  );
  expect(billsForStudent(await readBillingMonth(page.request, month), student.id)).toEqual([paid]);
  await page.reload();
  await openBillingMonth(page, month);
  await expect(settledCard(page, paid)).toBeVisible();
  await expectNoHorizontalOverflow(page);
});

test('honors a booking override and settles only the selected after-lesson balance', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const monthlyStudent: PlanningStudent = fixture.students[0];
  const afterLessonStudent: PlanningStudent = fixture.students[1];
  const month: string = planningMonth(testInfo, PlanningScenario.BillingAfterLesson);
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const firstLesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  const participantId: string = participantFor(firstLesson, monthlyStudent.id).id;
  await openBillingMonth(page, month);
  await page.getByRole('button', { name: 'Booking details', exact: true }).click();
  const booking: Locator = page.locator(`[data-participant-id="${participantId}"]`);
  await booking.getByRole('button', { name: 'Edit booking billing', exact: true }).click();
  await booking.getByRole('combobox').selectOption(BillingFrequency.AfterLesson);
  const overridePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/participants/${participantId}/billing` &&
      response.request().method() === 'PUT',
  );
  await booking.getByRole('button', { name: 'Save billing preference', exact: true }).click();
  expect((await overridePromise).status()).toBe(200);
  const generated: BillingMonth = await generateCharges(page, month);
  const overriddenBills: readonly Bill[] = billsForStudent(generated, monthlyStudent.id);
  expect(overriddenBills).toHaveLength(2);
  expect(overriddenBills).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ billing_frequency: BillingFrequency.Monthly, total_minor: 19500 }),
      expect.objectContaining({
        billing_frequency: BillingFrequency.AfterLesson,
        total_minor: 6500,
      }),
    ]),
  );
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, monthlyStudent.id),
  ).toMatchObject({
    billing_frequency: BillingFrequency.Monthly,
    recurring_slot_ids: [fixture.slot.id],
  });
  const lessonBills: readonly Bill[] = billsForStudent(generated, afterLessonStudent.id);
  expect(lessonBills).toHaveLength(4);
  for (const bill of lessonBills) {
    expect(bill).toMatchObject({
      billing_frequency: BillingFrequency.AfterLesson,
      total_minor: 6500,
      balance_minor: 6500,
      received_minor: 0,
    });
    expect(bill.charges).toHaveLength(1);
  }
  const paid: Bill = await settleBill(page, lessonBills[0]);
  expect(paid).toMatchObject({ total_minor: 6500, received_minor: 6500, balance_minor: 0 });
  const saved: readonly Bill[] = billsForStudent(
    await readBillingMonth(page.request, month),
    afterLessonStudent.id,
  );
  expect(saved.filter((bill: Bill): boolean => bill.balance_minor === 0)).toEqual([paid]);
  expect(saved.filter((bill: Bill): boolean => bill.balance_minor === 6500)).toHaveLength(3);
  for (const unpaid of lessonBills.slice(1)) {
    await expect(markPaidButton(page, unpaid)).toBeEnabled();
  }
  expect(
    attendanceFor(
      await readAttendanceRoster(page.request, paid.charges[0].lesson_id),
      afterLessonStudent.id,
    ).attendance_status,
  ).toBe(AttendanceStatus.Unmarked);
  await expectNoHorizontalOverflow(page);
  await page.screenshot({ path: testInfo.outputPath('billing-after-lesson.png'), fullPage: true });
});

test('retries a committed settlement after a lost response without recording another payment', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[0];
  const month: string = planningMonth(testInfo, PlanningScenario.BillingRetry);
  await prepareBillingMonth(page.request, month, fixture);
  await openBillingMonth(page, month);
  const generated: BillingMonth = await generateCharges(page, month);
  const bill: Bill = billsForStudent(generated, student.id)[0];
  const settlementUrl: string = `**/api/v1/bills/${bill.id}/settle`;
  let committedRequest: string | null = null;
  await page.route(
    settlementUrl,
    async (route: Route): Promise<void> => {
      committedRequest = route.request().postData();
      const response: APIResponse = await route.fetch();
      expect(response.status()).toBe(200);
      await route.abort('failed');
    },
    { times: 1 },
  );
  await markPaidButton(page, bill).click();
  await expect(page.getByRole('alert')).toBeVisible();
  const committed: Bill = billsForStudent(
    await readBillingMonth(page.request, month),
    student.id,
  )[0];
  expect(committed).toMatchObject({ received_minor: 26000, balance_minor: 0 });
  expect(committed.receipts).toHaveLength(1);
  await expect(page.getByRole('button', { name: 'Calendar', exact: true })).toBeDisabled();
  await expect(page.getByLabel('Month', { exact: true })).toBeDisabled();
  await page.reload();
  await openMoreDestination(page, 'Billing');
  await expect(page.getByLabel('Month', { exact: true })).toHaveValue(month);
  await expect(page.getByLabel('Month', { exact: true })).toBeDisabled();
  const retryPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/bills/${bill.id}/settle` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Retry payment', exact: true }).click();
  const retry: Response = await retryPromise;
  expect(retry.status()).toBe(200);
  expect(retry.request().postData()).toBe(committedRequest);
  const retriedPayload: unknown = await retry.json();
  expect(parseBill(retriedPayload)).toEqual(committed);
  expect(billsForStudent(await readBillingMonth(page.request, month), student.id)).toEqual([
    committed,
  ]);
  await expect(settledCard(page, committed)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Calendar', exact: true })).toBeEnabled();
  await expect(page.getByLabel('Month', { exact: true })).toBeEnabled();
  await expectNoHorizontalOverflow(page);
});
