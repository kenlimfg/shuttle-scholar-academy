import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type Page,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import {
  attendanceFor,
  readAttendanceRoster,
  type AttendanceRoster,
} from './helpers/attendance.js';
import {
  billsForStudent,
  openBillingMonth,
  prepareBillingMonth,
  readBillingMonth,
  type Bill,
} from './helpers/billing.js';
import { sessionCsrfToken } from './helpers/catalog.js';
import {
  createPlanningFixture,
  lessonsForSlot,
  participantFor,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
  type PlanningStudent,
} from './helpers/planning.js';
import {
  DecisionAction,
  EntitlementStatus,
  approveAbsence,
  chooseDestinationMonth,
  decisionCard,
  generateBilling,
  openReconciliation,
  reconciliationMonth,
  recordAbsence,
  reverseDecision,
  saveDecision,
  type Entitlement,
} from './helpers/reconciliation.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
}

test('uses one paid absence for a makeup, reverses it, then carries its credit to a later bill', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(120_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[0];
  const sourceMonth: string = reconciliationMonth(testInfo, '01');
  const targetMonth: string = reconciliationMonth(testInfo, '02');
  const sourcePlan: MonthlyPlan = await prepareBillingMonth(page.request, sourceMonth, fixture);
  const targetPlan: MonthlyPlan = await prepareBillingMonth(
    page.request,
    targetMonth,
    fixture,
    student.id,
  );
  const source: PlannedLesson = lessonsForSlot(sourcePlan, fixture.slot.id)[0];
  const target: PlannedLesson = lessonsForSlot(targetPlan, fixture.slot.id)[0];
  const participantId: string = participantFor(source, student.id).id;
  const sourceBill: Bill = billsForStudent(
    await generateBilling(page.request, sourceMonth),
    student.id,
  )[0];
  const csrfToken: string = await sessionCsrfToken(page.request);
  const paid: APIResponse = await page.request.post(`/api/v1/bills/${sourceBill.id}/settle`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: { version: sourceBill.version, request_key: `reconciliation-${sourceBill.id}` },
  });
  expect(paid.status()).toBe(200);
  await recordAbsence(page.request, source.id, student.id);
  await openReconciliation(page, sourceMonth);
  const approved: Entitlement = await approveAbsence(page, participantId, true);
  expect(approved).toMatchObject({ status: EntitlementStatus.Available, amount_minor: 6500 });
  await decisionCard(page, approved)
    .getByRole('button', { name: 'Use for makeup', exact: true })
    .click();
  await chooseDestinationMonth(page, targetMonth, DecisionAction.Makeup);
  await page.getByLabel('Makeup lesson', { exact: true }).selectOption(target.id);
  const makeup: Entitlement = await saveDecision(
    page,
    `/api/v1/reconciliation/${approved.id}/makeup`,
    'Makeup in next month',
  );
  expect(makeup.status).toBe(EntitlementStatus.Makeup);
  const roster: AttendanceRoster = await readAttendanceRoster(page.request, target.id);
  expect(attendanceFor(roster, student.id)).toMatchObject({
    root_participant_id: participantId,
    operational_added: true,
  });
  const laterBill: Bill = billsForStudent(
    await generateBilling(page.request, targetMonth),
    student.id,
  )[0];
  expect(laterBill.total_minor).toBe(19500);
  const doubleUse: APIResponse = await page.request.post(
    `/api/v1/reconciliation/${makeup.id}/apply-credit`,
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: {
        version: makeup.version,
        target_bill_id: laterBill.id,
        bill_version: laterBill.version,
        note: 'Must not consume twice',
      },
    },
  );
  expect(doubleUse.status()).toBe(409);
  await expect(
    decisionCard(page, makeup).getByRole('button', { name: 'Apply later credit', exact: true }),
  ).toHaveCount(0);
  await expectNoHorizontalOverflow(page);
  const reversed: Entitlement = await reverseDecision(page, makeup);
  expect(reversed.status).toBe(EntitlementStatus.Reversed);
  expect(
    attendanceFor(await readAttendanceRoster(page.request, target.id), student.id),
  ).toMatchObject({ effective_included: false });
  const reapproved: Entitlement = await approveAbsence(page, participantId, true);
  expect(reapproved.id).toBe(approved.id);
  await decisionCard(page, reapproved)
    .getByRole('button', { name: 'Apply later credit', exact: true })
    .click();
  await chooseDestinationMonth(page, targetMonth, DecisionAction.ApplyCredit);
  await page.getByLabel('Later bill', { exact: true }).selectOption(laterBill.id);
  const credited: Entitlement = await saveDecision(
    page,
    `/api/v1/reconciliation/${approved.id}/apply-credit`,
    'Carry paid absence into February',
  );
  expect(credited).toMatchObject({
    status: EntitlementStatus.CreditApplied,
    target_bill_id: laterBill.id,
  });
  const adjusted: Bill = billsForStudent(
    await readBillingMonth(page.request, targetMonth),
    student.id,
  )[0];
  expect(adjusted).toMatchObject({
    total_minor: 19500,
    received_minor: 0,
    credited_minor: 6500,
    balance_minor: 13000,
    receipts: [],
  });
  await openBillingMonth(page, targetMonth);
  const adjustedCard: Locator = page.locator(`[data-bill-id="${laterBill.id}"]`);
  await expect(adjustedCard).toContainText('S$130 to pay');
  await adjustedCard.getByRole('button', { name: 'Advanced', exact: true }).click();
  await expect(adjustedCard).toContainText('Credit applied SGD 65.00');
  await openReconciliation(page, sourceMonth);
  await decisionCard(page, credited).locator('summary').click();
  await expect(decisionCard(page, credited)).toContainText('Carry paid absence into February');
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('reconciliation-carried-credit.png'),
    fullPage: true,
  });
  await reverseDecision(page, credited);
  expect(
    billsForStudent(await readBillingMonth(page.request, targetMonth), student.id)[0],
  ).toMatchObject({ credited_minor: 0, balance_minor: 19500, receipts: [] });
});

