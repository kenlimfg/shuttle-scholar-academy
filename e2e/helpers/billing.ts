import { openMoreDestination } from './navigation.js';
import {
  expect,
  type APIRequestContext,
  type APIResponse,
  type Page,
  type Response,
} from '@playwright/test';

import { sessionCsrfToken } from './catalog.js';
import {
  BillingFrequency,
  lessonsForSlot,
  parseMonthlyPlan,
  type MonthlyPlan,
  type PlannedLesson,
  type PlannedParticipant,
  type PlanningFixture,
} from './planning.js';

export interface BillingCharge extends Readonly<Record<string, unknown>> {
  readonly id: string;
  readonly participant_id: string;
  readonly lesson_id: string;
  readonly amount_minor: number;
  readonly received_minor: number;
  readonly balance_minor: number;
}

export interface BillingReceipt extends Readonly<Record<string, unknown>> {
  readonly id: string;
  readonly request_key: string;
  readonly amount_minor: number;
  readonly allocations: readonly BillingAllocation[];
}

export interface BillingAllocation {
  readonly charge_id: string;
  readonly amount_minor: number;
}

export interface Bill extends Readonly<Record<string, unknown>> {
  readonly id: string;
  readonly student_id: string;
  readonly billing_frequency: BillingFrequency;
  readonly version: number;
  readonly total_minor: number;
  readonly received_minor: number;
  readonly balance_minor: number;
  readonly charges: readonly BillingCharge[];
  readonly receipts: readonly BillingReceipt[];
}

export interface BillingMonth extends Readonly<Record<string, unknown>> {
  readonly month: string;
  readonly bills: readonly Bill[];
}

interface ExcludedSelection {
  readonly lesson_id: string;
  readonly student_id: string;
  readonly included: false;
}

function objectValue(value: unknown): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new Error('Expected a billing response object.');
  }
  return value as Record<string, unknown>;
}

function stringField(value: Record<string, unknown>, field: string): string {
  const result: unknown = value[field];
  if (typeof result !== 'string' || result.length === 0) {
    throw new Error(`Expected a nonempty billing ${field}.`);
  }
  return result;
}

function integerField(value: Record<string, unknown>, field: string): number {
  const result: unknown = value[field];
  if (typeof result !== 'number' || !Number.isSafeInteger(result) || result < 0) {
    throw new Error(`Expected a nonnegative integer billing ${field}.`);
  }
  return result;
}

function arrayField(value: Record<string, unknown>, field: string): readonly unknown[] {
  const result: unknown = value[field];
  if (!Array.isArray(result)) throw new Error(`Expected a billing ${field} array.`);
  return result;
}

function parseCharge(value: unknown): BillingCharge {
  const record: Record<string, unknown> = objectValue(value);
  return {
    ...record,
    id: stringField(record, 'id'),
    participant_id: stringField(record, 'participant_id'),
    lesson_id: stringField(record, 'lesson_id'),
    amount_minor: integerField(record, 'amount_minor'),
    received_minor: integerField(record, 'received_minor'),
    balance_minor: integerField(record, 'balance_minor'),
  };
}

function parseReceipt(value: unknown): BillingReceipt {
  const record: Record<string, unknown> = objectValue(value);
  return {
    ...record,
    id: stringField(record, 'id'),
    request_key: stringField(record, 'request_key'),
    amount_minor: integerField(record, 'amount_minor'),
    allocations: arrayField(record, 'allocations').map((value: unknown): BillingAllocation => {
      const allocation: Record<string, unknown> = objectValue(value);
      return {
        charge_id: stringField(allocation, 'charge_id'),
        amount_minor: integerField(allocation, 'amount_minor'),
      };
    }),
  };
}

export function parseBill(value: unknown): Bill {
  const record: Record<string, unknown> = objectValue(value);
  const frequency: string = stringField(record, 'billing_frequency');
  if (frequency !== BillingFrequency.Monthly && frequency !== BillingFrequency.AfterLesson) {
    throw new Error('Expected a supported bill frequency.');
  }
  return {
    ...record,
    id: stringField(record, 'id'),
    student_id: stringField(record, 'student_id'),
    billing_frequency: frequency,
    version: integerField(record, 'version'),
    total_minor: integerField(record, 'total_minor'),
    received_minor: integerField(record, 'received_minor'),
    balance_minor: integerField(record, 'balance_minor'),
    charges: arrayField(record, 'charges').map(parseCharge),
    receipts: arrayField(record, 'receipts').map(parseReceipt),
  };
}

