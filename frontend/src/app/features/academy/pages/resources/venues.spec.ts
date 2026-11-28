import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { CatalogErrorCode, VenueInput, VenueRecord } from '../../data-access/catalog.models';
import { Venues } from './venues';

const venueInput: VenueInput = {
  name: 'Sample Hall',
  address: 'Original address',
  notes: '',
  is_active: true,
};
const venue: VenueRecord = {
  ...venueInput,
  id: 'venue-1',
  version: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};

describe('Venue editing and version conflicts', (): void => {
  let fixture: ComponentFixture<Venues>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [Venues],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Venues);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });
  afterEach((): void => http.verify());

  async function showRecords(records: readonly VenueRecord[]): Promise<void> {
    const request: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/venues',
    );
    expect(request.request.params.get('include_inactive')).toBe('false');
    request.flush({ items: records });
    await fixture.whenStable();
  }

  function button(label: string): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((item: HTMLButtonElement): boolean => item.textContent?.trim() === label);
    if (!result) throw new Error(`Missing button: ${label}`);
    return result;
  }

  function click(label: string): void {
    button(label).click();
    fixture.detectChanges();
  }

  function fill(selector: string, value: string): void {
    const input: HTMLInputElement | null = element.querySelector<HTMLInputElement>(selector);
    if (!input) throw new Error(`Missing input: ${selector}`);
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  it('creates a venue from editable fields without response metadata', async (): Promise<void> => {
    await showRecords([]);
    click('New venue');
    fill('#venue-name', ' Sample Hall ');
    fill('#venue-address', 'Original address');
    click('Save');
    const request: TestRequest = http.expectOne('/api/v1/venues');
    expect(request.request.method).toBe('POST');
    const body: unknown = request.request.body;
    expect(body).toEqual(venueInput);
    request.flush(venue, { status: 201, statusText: 'Created' });
    await fixture.whenStable();
    expect(element.querySelector('article')?.getAttribute('aria-label')).toBe(venue.name);
    expect(element.querySelector('form')).toBeNull();
  });

  it('cancels an older inactive-filter request when the user quickly changes back to active venues', async (): Promise<void> => {
    await showRecords([venue]);
    const filter: HTMLInputElement | null =
      element.querySelector<HTMLInputElement>('input[type="checkbox"]');
    if (!filter) throw new Error('Missing Show inactive checkbox');

    filter.click();
    fixture.detectChanges();
    const olderRequest: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/venues',
    );
    expect(olderRequest.request.params.get('include_inactive')).toBe('true');

    filter.click();
    fixture.detectChanges();
    const latestRequest: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/venues',
    );
    expect(latestRequest.request.params.get('include_inactive')).toBe('false');
    expect(olderRequest.cancelled).toBe(true);

    const latestVenue: VenueRecord = { ...venue, address: 'Latest active venue address' };
    latestRequest.flush({ items: [latestVenue] });
    await fixture.whenStable();

    expect(filter.checked).toBe(false);
    expect(element.querySelectorAll('article')).toHaveLength(1);
    expect(element.querySelector('article')?.textContent).toContain('Latest active venue address');
    expect(element.querySelector('[role="status"]')).toBeNull();
  });

  it('preserves stale edits until explicit reload and then saves with the latest version', async (): Promise<void> => {
    await showRecords([venue]);
    click('Edit');
    fill('#venue-address', 'My unsaved address');
    click('Save');
    const stale: TestRequest = http.expectOne('/api/v1/venues/venue-1');
    expect(stale.request.method).toBe('PUT');
    const staleBody: unknown = stale.request.body;
    expect(staleBody).toEqual({ ...venueInput, address: 'My unsaved address', version: 1 });
    stale.flush(
      { detail: 'Stale version', code: CatalogErrorCode.StaleVersion },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#venue-address')?.value).toBe(
      'My unsaved address',
    );
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Your edits are still here',
    );
    expect(button('Save').disabled).toBe(true);
    click('Reload latest');
    const latest: VenueRecord = { ...venue, address: 'Remote address', version: 2 };
    http.expectOne('/api/v1/venues/venue-1').flush(latest);
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#venue-address')?.value).toBe('Remote address');
    fill('#venue-address', 'Reviewed address');
    click('Save');
    const retried: TestRequest = http.expectOne('/api/v1/venues/venue-1');
    const retriedBody: unknown = retried.request.body;
    expect(retriedBody).toEqual({ ...venueInput, address: 'Reviewed address', version: 2 });
    retried.flush({ ...latest, address: 'Reviewed address', version: 3 });
    await fixture.whenStable();
    expect(element.querySelector('article')?.textContent).toContain('Reviewed address');
  });

  it('archives and restores with complete editable fields and the matching version', async (): Promise<void> => {
    await showRecords([venue]);
    click('Archive');
    const archive: TestRequest = http.expectOne('/api/v1/venues/venue-1');
    const archiveBody: unknown = archive.request.body;
    expect(archiveBody).toEqual({ ...venueInput, is_active: false, version: 1 });
    const archived: VenueRecord = { ...venue, is_active: false, version: 2 };
    archive.flush(archived);
    await fixture.whenStable();
    expect(element.querySelector('article')).toBeNull();
    element.querySelector<HTMLInputElement>('input[type="checkbox"]')?.click();
    const listing: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/venues',
    );
    expect(listing.request.params.get('include_inactive')).toBe('true');
    listing.flush({ items: [archived] });
    await fixture.whenStable();
    click('Restore');
    const restore: TestRequest = http.expectOne('/api/v1/venues/venue-1');
    const restoreBody: unknown = restore.request.body;
    expect(restoreBody).toEqual({ ...venueInput, version: 2 });
    restore.flush({ ...venue, version: 3 });
    await fixture.whenStable();
    expect(element.querySelector('article')?.textContent).not.toContain('Inactive');
  });

  it('keeps a new-record draft editable after a non-version validation conflict', async (): Promise<void> => {
    await showRecords([]);
    click('New venue');
    fill('#venue-name', 'Sample Hall');
    click('Save');
    http
      .expectOne('/api/v1/venues')
      .flush({ detail: 'A venue with this name exists.' }, { status: 409, statusText: 'Conflict' });
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#venue-name')?.value).toBe('Sample Hall');
    expect(button('Save').disabled).toBe(false);
  });

  it('reports archive dependencies without misclassifying them as stale edits', async (): Promise<void> => {
    await showRecords([venue]);
    click('Archive');
    http
      .expectOne('/api/v1/venues/venue-1')
      .flush(
        { detail: 'Archive or move active courts first.', code: CatalogErrorCode.Conflict },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Archive or move active courts first.',
    );
    expect(element.querySelector('[role="alert"]')?.textContent).not.toContain(
      'changed by someone else',
    );
    expect(element.querySelector('form')).toBeNull();
    expect(element.querySelector('article')).not.toBeNull();
    expect(button('Archive').disabled).toBe(false);
    expect(button('New venue').disabled).toBe(false);
  });
});
