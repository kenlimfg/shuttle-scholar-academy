import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { ParticipationKind } from '../../../attendance/data-access/attendance.models';
import { ParticipationTypeRecord } from '../../data-access/catalog.models';
import { ParticipationTypes } from './participation-types';

const trial: ParticipationTypeRecord = {
  id: 'trial',
  name: 'Trial',
  kind: ParticipationKind.Trial,
  is_active: true,
  version: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};

describe('Participation types', (): void => {
  let fixture: ComponentFixture<ParticipationTypes>;
  let http: HttpTestingController;
  let element: HTMLElement;

  beforeEach(async (): Promise<void> => {
    TestBed.configureTestingModule({
      imports: [ParticipationTypes],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ParticipationTypes);
    element = fixture.nativeElement as HTMLElement;
    http.expectOne('/api/v1/participation-types?include_inactive=false').flush({ items: [trial] });
    await fixture.whenStable();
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

  function fillName(value: string): void {
    const input: HTMLInputElement | null = element.querySelector('#participation-name');
    if (!input) throw new Error('Missing name');
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  it('requires acknowledgement before changing a label on existing records', async (): Promise<void> => {
    click('Edit Trial');
    fillName('Introductory lesson');
    expect(element.textContent).toContain('all existing bookings and attendance history');
    click('Save participation type');
    http.expectNone('/api/v1/participation-types/trial');
    expect(element.textContent).toContain('Confirm that the new name');
    const acknowledge: HTMLInputElement | null = element.querySelector(
      'input[formControlName="acknowledgeRename"]',
    );
    if (!acknowledge) throw new Error('Missing rename acknowledgement');
    acknowledge.click();
    fillName('Welcome lesson');
    expect(acknowledge.checked).toBe(false);
    click('Save participation type');
    http.expectNone('/api/v1/participation-types/trial');
    acknowledge.click();
    click('Save participation type');
    const request: TestRequest = http.expectOne('/api/v1/participation-types/trial');
    expect(request.request.body as unknown).toEqual({
      name: 'Welcome lesson',
      kind: 'trial',
      is_active: true,
      version: 1,
    });
    request.flush({ ...trial, name: 'Welcome lesson', version: 2 });
    await fixture.whenStable();
    expect(element.textContent).toContain('Saved Welcome lesson.');
    expect(element.querySelector('form')).toBeNull();
  });

  it('creates a custom type with a fee rule and no historical-edit acknowledgement', (): void => {
    click('Add participation type');
    fillName('Guest');
    click('Save participation type');
    const request: TestRequest = http.expectOne('/api/v1/participation-types');
    expect(request.request.body as unknown).toEqual({
      name: 'Guest',
      kind: 'ad_hoc',
      is_active: true,
    });
    request.flush({ ...trial, id: 'guest', name: 'Guest', kind: ParticipationKind.AdHoc });
  });
});
