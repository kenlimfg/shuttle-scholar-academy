import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { CoachInput, CoachRecord, RateUnit } from '../../data-access/catalog.models';
import { Coaches } from './coaches';

const coachInput: CoachInput = {
  name: 'Sample Coach',
  phone: null,
  email: null,
  rate_amount_minor: null,
  rate_unit: RateUnit.Hour,
  notes: '',
  is_active: true,
};
const coach: CoachRecord = {
  ...coachInput,
  id: 'coach-1',
  version: 1,
  currency: 'SGD',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};

describe('Coach rate editing', (): void => {
  let fixture: ComponentFixture<Coaches>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [Coaches],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Coaches);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });
  afterEach((): void => http.verify());

  function click(label: string): void {
    const button: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((item: HTMLButtonElement): boolean => item.textContent?.trim() === label);
    if (!button) throw new Error(`Missing button: ${label}`);
    button.click();
    fixture.detectChanges();
  }

  function setRate(value: string): void {
    const input: HTMLInputElement | null = element.querySelector<HTMLInputElement>('#coach-rate');
    if (!input) throw new Error('Missing coach rate');
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  it('round-trips unknown and zero rates without response-only fields in updates', async (): Promise<void> => {
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/coaches')
      .flush({ items: [coach] });
    await fixture.whenStable();
    expect(element.querySelector('article')?.textContent).toContain('Not set');
    click('Edit');
    expect(element.querySelector<HTMLInputElement>('#coach-rate')?.value).toBe('');
    setRate('0');
    click('Save');
    const zeroRequest: TestRequest = http.expectOne('/api/v1/coaches/coach-1');
    const zeroBody: unknown = zeroRequest.request.body;
    expect(zeroBody).toEqual({ ...coachInput, rate_amount_minor: 0, version: 1 });
    zeroRequest.flush({ ...coach, rate_amount_minor: 0, version: 2 });
    await fixture.whenStable();
    expect(element.querySelector('article')?.textContent).toContain('SGD 0.00');
    click('Edit');
    expect(element.querySelector<HTMLInputElement>('#coach-rate')?.value).toBe('0.00');
    setRate('');
    click('Save');
    const unknownRequest: TestRequest = http.expectOne('/api/v1/coaches/coach-1');
    const unknownBody: unknown = unknownRequest.request.body;
    expect(unknownBody).toEqual({ ...coachInput, version: 2 });
    unknownRequest.flush({ ...coach, version: 3 });
    await fixture.whenStable();
    expect(element.querySelector('article')?.textContent).toContain('Not set');
  });
});
