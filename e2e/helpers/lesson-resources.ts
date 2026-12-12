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
import { openMoreDestination } from './navigation.js';
import { createFixtureRecord } from './planning.js';

export enum ResourceKind {
  Court = 'court',
  Coach = 'coach',
}

export enum AssignmentStatus {
  Proposed = 'proposed',
  Confirmed = 'confirmed',
}

export enum ResourceRateUnit {
  Hour = 'hour',
  Lesson = 'lesson',
}

export interface ResourceAssignmentInput {
  readonly kind: ResourceKind;
  readonly resource_id: string;
  readonly status: AssignmentStatus;
  readonly rate_override: {
    readonly amount_minor: number | null;
    readonly unit: ResourceRateUnit;
  } | null;
}

export interface ResourceUpdate {
  readonly version: number;
  readonly players_per_court_override: number | null;
  readonly players_per_coach_override: number | null;
  readonly assignments: readonly ResourceAssignmentInput[];
}

export interface ResourceDetail extends Readonly<Record<string, unknown>> {
  readonly version: number;
}

export interface NamedResource extends CatalogRecord {
  readonly name: string;
}

export interface ResourceFixture {
  readonly slot: NamedResource;
  readonly overlappingSlot: NamedResource;
  readonly firstCourt: NamedResource;
  readonly secondCourt: NamedResource;
  readonly firstCoach: NamedResource;
  readonly secondCoach: NamedResource;
}

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function parseResourceDetail(value: unknown): ResourceDetail {
  if (!isJsonObject(value)) throw new Error('Expected a lesson resource response object.');
  const version: unknown = value['version'];
  if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 1) {
    throw new Error('Expected a positive resource version.');
  }
  return { ...value, version };
}

export async function createResourceFixture(
  request: APIRequestContext,
  testInfo: TestInfo,
  firstCoachHourlyRate: number = 6000,
): Promise<ResourceFixture> {
  const suffix: string = uniqueCatalogSuffix(testInfo);
  const csrfToken: string = await sessionCsrfToken(request);
  const venue: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Venues,
    { name: `Resource hall ${suffix}` },
  );
  const classType: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.ClassTypes,
    {
      name: `Resource group ${suffix}`,
      fee_unit: 'lesson',
      fee_scope: 'student',
      players_per_court: 6,
      players_per_coach: 6,
    },
  );
  const slotName: string = `Resource Monday ${suffix}`;
  const slot: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.RecurringSlots,
    {
      name: slotName,
      class_type_id: classType.id,
      venue_id: venue.id,
      weekday: 1,
      start_time: '19:00',
      duration_minutes: 60,
    },
  );
  const overlappingName: string = `Overlapping class ${suffix}`;
  const overlappingSlot: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.RecurringSlots,
    {
      name: overlappingName,
      class_type_id: classType.id,
      venue_id: venue.id,
      weekday: 1,
      start_time: '19:30',
      duration_minutes: 60,
    },
  );
  const firstCourtName: string = `First court ${suffix}`;
  const firstCourt: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Courts,
    { name: firstCourtName, venue_id: venue.id, court_type: 'Standard', hourly_rate_minor: 4000 },
  );
  const secondCourtName: string = `Second court ${suffix}`;
  const secondCourt: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Courts,
    { name: secondCourtName, venue_id: venue.id, court_type: 'Standard', hourly_rate_minor: 3000 },
  );
  const firstCoachName: string = `First coach ${suffix}`;
  const firstCoach: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Coaches,
    {
      name: firstCoachName,
      rate_amount_minor: firstCoachHourlyRate,
      rate_unit: ResourceRateUnit.Hour,
    },
  );
  const secondCoachName: string = `Second coach ${suffix}`;
  const secondCoach: CatalogRecord = await createFixtureRecord(
    request,
    csrfToken,
    CatalogCollection.Coaches,
    { name: secondCoachName, rate_amount_minor: null, rate_unit: ResourceRateUnit.Lesson },
  );
  for (let index: number = 1; index <= 6; index += 1) {
    await createFixtureRecord(request, csrfToken, CatalogCollection.Students, {
      name: `Resource student ${index} ${suffix}`,
      recurring_slot_ids: [slot.id],
    });
  }
  return {
    slot: { ...slot, name: slotName },
    overlappingSlot: { ...overlappingSlot, name: overlappingName },
    firstCourt: { ...firstCourt, name: firstCourtName },
    secondCourt: { ...secondCourt, name: secondCourtName },
    firstCoach: { ...firstCoach, name: firstCoachName },
    secondCoach: { ...secondCoach, name: secondCoachName },
  };
}

export async function enrollSeventhStudent(
  request: APIRequestContext,
  fixture: ResourceFixture,
): Promise<void> {
  const csrfToken: string = await sessionCsrfToken(request);
  await createFixtureRecord(request, csrfToken, CatalogCollection.Students, {
    name: `Seventh student for ${fixture.slot.id}`,
    recurring_slot_ids: [fixture.slot.id],
  });
}

export async function readResourceDetails(
  request: APIRequestContext,
  lessonId: string,
): Promise<ResourceDetail> {
  const response: APIResponse = await request.get(`/api/v1/lessons/${lessonId}/resources`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseResourceDetail(payload);
}

export async function updateResourceDetails(
  request: APIRequestContext,
  lessonId: string,
  input: ResourceUpdate,
): Promise<ResourceDetail> {
  const csrfToken: string = await sessionCsrfToken(request);
  const response: APIResponse = await request.put(`/api/v1/lessons/${lessonId}/resources`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: input,
  });
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseResourceDetail(payload);
}

export async function openLessonResources(
  page: Page,
  month: string,
  lessonId: string,
): Promise<void> {
  await openMoreDestination(page, 'Monthly planning');
  await page.getByRole('button', { name: 'Lesson resources', exact: true }).click();
  await expect(page.getByLabel('Resource month', { exact: true })).toBeEnabled();
  if ((await page.getByLabel('Resource month', { exact: true }).inputValue()) !== month) {
    const listingPromise: Promise<Response> = page.waitForResponse(
      (response: Response): boolean => {
        const url: URL = new URL(response.url());
        return (
          url.pathname === '/api/v1/lesson-resources' && url.searchParams.get('month') === month
        );
      },
    );
    await page.getByLabel('Resource month', { exact: true }).fill(month);
    await page.getByLabel('Resource month', { exact: true }).press('Tab');
    expect((await listingPromise).status()).toBe(200);
  }
  await expect(page.getByLabel('Lesson', { exact: true })).toBeEnabled();
  if ((await page.getByLabel('Lesson', { exact: true }).inputValue()) === lessonId) return;
  const detailPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${lessonId}/resources` &&
      response.request().method() === 'GET',
  );
  await page.getByLabel('Lesson', { exact: true }).selectOption(lessonId);
  expect((await detailPromise).status()).toBe(200);
  await expect(page.getByRole('region', { name: 'Court capacity', exact: true })).toBeVisible();
}

export async function saveResourceChanges(page: Page, lessonId: string): Promise<ResourceDetail> {
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${lessonId}/resources` &&
      response.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: 'Save resource changes', exact: true }).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseResourceDetail(payload);
}