export function parseBillingMonth(value: unknown): BillingMonth {
  const record: Record<string, unknown> = objectValue(value);
  return {
    ...record,
    month: stringField(record, 'month'),
    bills: arrayField(record, 'bills').map(parseBill),
  };
}

export function billsForStudent(month: BillingMonth, studentId: string): readonly Bill[] {
  return month.bills.filter((bill: Bill): boolean => bill.student_id === studentId);
}

export async function readBillingMonth(
  request: APIRequestContext,
  month: string,
): Promise<BillingMonth> {
  const response: APIResponse = await request.get(`/api/v1/billing?month=${month}`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseBillingMonth(payload);
}

export async function openBillingMonth(page: Page, month: string): Promise<void> {
  await openMoreDestination(page, 'Billing');
  await expect(page.getByRole('heading', { name: 'Billing', exact: true })).toBeVisible();
  await expect(page.getByLabel('Month', { exact: true })).toBeEnabled();
  const responsePromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === '/api/v1/billing' && url.searchParams.get('month') === month;
  });
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  expect((await responsePromise).status()).toBe(200);
  await expect(page.getByRole('button', { name: 'Generate charges', exact: true })).toBeEnabled();
}

export async function generateCharges(page: Page, month: string): Promise<BillingMonth> {
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/billing/${month}/generate` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Generate charges', exact: true }).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseBillingMonth(payload);
}

export async function prepareBillingMonth(
  request: APIRequestContext,
  month: string,
  fixture: PlanningFixture,
  excludedStudentId?: string,
): Promise<MonthlyPlan> {
  const csrfToken: string = await sessionCsrfToken(request);
  const headers: Record<string, string> = { 'X-CSRF-Token': csrfToken };
  const generated: APIResponse = await request.post(`/api/v1/monthly-plans/${month}/generate`, {
    headers,
    data: { version: null },
  });
  expect(generated.status()).toBe(200);
  const generatedPayload: unknown = await generated.json();
  let draft: MonthlyPlan = parseMonthlyPlan(generatedPayload);
  const lessons: readonly PlannedLesson[] = lessonsForSlot(draft, fixture.slot.id);
  expect(lessons.length).toBeGreaterThanOrEqual(4);
  if (lessons.length > 4) {
    const closed: APIResponse = await request.put(`/api/v1/monthly-plans/${month}/closures`, {
      headers,
      data: {
        version: draft.version,
        start_date: lessons[4].local_date,
        end_date: lessons[4].local_date,
        recurring_slot_id: fixture.slot.id,
        closed: true,
      },
    });
    expect(closed.status()).toBe(200);
    const closedPayload: unknown = await closed.json();
    draft = parseMonthlyPlan(closedPayload);
  }
  const exclusions: ExcludedSelection[] = draft.lessons
    .filter((lesson: PlannedLesson): boolean => lesson.recurring_slot_id !== fixture.slot.id)
    .flatMap((lesson: PlannedLesson): ExcludedSelection[] =>
      lesson.participants.map((participant: PlannedParticipant): ExcludedSelection => ({
        lesson_id: lesson.id,
        student_id: participant.student_id,
        included: false,
      })),
    );
  if (excludedStudentId !== undefined) {
    exclusions.push({ lesson_id: lessons[0].id, student_id: excludedStudentId, included: false });
  }
  if (exclusions.length > 0) {
    const selected: APIResponse = await request.put(`/api/v1/monthly-plans/${month}/selections`, {
      headers,
      data: {
        version: draft.version,
        selections: exclusions,
      },
    });
    expect(selected.status()).toBe(200);
    const selectedPayload: unknown = await selected.json();
    draft = parseMonthlyPlan(selectedPayload);
  }
  for (const student of fixture.students) {
    const reply: APIResponse = await request.put(`/api/v1/monthly-plans/${month}/replies`, {
      headers,
      data: {
        version: draft.version,
        recurring_slot_id: fixture.slot.id,
        student_id: student.id,
        confirmed: true,
      },
    });
    expect(reply.status()).toBe(200);
    draft = parseMonthlyPlan(await reply.json());
  }
  const confirmed: APIResponse = await request.post(`/api/v1/monthly-plans/${month}/confirm`, {
    headers,
    data: { version: draft.version },
  });
  expect(confirmed.status()).toBe(200);
  const confirmedPayload: unknown = await confirmed.json();
  return parseMonthlyPlan(confirmedPayload);
}
