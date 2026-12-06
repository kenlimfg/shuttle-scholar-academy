import {
  expect,
  type APIRequestContext,
  type APIResponse,
  type Locator,
  type Page,
  type Response,
  type TestInfo,
} from '@playwright/test';
import { randomUUID } from 'node:crypto';

export enum CatalogCollection {
  Students = 'students',
  ClassTypes = 'class-types',
  Venues = 'venues',
  Courts = 'courts',
  Coaches = 'coaches',
  RecurringSlots = 'recurring-slots',
}

export interface CatalogRecord {
  readonly id: string;
  readonly version: number;
  readonly is_active: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface VenueInput {
  readonly name: string;
  readonly address: string;
  readonly notes: string;
  readonly is_active: boolean;
}

export interface VenueRecord extends CatalogRecord, VenueInput {}

interface VenueUpdate extends VenueInput {
  readonly version: number;
}

interface CatalogNavigation {
  readonly section: string;
  readonly subsection?: string;
}

const catalogNavigation: Record<CatalogCollection, CatalogNavigation> = {
  [CatalogCollection.Students]: { section: 'Resources', subsection: 'Students' },
  [CatalogCollection.ClassTypes]: { section: 'Resources', subsection: 'Class types' },
  [CatalogCollection.Venues]: { section: 'Resources', subsection: 'Venues' },
  [CatalogCollection.Courts]: { section: 'Resources', subsection: 'Courts' },
  [CatalogCollection.Coaches]: { section: 'Resources', subsection: 'Coaches' },
  [CatalogCollection.RecurringSlots]: { section: 'Regular classes' },
};

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function readString(value: Record<string, unknown>, property: string): string {
  const result: unknown = value[property];
  if (typeof result !== 'string' || result.length === 0) {
    throw new Error(`Expected a nonempty ${property} string in the API response.`);
  }
  return result;
}

export function parseCatalogRecord(value: unknown): CatalogRecord {
  if (!isJsonObject(value)) {
    throw new Error('Expected a catalog record object.');
  }
  const version: unknown = value['version'];
  const active: unknown = value['is_active'];
  const createdAt: string = readString(value, 'created_at');
  const updatedAt: string = readString(value, 'updated_at');
  if (typeof version !== 'number' || !Number.isInteger(version) || version < 1) {
    throw new Error('Expected a positive integer catalog version.');
  }
  if (typeof active !== 'boolean') {
    throw new Error('Expected a boolean catalog activity flag.');
  }
  if (!Number.isFinite(Date.parse(createdAt)) || !Number.isFinite(Date.parse(updatedAt))) {
    throw new Error('Expected valid catalog timestamps.');
  }
  return {
    id: readString(value, 'id'),
    version,
    is_active: active,
    created_at: createdAt,
    updated_at: updatedAt,
  };
}

export function uniqueCatalogSuffix(testInfo: TestInfo): string {
  return `${testInfo.project.name}-r${testInfo.retry}-${randomUUID().slice(0, 8)}`;
}

export async function openCatalog(page: Page, collection: CatalogCollection): Promise<void> {
  const navigation: CatalogNavigation = catalogNavigation[collection];
  await page.getByRole('button', { name: navigation.section, exact: true }).click();
  if (navigation.subsection !== undefined) {
    await page.getByRole('button', { name: navigation.subsection, exact: true }).click();
  }
}

export async function saveCatalogForm(
  page: Page,
  form: Locator,
  collection: CatalogCollection,
  recordId?: string,
): Promise<CatalogRecord> {
  const pathname: string = `/api/v1/${collection}${recordId === undefined ? '' : `/${recordId}`}`;
  const method: string = recordId === undefined ? 'POST' : 'PUT';
  const expectedStatus: number = recordId === undefined ? 201 : 200;
  const responsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === pathname && response.request().method() === method,
  );
  await form.getByRole('button', { name: 'Save', exact: true }).click();
  const response: Response = await responsePromise;
  expect(response.status()).toBe(expectedStatus);
  const payload: unknown = await response.json();
  return parseCatalogRecord(payload);
}

export async function readCatalogRecord(
  request: APIRequestContext,
  collection: CatalogCollection,
  id: string,
): Promise<unknown> {
  const response: APIResponse = await request.get(`/api/v1/${collection}/${id}`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  parseCatalogRecord(payload);
  return payload;
}

export async function sessionCsrfToken(request: APIRequestContext): Promise<string> {
  const response: APIResponse = await request.get('/api/v1/auth/session');
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  if (!isJsonObject(payload)) {
    throw new Error('Expected an authenticated session object.');
  }
  return readString(payload, 'csrf_token');
}

function parseVenueRecord(payload: unknown): VenueRecord {
  if (!isJsonObject(payload)) {
    throw new Error('Expected a venue response object.');
  }
  const metadata: CatalogRecord = parseCatalogRecord(payload);
  const address: unknown = payload['address'];
  const notes: unknown = payload['notes'];
  if (typeof address !== 'string' || typeof notes !== 'string') {
    throw new Error('Expected venue address and notes strings.');
  }
  return { ...metadata, name: readString(payload, 'name'), address, notes };
}

export async function createVenue(
  request: APIRequestContext,
  venue: VenueInput,
): Promise<VenueRecord> {
  const csrfToken: string = await sessionCsrfToken(request);
  const response: APIResponse = await request.post('/api/v1/venues', {
    headers: { 'X-CSRF-Token': csrfToken },
    data: venue,
  });
  expect(response.status()).toBe(201);
  const payload: unknown = await response.json();
  return parseVenueRecord(payload);
}

export async function updateVenue(
  request: APIRequestContext,
  original: VenueRecord,
  changes: VenueInput,
): Promise<VenueRecord> {
  const csrfToken: string = await sessionCsrfToken(request);
  const body: VenueUpdate = { ...changes, version: original.version };
  const response: APIResponse = await request.put(`/api/v1/venues/${original.id}`, {
    headers: { 'X-CSRF-Token': csrfToken },
    data: body,
  });
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  return parseVenueRecord(payload);
}
