import { openMoreDestination } from './navigation.js';
import {
  expect,
  type APIRequestContext,
  type APIResponse,
  type Page,
  type Response,
  type TestInfo,
} from '@playwright/test';

import {
  CatalogCollection,
  sessionCsrfToken,
  uniqueCatalogSuffix,
  type CatalogRecord,
} from './catalog.js';
import {
  BillingFrequency,
  createFixtureRecord,
  createPlanningFixture,
  lessonsForSlot,
  parseMonthlyPlan,
  type MonthlyPlan,
  type PlanningFixture,
  type PlanningStudent,
} from './planning.js';

export interface AttendanceFixture extends PlanningFixture {
  readonly adHocStudent: PlanningStudent;
  readonly trialStudent: PlanningStudent;
}

export enum AttendanceStatus {
  Unmarked = 'unmarked',
  Present = 'present',
  Absent = 'absent',
}

export enum ParticipationKind {
  Regular = 'regular',
  AdHoc = 'ad_hoc',
  Trial = 'trial',
}

export enum BookingStatus {
  Booked = 'booked',
  Moved = 'moved',
}

export interface AttendanceParticipant extends Readonly<Record<string, unknown>> {
  readonly id: string;
  readonly student_id: string;
  readonly attendance_status: AttendanceStatus;
}

export interface AttendanceRoster extends Readonly<Record<string, unknown>> {
  readonly version: number;
  readonly participants: readonly AttendanceParticipant[];
}

interface FirstDateExclusion {
  readonly slotId: string;
  readonly studentId: string;
}

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function parseAttendanceRoster(value: unknown): AttendanceRoster {
  if (!isJsonObject(value)) throw new Error('Expected an attendance roster object.');
  const version: unknown = value['version'];
  if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 1) {
    throw new Error('Expected a positive attendance version.');
  }
  const participantValues: unknown = value['participants'];
  if (!Array.isArray(participantValues))
    throw new Error('Expected an attendance participants array.');
  const participants: readonly AttendanceParticipant[] = participantValues.map(
    (participant: unknown): AttendanceParticipant => {
      if (!isJsonObject(participant)) throw new Error('Expected an attendance participant object.');
      const id: unknown = participant['id'];
      const studentId: unknown = participant['student_id'];
      const attendanceStatus: unknown = participant['attendance_status'];
      if (typeof id !== 'string' || typeof studentId !== 'string') {
        throw new Error('Expected participant and student IDs.');
      }
      if (
        attendanceStatus !== AttendanceStatus.Unmarked &&
        attendanceStatus !== AttendanceStatus.Present &&
        attendanceStatus !== AttendanceStatus.Absent
      ) {
        throw new Error('Expected a supported attendance status.');
      }
      return { ...participant, id, student_id: studentId, attendance_status: attendanceStatus };
    },
  );
  return { ...value, version, participants };
}

export function attendanceFor(roster: AttendanceRoster, studentId: string): AttendanceParticipant {
  const participant: AttendanceParticipant | undefined = roster.participants.find(
    (candidate: AttendanceParticipant): boolean => candidate.student_id === studentId,
  );
  if (participant === undefined) throw new Error('The expected attendance participant is missing.');
  return participant;
}

export async function createAttendanceFixture(
  request: APIRequestContext,
  testInfo: TestInfo,
): Promise<AttendanceFixture> {
  const fixture: PlanningFixture = await createPlanningFixture(request, testInfo);
  const csrfToken: string = await sessionCsrfToken(request);
  const suffix: string = uniqueCatalogSuffix(testInfo);
  for (let index: number = 3; index <= 6; index += 1) {
    await createFixtureRecord(request, csrfToken, CatalogCollection.Students, {
      name: `Attendance regular ${index} ${suffix}`,
      recurring_slot_ids: [fixture.slot.id],
    });
  }
  const adHocName: string = `Attendance ad hoc ${suffix}`;
  const adHoc: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Students,
    {
      name: adHocName,
      billing_frequency: BillingFrequency.AfterLesson,
      recurring_slot_ids: [],
    },
  );
  const trialName: string = `Attendance trial ${suffix}`;
  const trial: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Students,
    {
      name: trialName,
      billing_frequency: BillingFrequency.Monthly,
      recurring_slot_ids: [],
    },
  );
  return {
    ...fixture,
    adHocStudent: {
      id: adHoc.id,
      name: adHocName,
      billing_frequency: BillingFrequency.AfterLesson,
    },
    trialStudent: {
      id: trial.id,
      name: trialName,
      billing_frequency: BillingFrequency.Monthly,
    },
  };
}

