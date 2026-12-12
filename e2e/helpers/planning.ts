import {
  expect,
  type APIRequestContext,
  type APIResponse,
  type FullProject,
  type Page,
  type Response,
  type TestInfo,
} from '@playwright/test';

import {
  CatalogCollection,
  parseCatalogRecord,
  sessionCsrfToken,
  uniqueCatalogSuffix,
  type CatalogRecord,
} from './catalog.js';
import { openMoreDestination } from './navigation.js';

export enum PlanningScenario {
  Lifecycle = 'lifecycle',
  Conflict = 'conflict',
  ResourcesLifecycle = 'resources-lifecycle',
  ResourcesConflict = 'resources-conflict',
  AttendanceLifecycle = 'attendance-lifecycle',
  AttendanceConflict = 'attendance-conflict',
  AttendanceMoves = 'attendance-moves',
  BillingMonthly = 'billing-monthly',
  BillingAfterLesson = 'billing-after-lesson',
  BillingRetry = 'billing-retry',
  CalendarJourney = 'calendar-journey',
}

export enum PlanStatus {
  Draft = 'draft',
  Confirmed = 'confirmed',
}

export enum PlanAction {
  Generate = 'generate',
  Selections = 'selections',
  Closures = 'closures',
  Confirm = 'confirm',
  Reopen = 'reopen',
}

export enum BillingFrequency {
  Monthly = 'monthly',
  AfterLesson = 'after_lesson',
}

interface ClassTypeInput {
  readonly name: string;
  readonly description: string;
  readonly fee_amount_minor: number;
  readonly fee_unit: 'lesson';
  readonly fee_scope: 'student';
  readonly players_per_court: number;
  readonly players_per_coach: number;
  readonly is_active: boolean;
}

interface RecurringSlotInput {
  readonly name: string;
  readonly class_type_id: string;
  readonly venue_id: null;
  readonly weekday: number;
  readonly start_time: string;
  readonly duration_minutes: number;
  readonly notes: string;
  readonly is_active: boolean;
}

interface StudentInput {
  readonly name: string;
  readonly billing_frequency: BillingFrequency;
  readonly recurring_slot_ids: readonly string[];
}

export interface PlanningStudent {
  readonly id: string;
  readonly name: string;
  readonly billing_frequency: BillingFrequency;
}

export interface PlanningFixture {
  readonly classType: CatalogRecord;
  readonly classTypeInput: ClassTypeInput;
  readonly slot: CatalogRecord;
  readonly slotName: string;
  readonly students: readonly [PlanningStudent, PlanningStudent];
}

export interface PlannedParticipant {
  readonly id: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly billing_frequency: BillingFrequency;
  readonly source_active: boolean;
  readonly included: boolean;
  readonly effective_included: boolean;
}

export interface PlannedLesson {
  readonly id: string;
  readonly title: string;
  readonly recurring_slot_id: string;
  readonly local_date: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly venue_name: string | null;
  readonly class_type_name: string;
  readonly fee_amount_minor: number | null;
  readonly source_active: boolean;
  readonly is_closed: boolean;
  readonly participant_count: number;
  readonly participants: readonly PlannedParticipant[];
}

export interface MonthlyPlan {
  readonly id: string;
  readonly month: string;
  readonly version: number;
  readonly status: PlanStatus;
  readonly business_timezone: string;
  readonly currency: string;
  readonly created_at: string;
  readonly updated_at: string;
  readonly lessons: readonly PlannedLesson[];
}

export interface PublishedLesson {
  readonly id: string;
  readonly title: string;
  readonly participant_count: number;
}

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function objectValue(value: unknown): Record<string, unknown> {
  if (!isJsonObject(value)) throw new Error('Expected a planning response object.');
  return value;
}

function stringField(value: Record<string, unknown>, field: string): string {
  const result: unknown = value[field];
  if (typeof result !== 'string' || result.length === 0) {
    throw new Error(`Expected a nonempty planning ${field}.`);
  }
  return result;
}

function booleanField(value: Record<string, unknown>, field: string): boolean {
  const result: unknown = value[field];
  if (typeof result !== 'boolean') throw new Error(`Expected a boolean planning ${field}.`);
  return result;
}

function integerField(value: Record<string, unknown>, field: string, minimum: number = 0): number {
  const result: unknown = value[field];
  if (typeof result !== 'number' || !Number.isSafeInteger(result) || result < minimum) {
    throw new Error(`Expected a valid integer planning ${field}.`);
  }
  return result;
}

function arrayField(value: Record<string, unknown>, field: string): readonly unknown[] {
  const result: unknown = value[field];
  if (!Array.isArray(result)) throw new Error(`Expected a planning ${field} array.`);
  return result;
}

