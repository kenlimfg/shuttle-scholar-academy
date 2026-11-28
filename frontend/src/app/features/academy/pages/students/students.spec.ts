import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  BillingFrequency,
  RecurringSlotRecord,
  StudentInput,
  StudentRecord,
  Weekday,
} from '../../data-access/catalog.models';
import { Students } from './students';

const studentInput: StudentInput = {
  name: 'Sample Student',
  phone: null,
  email: null,
  guardian_name: 'Sample Guardian',
  guardian_phone: '90000000',
  guardian_email: null,
  age_group: 'Youth',
  level: 'Beginner',
  notes: '',
  billing_frequency: BillingFrequency.AfterLesson,
  recurring_slot_ids: ['slot-1'],
  is_active: true,
};
const student: StudentRecord = {
  ...studentInput,
  id: 'student-1',
  version: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};
const slot: RecurringSlotRecord = {
  id: 'slot-1',
  name: 'Archived Monday class',
  version: 1,
  is_active: false,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  class_type_id: 'type-1',
  venue_id: null,
  weekday: Weekday.Monday,
  start_time: '19:00',
  duration_minutes: 60,
  notes: '',
};

describe('Student details and usual classes', (): void => {
  let fixture: ComponentFixture<Students>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [Students],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Students);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });
  afterEach((): void => http.verify());

  async function showStudents(records: readonly StudentRecord[]): Promise<void> {
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/students')
      .flush({ items: records });
    const classes: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/recurring-slots',
    );
    expect(classes.request.params.get('include_inactive')).toBe('true');
    classes.flush({ items: [slot] });
    await fixture.whenStable();
  }

  function click(label: string): void {
    const button: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((item: HTMLButtonElement): boolean => item.textContent?.trim() === label);
    if (!button) throw new Error(`Missing button: ${label}`);
    button.click();
    fixture.detectChanges();
  }

  function renameStudent(name: string): void {
    const input: HTMLInputElement | null = element.querySelector<HTMLInputElement>('#student-name');
    if (!input) throw new Error('Missing student name');
    input.value = name;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  it('keeps New student disabled after a failed list load until retry succeeds', async (): Promise<void> => {
    const listRequest: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/students',
    );
    http
      .expectOne(
        (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/recurring-slots',
      )
      .flush({ items: [] });
    fixture.detectChanges();

    const newStudentButton: HTMLButtonElement | null =
      element.querySelector<HTMLButtonElement>('.page-heading button');
    if (!newStudentButton) throw new Error('Missing New student button');
    expect(newStudentButton.disabled).toBe(true);

    listRequest.flush(null, { status: 503, statusText: 'Service Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to load students',
    );
    expect(newStudentButton.disabled).toBe(true);
    newStudentButton.click();
    fixture.detectChanges();
    expect(element.querySelector('form')).toBeNull();

    click('Retry');
    expect(newStudentButton.disabled).toBe(true);
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/students')
      .flush({ items: [] });
    await fixture.whenStable();
    expect(newStudentButton.disabled).toBe(false);
    click('New student');
    expect(element.querySelector('form')?.getAttribute('aria-label')).toBe('Student details');
    click('Cancel');
    expect(element.querySelector('form')).toBeNull();
    expect(newStudentButton.disabled).toBe(false);
  });

  it('displays and retains an existing inactive class membership when editing contact details', async (): Promise<void> => {
    await showStudents([student]);
    click('Edit');
    const membership: HTMLInputElement | null =
      element.querySelector<HTMLInputElement>('.membership-list input');
    expect(membership?.checked).toBe(true);
    expect(membership?.disabled).toBe(false);
    expect(element.querySelector('.membership-list')?.textContent).toContain('(inactive)');
    membership?.click();
    fixture.detectChanges();
    expect(membership?.checked).toBe(false);
    expect(membership?.disabled).toBe(false);
    membership?.click();
    fixture.detectChanges();
    expect(membership?.checked).toBe(true);
    renameStudent('Updated Student');
    click('Save');
    const request: TestRequest = http.expectOne('/api/v1/students/student-1');
    const body: unknown = request.request.body;
    expect(body).toEqual({ ...studentInput, name: 'Updated Student', version: 1 });
    request.flush({ ...student, name: 'Updated Student', version: 2 });
    await fixture.whenStable();
    expect(element.querySelector('article')?.getAttribute('aria-label')).toBe('Updated Student');
  });

  it('preserves enrolment defaults when archiving a student', async (): Promise<void> => {
    await showStudents([student]);
    click('Archive');
    const request: TestRequest = http.expectOne('/api/v1/students/student-1');
    const body: unknown = request.request.body;
    expect(body).toEqual({ ...studentInput, is_active: false, version: 1 });
    request.flush({ ...student, version: 2, is_active: false });
    await fixture.whenStable();
    expect(element.querySelector('article')).toBeNull();
  });

  it('starts new students with monthly billing and no hidden enrolment selections', async (): Promise<void> => {
    await showStudents([]);
    click('New student');
    renameStudent('New Student');
    const membership: HTMLInputElement | null =
      element.querySelector<HTMLInputElement>('.membership-list input');
    expect(membership?.checked).toBe(false);
    expect(membership?.disabled).toBe(true);
    click('Save');
    const request: TestRequest = http.expectOne('/api/v1/students');
    const body: unknown = request.request.body;
    const expected: StudentInput = {
      name: 'New Student',
      phone: null,
      email: null,
      guardian_name: null,
      guardian_phone: null,
      guardian_email: null,
      age_group: null,
      level: null,
      notes: '',
      billing_frequency: BillingFrequency.Monthly,
      recurring_slot_ids: [],
      is_active: true,
    };
    expect(body).toEqual(expected);
    request.flush({ ...student, ...expected });
    await fixture.whenStable();
  });
});
