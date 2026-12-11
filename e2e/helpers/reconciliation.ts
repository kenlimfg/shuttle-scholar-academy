import {
  expect,
  type APIRequestContext,
  type APIResponse,
  type FullProject,
  type Locator,
  type Page,
  type Response,
  type TestInfo,
} from '@playwright/test';

import {
  AttendanceStatus,
  attendanceFor,
  readAttendanceRoster,
  type AttendanceRoster,
} from './attendance.js';
import { parseBillingMonth, type BillingMonth } from './billing.js';
import { sessionCsrfToken } from './catalog.js';
import { openMoreDestination } from './navigation.js';

export enum EntitlementStatus {
  Available = 'available',
  Makeup = 'makeup',
  CreditApplied = 'credit_applied',
  CancelledUnpaid = 'cancelled_unpaid',
  Reversed = 'reversed',
}

export enum DecisionAction {
  Makeup = 'makeup',
  ApplyCredit = 'apply-credit',
  Reverse = 'reverse',
}

export interface Entitlement extends Readonly<Record<string, unknown>> {
  readonly id: string;
  readonly participant_id: string;
  readonly status: EntitlementStatus;
  readonly version: number;
  readonly amount_minor: number;
}

export function parseEntitlement(value: unknown): Entitlement {
  if (typeof value !== 'object' || value === null || Array.isArray(value))
    throw new Error('Expected an entitlement object.');
  const record: Record<string, unknown> = value as Record<string, unknown>;
  const id: unknown = record['id'];
  const participantId: unknown = record['participant_id'];
  const status: unknown = record['status'];
  const version: unknown = record['version'];
  const amount: unknown = record['amount_minor'];
  if (
    typeof id !== 'string' ||
    typeof participantId !== 'string' ||
    !Object.values(EntitlementStatus).includes(status as EntitlementStatus) ||
    typeof version !== 'number' ||
    !Number.isSafeInteger(version) ||
    version < 1 ||
    typeof amount !== 'number' ||
    !Number.isSafeInteger(amount) ||
    amount < 0
  ) {
    throw new Error('Expected a valid saved entitlement.');
  }
  return {
    ...record,
    id,
    participant_id: participantId,
    status: status as EntitlementStatus,
    version,
    amount_minor: amount,
  };
}

export function reconciliationMonth(testInfo: TestInfo, month: string): string {
  const projectIndex: number = testInfo.config.projects.findIndex(
    (project: FullProject): boolean => project.name === testInfo.project.name,
  );
  const attempt: number =
    testInfo.retry + testInfo.repeatEachIndex * (testInfo.project.retries + 1);
  return `${2039 + projectIndex + attempt * testInfo.config.projects.length}-${month}`;
}

export async function generateBilling(
  request: APIRequestContext,
  month: string,
): Promise<BillingMonth> {
  const response: APIResponse = await request.post(`/api/v1/billing/${month}/generate`, {
    headers: { 'X-CSRF-Token': await sessionCsrfToken(request) },
    data: { include_court_costs: false },
  });
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseBillingMonth(payload);
}

export async function recordAbsence(
  request: APIRequestContext,
  lessonId: string,
  studentId: string,
  note: string = 'Missed lesson',
): Promise<void> {
  const roster: AttendanceRoster = await readAttendanceRoster(request, lessonId);
  const response: APIResponse = await request.put(
    `/api/v1/participants/${attendanceFor(roster, studentId).id}/attendance`,
    {
      headers: { 'X-CSRF-Token': await sessionCsrfToken(request) },
      data: {
        version: roster.version,
        attendance_status: AttendanceStatus.Absent,
        attendance_note: note,
      },
    },
  );
  expect(response.status()).toBe(200);
}

export async function openReconciliation(page: Page, month: string): Promise<void> {
  await openMoreDestination(page, 'Missed lessons');
  await expect(page.getByLabel('Absence month', { exact: true })).toBeEnabled();
  const responsePromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === '/api/v1/reconciliation' && url.searchParams.get('month') === month;
  });
  await page.getByLabel('Absence month', { exact: true }).fill(month);
  await page.getByLabel('Absence month', { exact: true }).press('Tab');
  expect((await responsePromise).status()).toBe(200);
}

export function decisionCard(page: Page, entitlement: Entitlement): Locator {
  return page.locator(`[data-entitlement-id="${entitlement.id}"]`);
}

export async function saveDecision(page: Page, path: string, note: string): Promise<Entitlement> {
  await page.getByLabel('Decision note', { exact: true }).fill(note);
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === path && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save decision', exact: true }).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  await expect(page.getByLabel('Absence month', { exact: true })).toBeEnabled();
  return parseEntitlement(payload);
}

export async function approveAbsence(
  page: Page,
  participantId: string,
  paid: boolean,
): Promise<Entitlement> {
  await page
    .locator(`[data-candidate-id="${participantId}"]`)
    .getByRole('button', {
      name: paid ? 'Approve paid absence' : 'Cancel unpaid lesson',
      exact: true,
    })
    .click();
  return saveDecision(
    page,
    `/api/v1/participants/${participantId}/reconciliation`,
    paid ? 'Paid absence approved by owner' : 'Unpaid cancellation approved by owner',
  );
}

export async function reverseDecision(page: Page, entitlement: Entitlement): Promise<Entitlement> {
  await decisionCard(page, entitlement)
    .getByRole('button', { name: 'Reverse decision', exact: true })
    .click();
  return saveDecision(
    page,
    `/api/v1/reconciliation/${entitlement.id}/reverse`,
    'Correction agreed with student',
  );
}

export async function chooseDestinationMonth(
  page: Page,
  month: string,
  action: DecisionAction,
): Promise<void> {
  const path: string =
    action === DecisionAction.Makeup ? '/api/v1/attendance-lessons' : '/api/v1/billing';
  const responsePromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === path && url.searchParams.get('month') === month;
  });
  await page.getByLabel('Destination month', { exact: true }).fill(month);
  await page.getByLabel('Destination month', { exact: true }).press('Tab');
  expect((await responsePromise).status()).toBe(200);
}