export async function prepareConfirmedMonth(
  request: APIRequestContext,
  month: string,
  exclusion?: FirstDateExclusion,
): Promise<MonthlyPlan> {
  const csrfToken: string = await sessionCsrfToken(request);
  const generated: APIResponse = await request.post(`/api/v1/monthly-plans/${month}/generate`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: { version: null },
  });
  expect(generated.status()).toBe(200);
  const generatedPayload: unknown = await generated.json();
  let draft: MonthlyPlan = parseMonthlyPlan(generatedPayload);
  if (exclusion !== undefined) {
    const selected: APIResponse = await request.put(`/api/v1/monthly-plans/${month}/selections`, {
      headers: { 'X-CSRF-Token': csrfToken },
      data: {
        version: draft.version,
        selections: [
          {
            lesson_id: lessonsForSlot(draft, exclusion.slotId)[0].id,
            student_id: exclusion.studentId,
            included: false,
          },
        ],
      },
    });
    expect(selected.status()).toBe(200);
    const selectedPayload: unknown = await selected.json();
    draft = parseMonthlyPlan(selectedPayload);
  }
  const confirmed: APIResponse = await request.post(`/api/v1/monthly-plans/${month}/confirm`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: { version: draft.version },
  });
  expect(confirmed.status()).toBe(200);
  const confirmedPayload: unknown = await confirmed.json();
  return parseMonthlyPlan(confirmedPayload);
}

export async function openAttendanceLesson(
  page: Page,
  month: string,
  lessonId: string,
): Promise<void> {
  await openMoreDestination(page, 'Attendance');
  await expect(page.getByLabel('Attendance month', { exact: true })).toBeEnabled();
  const listingPromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === '/api/v1/attendance-lessons' && url.searchParams.get('month') === month;
  });
  const initialRosterPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      /^\/api\/v1\/lessons\/[^/]+\/attendance$/.test(new URL(response.url()).pathname) &&
      response.request().method() === 'GET',
  );
  await page.getByLabel('Attendance month', { exact: true }).fill(month);
  await page.getByLabel('Attendance month', { exact: true }).press('Tab');
  expect((await listingPromise).status()).toBe(200);
  const initialResponse: Response = await initialRosterPromise;
  expect(initialResponse.status()).toBe(200);
  const initialPayload: unknown = await initialResponse.json();
  const initialRoster: AttendanceRoster = parseAttendanceRoster(initialPayload);
  const initialLesson: unknown = initialRoster['lesson'];
  if (!isJsonObject(initialLesson) || typeof initialLesson['id'] !== 'string') {
    throw new Error('Expected the initially loaded attendance lesson ID.');
  }
  await expect(page.getByRole('button', { name: 'Add participant', exact: true })).toBeEnabled();
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(initialLesson['id']);
  if (initialLesson['id'] === lessonId) return;
  const detailPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${lessonId}/attendance` &&
      response.request().method() === 'GET',
  );
  await page.getByLabel('Lesson', { exact: true }).selectOption(lessonId);
  expect((await detailPromise).status()).toBe(200);
  await expect(page.getByRole('button', { name: 'Add participant', exact: true })).toBeEnabled();
}

export async function readAttendanceRoster(
  request: APIRequestContext,
  lessonId: string,
): Promise<AttendanceRoster> {
  const response: APIResponse = await request.get(`/api/v1/lessons/${lessonId}/attendance`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseAttendanceRoster(payload);
}

export async function saveAttendance(page: Page, participantId: string): Promise<AttendanceRoster> {
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/participants/${participantId}/attendance` &&
      response.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: 'Save attendance', exact: true }).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseAttendanceRoster(payload);
}

export async function addLessonParticipant(
  page: Page,
  lessonId: string,
  student: PlanningStudent,
  kind: ParticipationKind,
  fee: string,
): Promise<AttendanceRoster> {
  await page.getByRole('button', { name: 'Add participant', exact: true }).click();
  await page.getByLabel('Student', { exact: true }).selectOption(student.id);
  await page.getByLabel('Participation type', { exact: true }).selectOption(kind);
  await page.getByLabel('Fee (SGD)', { exact: true }).fill(fee);
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${lessonId}/participants` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save participant', exact: true }).click();
  const response: Response = await responsePromise;
  expect([200, 201]).toContain(response.status());
  const payload: unknown = await response.json();
  return parseAttendanceRoster(payload);
}