function parseParticipant(value: unknown): PlannedParticipant {
  const record: Record<string, unknown> = objectValue(value);
  const frequency: string = stringField(record, 'billing_frequency');
  if (frequency !== BillingFrequency.Monthly && frequency !== BillingFrequency.AfterLesson) {
    throw new Error('Expected a supported participant billing frequency.');
  }
  return {
    id: stringField(record, 'id'),
    student_id: stringField(record, 'student_id'),
    student_name: stringField(record, 'student_name'),
    billing_frequency: frequency,
    source_active: booleanField(record, 'source_active'),
    included: booleanField(record, 'included'),
    effective_included: booleanField(record, 'effective_included'),
  };
}

function parseLesson(value: unknown): PlannedLesson {
  const record: Record<string, unknown> = objectValue(value);
  const venue: unknown = record['venue_name'];
  if (venue !== null && typeof venue !== 'string')
    throw new Error('Expected a nullable venue name.');
  return {
    id: stringField(record, 'id'),
    title: stringField(record, 'title'),
    recurring_slot_id: stringField(record, 'recurring_slot_id'),
    local_date: stringField(record, 'local_date'),
    starts_at: stringField(record, 'starts_at'),
    ends_at: stringField(record, 'ends_at'),
    venue_name: venue,
    class_type_name: stringField(record, 'class_type_name'),
    fee_amount_minor:
      record['fee_amount_minor'] === null ? null : integerField(record, 'fee_amount_minor'),
    source_active: booleanField(record, 'source_active'),
    is_closed: booleanField(record, 'is_closed'),
    participant_count: integerField(record, 'participant_count'),
    participants: arrayField(record, 'participants').map(parseParticipant),
  };
}

export function parseMonthlyPlan(value: unknown): MonthlyPlan {
  const record: Record<string, unknown> = objectValue(value);
  const status: string = stringField(record, 'status');
  if (status !== PlanStatus.Draft && status !== PlanStatus.Confirmed) {
    throw new Error('Expected draft or confirmed plan status.');
  }
  return {
    id: stringField(record, 'id'),
    month: stringField(record, 'month'),
    version: integerField(record, 'version', 1),
    status,
    business_timezone: stringField(record, 'business_timezone'),
    currency: stringField(record, 'currency'),
    created_at: stringField(record, 'created_at'),
    updated_at: stringField(record, 'updated_at'),
    lessons: arrayField(record, 'lessons').map(parseLesson),
  };
}

export function planningMonth(testInfo: TestInfo, scenario: PlanningScenario): string {
  const projectIndex: number = testInfo.config.projects.findIndex(
    (project: FullProject): boolean => project.name === testInfo.project.name,
  );
  if (projectIndex < 0) throw new Error('The browser project is not configured.');
  const attemptIndex: number =
    testInfo.retry + testInfo.repeatEachIndex * (testInfo.project.retries + 1);
  const year: number = 2030 + projectIndex + attemptIndex * testInfo.config.projects.length;
  const scenarioMonths: Record<PlanningScenario, string> = {
    [PlanningScenario.Lifecycle]: '11',
    [PlanningScenario.Conflict]: '12',
    [PlanningScenario.ResourcesLifecycle]: '09',
    [PlanningScenario.ResourcesConflict]: '10',
    [PlanningScenario.AttendanceLifecycle]: '07',
    [PlanningScenario.AttendanceConflict]: '08',
    [PlanningScenario.AttendanceMoves]: '05',
    [PlanningScenario.BillingMonthly]: '01',
    [PlanningScenario.BillingAfterLesson]: '02',
    [PlanningScenario.BillingRetry]: '03',
    [PlanningScenario.CalendarJourney]: '04',
  };
  const month: string = scenarioMonths[scenario];
  return `${year}-${month}`;
}

export function mondayDates(month: string): readonly string[] {
  const year: number = Number(month.slice(0, 4));
  const monthIndex: number = Number(month.slice(5, 7)) - 1;
  const dayCount: number = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
  const dates: string[] = [];
  for (let day: number = 1; day <= dayCount; day += 1) {
    const date: Date = new Date(Date.UTC(year, monthIndex, day));
    if (date.getUTCDay() === 1) dates.push(`${month}-${String(day).padStart(2, '0')}`);
  }
  return dates;
}

export function lastDateOfMonth(month: string): string {
  const year: number = Number(month.slice(0, 4));
  const monthNumber: number = Number(month.slice(5, 7));
  const day: number = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  return `${month}-${String(day).padStart(2, '0')}`;
}

export async function createFixtureRecord(
  request: APIRequestContext,
  csrfToken: string,
  collection: CatalogCollection,
  input: object,
): Promise<CatalogRecord> {
  const response: APIResponse = await request.post(`/api/v1/${collection}`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: input,
  });
  expect(response.status()).toBe(201);
  const payload: unknown = await response.json();
  return parseCatalogRecord(payload);
}