test('retains a stale cancellation draft, cancels an unpaid charge, and restores it on reversal', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[1];
  const month: string = reconciliationMonth(testInfo, '03');
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const source: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  const participantId: string = participantFor(source, student.id).id;
  const bills: readonly Bill[] = billsForStudent(
    await generateBilling(page.request, month),
    student.id,
  );
  const bill: Bill | undefined = bills.find(
    (entry: Bill): boolean => entry.charges[0].participant_id === participantId,
  );
  if (!bill) throw new Error('Expected the original after-lesson bill.');
  await recordAbsence(page.request, source.id, student.id);
  await openReconciliation(page, month);
  const candidate: Locator = page.locator(`[data-candidate-id="${participantId}"]`);
  await candidate.getByRole('button', { name: 'Cancel unpaid lesson', exact: true }).click();
  await page.getByLabel('Decision note', { exact: true }).fill('Owner cancellation draft');
  await expect(page.getByRole('button', { name: 'More tools', exact: true })).toBeDisabled();
  await recordAbsence(page.request, source.id, student.id, 'Another device added detail');
  const stalePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/participants/${participantId}/reconciliation` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save decision', exact: true }).click();
  expect((await stalePromise).status()).toBe(409);
  await expect(page.getByLabel('Decision note', { exact: true })).toHaveValue(
    'Owner cancellation draft',
  );
  await expect(page.getByRole('button', { name: 'Save decision', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Discard and reload', exact: true }).click();
  const cancelled: Entitlement = await approveAbsence(page, participantId, false);
  expect(cancelled).toMatchObject({
    status: EntitlementStatus.CancelledUnpaid,
    amount_minor: 0,
    waived_minor: 6500,
  });
  const cancelledBill: Bill = billsForStudent(
    await readBillingMonth(page.request, month),
    student.id,
  ).find((entry: Bill): boolean => entry.id === bill.id)!;
  expect(cancelledBill).toMatchObject({
    total_minor: 6500,
    received_minor: 0,
    waived_minor: 6500,
    balance_minor: 0,
    receipts: [],
  });
  await openBillingMonth(page, month);
  const card: Locator = page.locator(`[data-bill-id="${bill.id}"]`);
  await expect(card).toContainText('Settled with adjustments');
  await expect(card.getByRole('button', { name: 'Mark paid', exact: true })).toHaveCount(0);
  await openReconciliation(page, month);
  await reverseDecision(page, cancelled);
  expect(
    billsForStudent(await readBillingMonth(page.request, month), student.id).find(
      (entry: Bill): boolean => entry.id === bill.id,
    ),
  ).toMatchObject({ waived_minor: 0, balance_minor: 6500, received_minor: 0 });
  await expectNoHorizontalOverflow(page);
});
