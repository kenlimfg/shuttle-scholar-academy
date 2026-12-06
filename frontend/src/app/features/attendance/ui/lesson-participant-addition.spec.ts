import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import {
  BillingFrequency,
  FeeScope,
  ParticipationTypeRecord,
  RateUnit,
  StudentRecord,
} from '../../academy/data-access/catalog.models';
import { UserRole } from '../../accounts/data-access/auth.models';
import { AuthService } from '../../accounts/data-access/auth.service';
import { MonthlyPlanStatus } from '../../planning/data-access/monthly-plan.models';
import {
  AttendanceParticipant,
  AttendanceRoster,
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
} from '../data-access/attendance.models';
import { LessonParticipantAddition } from './lesson-participant-addition';

const student: StudentRecord = {
  id: 'student-1',
  name: 'Alex',
  phone: null,
  email: null,
  guardian_name: null,
  guardian_phone: null,
  guardian_email: null,
  age_group: null,
  level: null,
  notes: '',
  billing_frequency: BillingFrequency.AfterLesson,
  recurring_slot_ids: [],
  is_active: true,
  version: 1,
  created_at: '',
  updated_at: '',
};
const types: readonly ParticipationTypeRecord[] = [
  {
    id: 'ad_hoc',
    name: 'Ad hoc',
    kind: ParticipationKind.AdHoc,
    is_active: true,
    version: 1,
    created_at: '',
    updated_at: '',
  },
  {
    id: 'trial',
    name: 'Trial',
    kind: ParticipationKind.Trial,
    is_active: true,
    version: 1,
    created_at: '',
    updated_at: '',
  },
  {
    id: 'camp',
    name: 'Holiday guest',
    kind: ParticipationKind.AdHoc,
    is_active: true,
    version: 1,
    created_at: '',
    updated_at: '',
  },
];
const roster: AttendanceRoster = {
  lesson: {
    id: 'lesson-1',
    title: 'Adult group',
    starts_at: '2026-12-05T01:00:00Z',
    ends_at: '2026-12-05T02:00:00Z',
    venue_id: null,
    venue_name: null,
    participant_count: 0,
    plan_status: MonthlyPlanStatus.Confirmed,
    currency: 'SGD',
    business_timezone: 'Asia/Singapore',
  },
  version: 3,
  participants: [],
  history: [],
};
const participant: AttendanceParticipant = {
  id: 'participant-1',
  student_id: student.id,
  student_name: student.name,
  billing_frequency: BillingFrequency.AfterLesson,
  kind: ParticipationKind.AdHoc,
  participation_type_id: 'ad_hoc',
  participation_type_name: 'Ad hoc',
  attendance_status: AttendanceStatus.Unmarked,
  attendance_note: '',
  booking_status: BookingStatus.Booked,
  included: true,
  source_active: true,
  operational_added: true,
  effective_included: true,
  fee_amount_minor: 1000,
  fee_unit: RateUnit.Lesson,
  fee_scope: FeeScope.Student,
  fee_currency: 'SGD',
  fee_duration_minutes: 60,
  root_participant_id: 'participant-1',
  previous_participant_id: null,
  moved_to_participant_id: null,
  moved_to_lesson_id: null,
};