export async function createPlanningFixture(
  request: APIRequestContext,
  testInfo: TestInfo,
): Promise<PlanningFixture> {
  const suffix: string = uniqueCatalogSuffix(testInfo);
  const csrfToken: string = await sessionCsrfToken(request);
  const classTypeInput: ClassTypeInput = {
    name: `Planning group ${suffix}`,
    description: 'Fictional planning fixture',
    fee_amount_minor: 6500,
    fee_unit: 'lesson',
    fee_scope: 'student',
    players_per_court: 6,
    players_per_coach: 6,
    is_active: true,
  };
  const classType: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.ClassTypes,
    classTypeInput,
  );
  const slotInput: RecurringSlotInput = {
    name: `Planning Monday ${suffix}`,
    class_type_id: classType.id,
    venue_id: null,
    weekday: 1,
    start_time: '19:00',
    duration_minutes: 60,
    notes: 'Fictional recurring class',
    is_active: true,
  };
  const slot: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.RecurringSlots,
    slotInput,
  );
  const monthlyInput: StudentInput = {
    name: `Planning monthly ${suffix}`,
    billing_frequency: BillingFrequency.Monthly,
    recurring_slot_ids: [slot.id],
  };
  const afterLessonInput: StudentInput = {
    name: `Planning after lesson ${suffix}`,
    billing_frequency: BillingFrequency.AfterLesson,
    recurring_slot_ids: [slot.id],
  };
  const monthly: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Students,
    monthlyInput,
  );
  const afterLesson: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Students,
    afterLessonInput,
  );
  return {
    classType,
    classTypeInput,
    slot,
    slotName: slotInput.name,
    students: [
      {
        id: monthly.id,
        name: monthlyInput.name,
        billing_frequency: monthlyInput.billing_frequency,
      },
      {
        id: afterLesson.id,
        name: afterLessonInput.name,
        billing_frequency: afterLessonInput.billing_frequency,
      },
    ],
  };
}

export async function openPlanningMonth(page: Page, month: string): Promise<void> {
  await openMoreDestination(page, 'Monthly planning');
  await expect(page.getByRole('heading', { name: 'Monthly planning', exact: true })).toBeVisible();
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/monthly-plans/${month}` &&
      response.request().method() === 'GET',
  );
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  const response: Response = await responsePromise;
  expect([200, 404]).toContain(response.status());
}

export async function performPlanAction(
  page: Page,
  month: string,
  action: PlanAction,
  perform: () => Promise<void>,
): Promise<MonthlyPlan> {
  const method: string =
    action === PlanAction.Generate || action === PlanAction.Confirm || action === PlanAction.Reopen
      ? 'POST'
      : 'PUT';
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/monthly-plans/${month}/${action}` &&
      response.request().method() === method,
  );
  await perform();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseMonthlyPlan(payload);
}

export async function readMonthlyPlan(
  request: APIRequestContext,
  month: string,
): Promise<MonthlyPlan> {
  const response: APIResponse = await request.get(`/api/v1/monthly-plans/${month}`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseMonthlyPlan(payload);
}

export function lessonsForSlot(plan: MonthlyPlan, slotId: string): readonly PlannedLesson[] {
  return plan.lessons.filter(
    (lesson: PlannedLesson): boolean => lesson.recurring_slot_id === slotId,
  );
}

export function lessonById(plan: MonthlyPlan, lessonId: string): PlannedLesson {
  const lesson: PlannedLesson | undefined = plan.lessons.find(
    (candidate: PlannedLesson): boolean => candidate.id === lessonId,
  );
  if (lesson === undefined) throw new Error('The expected dated lesson is missing from the plan.');
  return lesson;
}

export function participantFor(lesson: PlannedLesson, studentId: string): PlannedParticipant {
  const participant: PlannedParticipant | undefined = lesson.participants.find(
    (candidate: PlannedParticipant): boolean => candidate.student_id === studentId,
  );
  if (participant === undefined)
    throw new Error('The expected student is missing from the lesson.');
  return participant;
}

export async function updateFixtureFee(
  request: APIRequestContext,
  fixture: PlanningFixture,
  amountMinor: number,
): Promise<void> {
  const csrfToken: string = await sessionCsrfToken(request);
  const response: APIResponse = await request.put(`/api/v1/class-types/${fixture.classType.id}`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: {
      ...fixture.classTypeInput,
      fee_amount_minor: amountMinor,
      version: fixture.classType.version,
    },
  });
  expect(response.status()).toBe(200);
}

export async function readPublishedLessons(
  request: APIRequestContext,
): Promise<readonly PublishedLesson[]> {
  const response: APIResponse = await request.get('/api/v1/lessons');
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  const listing: Record<string, unknown> = objectValue(payload);
  expect(listing['data_mode']).toBe('sample');
  expect(listing['business_timezone']).toBe('Asia/Singapore');
  return arrayField(listing, 'lessons').map((value: unknown): PublishedLesson => {
    const lesson: Record<string, unknown> = objectValue(value);
    return {
      id: stringField(lesson, 'id'),
      title: stringField(lesson, 'title'),
      participant_count: integerField(lesson, 'participant_count'),
    };
  });
}