describe('Schedule participant addition', (): void => {
  let fixture: ComponentFixture<LessonParticipantAddition>;
  let http: HttpTestingController;
  let element: HTMLElement;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [LessonParticipantAddition],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { session: signal({ user: { role: UserRole.Owner } }) } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(LessonParticipantAddition);
    fixture.componentRef.setInput('lessonId', 'lesson-1');
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  async function flushLoad(
    saved: AttendanceRoster = roster,
    students: readonly StudentRecord[] = [student],
  ): Promise<void> {
    http.expectOne('/api/v1/lessons/lesson-1/attendance').flush(saved);
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: students });
    http.expectOne('/api/v1/participation-types?include_inactive=false').flush({ items: types });
    await fixture.whenStable();
  }

  async function change(selector: string, value: string): Promise<void> {
    const input: HTMLInputElement | HTMLSelectElement = element.querySelector(selector)!;
    input.value = value;
    input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? 'change' : 'input'));
    await fixture.whenStable();
  }

  function button(label: string): HTMLButtonElement {
    const match: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll('button'),
    ).find((entry: HTMLButtonElement): boolean => entry.textContent?.trim() === label);
    if (!match) throw new Error(`Missing button: ${label}`);
    return match;
  }

  it('adds an existing student with a custom type and emits the new headcount', async (): Promise<void> => {
    await flushLoad();
    expect(element.querySelector<HTMLSelectElement>('#quick-participation-type')?.value).toBe(
      'ad_hoc',
    );
    const additions: AttendanceRoster[] = [];
    fixture.componentInstance.rosterUpdated.subscribe((saved: AttendanceRoster): void => {
      additions.push(saved);
    });
    await change('#quick-student', 'student-1');
    await change('#quick-participation-type', 'camp');
    button('Add to this lesson').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body).toEqual({
      version: 3,
      student_id: 'student-1',
      kind: ParticipationKind.AdHoc,
      participation_type_id: 'camp',
      fee_amount_minor: null,
    });
    request.flush({
      ...roster,
      version: 4,
      lesson: { ...roster.lesson, participant_count: 1 },
      participants: [participant],
    });
    await fixture.whenStable();
    expect(additions[0].lesson.participant_count).toBe(1);
    expect(element.textContent).toContain('Student added to this lesson only');
    expect(element.querySelector<HTMLSelectElement>('#quick-student')?.value).toBe('');
    http.expectNone('/api/v1/students');
  });

  it('requires an explicit trial fee while accepting a free trial', async (): Promise<void> => {
    await flushLoad();
    await change('#quick-student', 'student-1');
    await change('#quick-participation-type', 'trial');
    expect(button('Add to this lesson').disabled).toBe(true);
    expect(element.textContent).toContain('Enter an explicit trial fee');
    await change('#quick-participant-fee', '0');
    button('Add to this lesson').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body.fee_amount_minor).toBe(0);
    request.flush(roster);
    await fixture.whenStable();
  });

  it('keeps the draft after a version conflict until the user reloads and reviews', async (): Promise<void> => {
    await flushLoad();
    await change('#quick-student', 'student-1');
    await change('#quick-participant-fee', '12.50');
    button('Add to this lesson').click();
    http
      .expectOne('/api/v1/lessons/lesson-1/participants')
      .flush({ code: 'stale_version' }, { status: 409, statusText: 'Conflict' });
    await fixture.whenStable();
    expect(button('Add to this lesson').disabled).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#quick-participant-fee')?.value).toBe('12.50');
    http.expectNone('/api/v1/lessons/lesson-1/attendance');
    button('Reload roster and students').click();
    await flushLoad({ ...roster, version: 4 });
    button('Add to this lesson').click();
    const retry: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(retry.request.body.version).toBe(4);
    retry.flush(roster);
    await fixture.whenStable();
  });

  it('registers once and reuses the student if the lesson addition fails', async (): Promise<void> => {
    await flushLoad();
    button('Register new student').click();
    await fixture.whenStable();
    await change('#quick-student-name', 'New trial');
    await change('#quick-participation-type', 'trial');
    await change('#quick-participant-fee', '0');
    button('Add to this lesson').click();
    const create: TestRequest = http.expectOne('/api/v1/students');
    expect(create.request.body).toMatchObject({
      name: 'New trial',
      billing_frequency: BillingFrequency.AfterLesson,
      recurring_slot_ids: [],
    });
    create.flush({ ...student, id: 'student-2', name: 'New trial' });
    const add: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(add.request.body.student_id).toBe('student-2');
    add.flush({ detail: 'Temporary service failure' }, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.textContent).toContain('New trial is saved in Students');
    expect(button('Add to this lesson').disabled).toBe(true);
    button('Reload roster and students').click();
    await flushLoad(roster, [student, { ...student, id: 'student-2', name: 'New trial' }]);
    expect(element.querySelector<HTMLSelectElement>('#quick-student')?.disabled).toBe(true);
    button('Add to this lesson').click();
    const retry: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(retry.request.body.student_id).toBe('student-2');
    http.expectNone('/api/v1/students');
    retry.flush(roster);
    await fixture.whenStable();
  });

  it('requires checking the saved student list after an uncertain registration response', async (): Promise<void> => {
    await flushLoad();
    await change('#quick-student', student.id);
    button('Register new student').click();
    await fixture.whenStable();
    await change('#quick-student-name', 'New trial');
    button('Add to this lesson').click();
    http.expectOne('/api/v1/students').error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(button('Add to this lesson').disabled).toBe(true);
    expect(element.textContent).toContain('look for New trial before registering again');
    http.expectNone('/api/v1/lessons/lesson-1/participants');
    button('Reload roster and students').click();
    await flushLoad(roster, [student, { ...student, id: 'student-2', name: 'New trial' }]);
    expect(element.querySelector<HTMLSelectElement>('#quick-student')?.value).toBe('');
    expect(button('Add to this lesson').disabled).toBe(true);
    await change('#quick-student', 'student-2');
    button('Add to this lesson').click();
    const add: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(add.request.body.student_id).toBe('student-2');
    http.expectNone('/api/v1/students');
    add.flush(roster);
    await fixture.whenStable();
  });

  it('clears the pending entry and updates the calendar when reload confirms a lost booking response', async (): Promise<void> => {
    await flushLoad();
    const updates: AttendanceRoster[] = [];
    fixture.componentInstance.rosterUpdated.subscribe((updated: AttendanceRoster): void => {
      updates.push(updated);
    });
    await change('#quick-student', student.id);
    button('Add to this lesson').click();
    http.expectOne('/api/v1/lessons/lesson-1/participants').error(new ProgressEvent('error'));
    await fixture.whenStable();
    button('Reload roster and students').click();
    const updated: AttendanceRoster = {
      ...roster,
      version: 4,
      lesson: { ...roster.lesson, participant_count: 1 },
      participants: [participant],
    };
    await flushLoad(updated);
    expect(element.textContent).toContain('Alex is already booked');
    expect(element.querySelector<HTMLSelectElement>('#quick-student')?.value).toBe('');
    expect(updates).toEqual([updated]);
    http.expectNone('/api/v1/lessons/lesson-1/participants');
  });

  it('excludes inactive, already booked and moved students', async (): Promise<void> => {
    await flushLoad(
      {
        ...roster,
        participants: [
          participant,
          {
            ...participant,
            id: 'moved',
            student_id: 'moved-student',
            booking_status: BookingStatus.Moved,
          },
        ],
      },
      [
        student,
        { ...student, id: 'inactive', is_active: false },
        { ...student, id: 'moved-student' },
        { ...student, id: 'available' },
      ],
    );
    const options: string[] = Array.from(
      element.querySelectorAll<HTMLOptionElement>('#quick-student option'),
    ).map((option: HTMLOptionElement): string => option.value);
    expect(options).toEqual(['', 'available']);
  });
});
