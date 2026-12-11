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
  FeeScope,
  ParticipationTypeRecord,
  RateUnit,
  StudentRecord,
} from '../../../academy/data-access/catalog.models';
import {
  LessonResources,
  ResourceKind,
  ResourceLesson,
} from '../../../planning/data-access/lesson-resource.models';
import { MonthlyPlanStatus } from '../../../planning/data-access/monthly-plan.models';
import {
  AttendanceParticipant,
  AttendanceRoster,
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
} from '../../data-access/attendance.models';
import { LessonAttendance } from './lesson-attendance';
import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';

function participant(): AttendanceParticipant {
  return {
    id: 'participant-1',
    student_id: 'student-1',
    student_name: 'Ana',
    billing_frequency: BillingFrequency.Monthly,
    kind: ParticipationKind.Regular,
    participation_type_id: 'regular',
    participation_type_name: 'Regular',
    attendance_status: AttendanceStatus.Unmarked,
    attendance_note: '',
    booking_status: BookingStatus.Booked,
    included: true,
    source_active: true,
    operational_added: false,
    effective_included: true,
    fee_amount_minor: 6500,
    fee_unit: RateUnit.Lesson,
    fee_scope: FeeScope.Student,
    fee_currency: 'SGD',
    fee_duration_minutes: 60,
    root_participant_id: 'participant-1',
    previous_participant_id: null,
    moved_to_participant_id: null,
    moved_to_lesson_id: null,
  };
}

function rosterResponse(): AttendanceRoster {
  return {
    lesson: {
      id: 'lesson-1',
      title: 'Adults group',
      starts_at: '2026-11-30T01:00:00Z',
      ends_at: '2026-11-30T02:00:00Z',
      venue_id: 'venue-1',
      venue_name: 'Sports Hall',
      participant_count: 1,
      plan_status: MonthlyPlanStatus.Confirmed,
      currency: 'SGD',
      business_timezone: 'Asia/Singapore',
    },
    version: 1,
    participants: [participant()],
    history: [],
  };
}

function student(): StudentRecord {
  return {
    id: 'student-2',
    version: 1,
    name: 'Ben',
    is_active: true,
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
    created_at: '2026-11-01T01:00:00Z',
    updated_at: '2026-11-01T01:00:00Z',
  };
}

function participationTypes(): readonly ParticipationTypeRecord[] {
  const defaults: readonly ParticipationTypeRecord[] = [
    [ParticipationKind.AdHoc, 'Ad hoc'],
    [ParticipationKind.Trial, 'Trial'],
  ].map(([kind, name]): ParticipationTypeRecord => ({
    id: kind,
    kind: kind === ParticipationKind.Trial ? ParticipationKind.Trial : ParticipationKind.AdHoc,
    name,
    is_active: true,
    version: 1,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  }));
  return [{ ...defaults[1], id: 'academy-guest', name: 'Academy guest' }, ...defaults];
}

function resourceResponse(lesson: ResourceLesson): LessonResources {
  return {
    lesson,
    version: 1,
    players_per_court: 6,
    players_per_coach: 6,
    players_per_court_override: null,
    players_per_coach_override: null,
    capacity: [
      {
        kind: ResourceKind.Court,
        players_per_resource: 6,
        required: 2,
        confirmed: 1,
        proposed: 1,
        shortfall: 1,
        planned_shortfall: 0,
      },
    ],
    assignments: [],
    candidates: [],
    costs: {
      confirmed: { known_amount_minor: 1000, unknown_count: 0, total_amount_minor: 1000 },
      proposed: { known_amount_minor: 1000, unknown_count: 0, total_amount_minor: 1000 },
      total: { known_amount_minor: 2000, unknown_count: 0, total_amount_minor: 2000 },
    },
    availability_note: 'Availability is not verified.',
  };
}

describe('Attendance', (): void => {
  let fixture: ComponentFixture<LessonAttendance>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let saved: AttendanceRoster;
  let pending: boolean;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [LessonAttendance],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(LessonAttendance);
    element = fixture.nativeElement as HTMLElement;
    saved = rosterResponse();
    pending = false;
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): void => {
      pending = value;
    });
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  function listRequest(): TestRequest {
    return http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/attendance-lessons',
    );
  }

  function flushRoster(roster: AttendanceRoster = saved): void {
    http.expectOne('/api/v1/lessons/lesson-1/attendance').flush(roster);
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: [student()] });
    http
      .expectOne('/api/v1/participation-types?include_inactive=false')
      .flush({ items: participationTypes() });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resourceResponse(roster.lesson));
  }

  async function load(): Promise<void> {
    listRequest().flush({ items: [saved.lesson] });
    flushRoster();
    await fixture.whenStable();
  }

  function button(name: string): HTMLButtonElement {
    const match: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((candidate: HTMLButtonElement): boolean => candidate.textContent?.trim() === name);
    expect(match, name).toBeDefined();
    return match!;
  }

  async function change(id: string, value: string, event: string = 'change'): Promise<void> {
    const control: HTMLInputElement | HTMLSelectElement = element.querySelector<
      HTMLInputElement | HTMLSelectElement
    >(`#${id}`)!;
    expect(control, id).not.toBeNull();
    control.value = value;
    control.dispatchEvent(new Event(event));
    await fixture.whenStable();
  }

  async function addTrial(): Promise<void> {
    button('Add participant').click();
    await fixture.whenStable();
    await change('addition-student', 'student-2');
    await change('addition-kind', 'trial');
  }

  async function startMove(): Promise<void> {
    button('Move student').click();
    listRequest().flush({ items: [saved.lesson] });
    await fixture.whenStable();
  }

  it('explains the empty confirmed-month state and recovers from a failed load', async (): Promise<void> => {
    listRequest().flush({ detail: 'Host unavailable' }, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.textContent).toContain('Host unavailable');
    button('Retry loading attendance').click();
    listRequest().flush({ items: [] });
    await fixture.whenStable();
    expect(element.textContent).toContain('No confirmed lessons in this month');
  });

  it('opens the calendar lesson even when it is not first in the month', async (): Promise<void> => {
    listRequest().flush({ items: [] });
    fixture.destroy();
    TestBed.inject(WorkspaceNavigation).navigate(WorkspaceView.Attendance, {
      month: '2026-11',
      lessonId: saved.lesson.id,
    });
    fixture = TestBed.createComponent(LessonAttendance);
    element = fixture.nativeElement as HTMLElement;
    const request: TestRequest = listRequest();
    expect(request.request.params.get('month')).toBe('2026-11');
    request.flush({ items: [{ ...saved.lesson, id: 'earlier-lesson' }, saved.lesson] });
    flushRoster();
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#attendance-lesson')?.value).toBe(
      saved.lesson.id,
    );
    http.expectNone('/api/v1/lessons/earlier-lesson/attendance');
  });

  it('does not silently substitute another lesson when the calendar selection disappears', async (): Promise<void> => {
    listRequest().flush({ items: [] });
    fixture.destroy();
    TestBed.inject(WorkspaceNavigation).navigate(WorkspaceView.Attendance, {
      month: '2026-11',
      lessonId: 'missing-lesson',
    });
    fixture = TestBed.createComponent(LessonAttendance);
    element = fixture.nativeElement as HTMLElement;
    listRequest().flush({ items: [saved.lesson] });
    await fixture.whenStable();
    expect(element.textContent).toContain('selected calendar lesson is no longer available');
    http.expectNone('/api/v1/lessons/lesson-1/attendance');
    await change('attendance-lesson', saved.lesson.id);
    flushRoster();
    await fixture.whenStable();
    expect(element.textContent).toContain('Ana');
  });

  it('keeps trial fees explicit, accepts zero and preserves failed additions', async (): Promise<void> => {
    await load();
    await addTrial();
    expect(button('Save participant').disabled).toBe(true);
    expect(element.textContent).toContain('Enter an explicit trial fee');
    expect(pending).toBe(true);
    await change('addition-fee', '0', 'input');
    button('Save participant').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      student_id: 'student-2',
      kind: 'trial',
      participation_type_id: 'trial',
      fee_amount_minor: 0,
    });
    request.flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#addition-fee')?.value).toBe('0');
    expect(button('Save participant').disabled).toBe(false);
    expect(element.querySelector<HTMLInputElement>('#attendance-month')?.disabled).toBe(true);
    button('Discard changes').click();
    await fixture.whenStable();
    expect(pending).toBe(false);
  });

  it('selects the ad hoc default and sends custom type identity with its fee rule', async (): Promise<void> => {
    await load();
    button('Add participant').click();
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#addition-kind')?.value).toBe('ad_hoc');
    await change('addition-student', 'student-2');
    await change('addition-kind', 'academy-guest');
    expect(button('Save participant').disabled).toBe(true);
    await change('addition-fee', '15', 'input');
    button('Save participant').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      student_id: 'student-2',
      kind: 'trial',
      participation_type_id: 'academy-guest',
      fee_amount_minor: 1500,
    });
    request.flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#addition-kind')?.value).toBe('academy-guest');
  });

  it('defaults ad hoc fees to the lesson rate and refreshes saved capacity after an addition', async (): Promise<void> => {
    await load();
    button('Add participant').click();
    await fixture.whenStable();
    await change('addition-student', 'student-2');
    button('Save participant').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      student_id: 'student-2',
      kind: 'ad_hoc',
      participation_type_id: 'ad_hoc',
      fee_amount_minor: null,
    });
    const updated: AttendanceRoster = {
      ...saved,
      version: 2,
      lesson: { ...saved.lesson, participant_count: 7 },
    };
    request.flush(updated);
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resourceResponse(updated.lesson));
    await fixture.whenStable();
    expect(element.textContent).toContain('7 booked students');
    expect(element.querySelector('[aria-label="court capacity"]')?.textContent).toContain(
      'Shortfall1',
    );
    expect(element.textContent).toContain(
      'Use More tools → Billing for payments and More tools → Missed lessons for makeups or credits',
    );
    expect(pending).toBe(false);
  });

  it('retains a failed attendance correction and reloads explicitly after a stale conflict', async (): Promise<void> => {
    await load();
    await change('attendance-participant-1', 'absent');
    await change('attendance-note', 'Called before class', 'input');
    button('Save attendance').click();
    const request: TestRequest = http.expectOne('/api/v1/participants/participant-1/attendance');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      attendance_status: 'absent',
      attendance_note: 'Called before class',
    });
    request.flush(
      { code: 'stale_version', detail: 'Changed' },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#attendance-participant-1')?.value).toBe(
      'absent',
    );
    expect(element.querySelector<HTMLTextAreaElement>('#attendance-note')?.value).toBe(
      'Called before class',
    );
    expect(button('Save attendance').disabled).toBe(true);
    expect(pending).toBe(true);
    button('Discard and reload').click();
    flushRoster({ ...saved, version: 2 });
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#attendance-participant-1')?.value).toBe(
      'unmarked',
    );
    expect(pending).toBe(false);
  });

  it('records attendance independently and lets present attendance be corrected before moving', async (): Promise<void> => {
    saved = {
      ...saved,
      participants: [{ ...participant(), attendance_status: AttendanceStatus.Present }],
    };
    await load();
    expect(element.textContent).toContain('Attendance complete');
    expect(button('Move student').disabled).toBe(true);
    await change('attendance-participant-1', 'unmarked');
    expect(element.textContent).toContain('Attendance complete');
    button('Save attendance').click();
    http
      .expectOne('/api/v1/participants/participant-1/attendance')
      .flush({ ...saved, version: 2, participants: [participant()] });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resourceResponse(saved.lesson));
    await fixture.whenStable();
    expect(element.textContent).toContain('1 left to mark');
    expect(button('Move student').disabled).toBe(false);
    expect(element.textContent).toContain('Attendance saved. Payment has not changed.');
    http.expectNone((request: HttpRequest<unknown>): boolean =>
      /payment|receipt|credit/.test(request.url),
    );
  });

  it('moves across months into an unused exclusion, retaining the source and chain', async (): Promise<void> => {
    await load();
    await startMove();
    expect(element.textContent).toContain('No other confirmed lessons in this month');
    await change('destination-month', '2027-01');
    const targetLesson: ResourceLesson = {
      ...saved.lesson,
      id: 'lesson-2',
      title: 'January group',
      starts_at: '2027-01-05T01:00:00Z',
      ends_at: '2027-01-05T02:00:00Z',
      participant_count: 0,
    };
    listRequest().flush({ items: [targetLesson] });
    await fixture.whenStable();
    await change('destination-lesson', 'lesson-2');
    const targetParticipant: AttendanceParticipant = {
      ...participant(),
      id: 'participant-2',
      root_participant_id: 'participant-2',
      included: false,
      effective_included: false,
    };
    const target: AttendanceRoster = {
      lesson: targetLesson,
      version: 3,
      participants: [targetParticipant],
      history: [],
    };
    http.expectOne('/api/v1/lessons/lesson-2/attendance').flush(target);
    await fixture.whenStable();
    expect(button('Save move').disabled).toBe(false);
    button('Save move').click();
    const request: TestRequest = http.expectOne('/api/v1/participants/participant-1/move');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      target_lesson_id: 'lesson-2',
      target_version: 3,
    });
    const source: AttendanceRoster = {
      ...saved,
      version: 2,
      lesson: { ...saved.lesson, participant_count: 0 },
      participants: [
        {
          ...participant(),
          booking_status: BookingStatus.Moved,
          effective_included: false,
          moved_to_participant_id: 'participant-2',
          moved_to_lesson_id: 'lesson-2',
        },
      ],
      history: [
        {
          participant_id: 'participant-1',
          lesson_id: 'lesson-1',
          lesson_title: 'Adults group',
          starts_at: saved.lesson.starts_at,
          student_name: 'Ana',
          kind: ParticipationKind.Regular,
          participation_type_id: 'regular',
          participation_type_name: 'Regular',
          booking_status: BookingStatus.Moved,
          attendance_status: AttendanceStatus.Unmarked,
          root_participant_id: 'participant-1',
          previous_participant_id: null,
        },
        {
          participant_id: 'participant-2',
          lesson_id: 'lesson-2',
          lesson_title: 'January group',
          starts_at: targetLesson.starts_at,
          student_name: 'Ana',
          kind: ParticipationKind.Regular,
          participation_type_id: 'regular',
          participation_type_name: 'Regular',
          booking_status: BookingStatus.Booked,
          attendance_status: AttendanceStatus.Unmarked,
          root_participant_id: 'participant-1',
          previous_participant_id: 'participant-1',
        },
      ],
    };
    request.flush({ source, target });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resourceResponse(source.lesson));
    await fixture.whenStable();
    expect(element.textContent).toContain('Moved to another lesson');
    expect(element.textContent).toContain('original lesson');
    expect(element.textContent).toContain('January group');
    const history: NodeListOf<HTMLLIElement> = element.querySelectorAll('.history li');
    expect(history).toHaveLength(2);
    for (const entry of history) expect(entry.textContent).toContain('Regular');
    expect(
      element.querySelector<HTMLOptionElement>('#attendance-participant-1 option[value="present"]')
        ?.disabled,
    ).toBe(true);
    expect(pending).toBe(false);
  });

  it('rejects an occupied destination and preserves the move form on a failed save', async (): Promise<void> => {
    await load();
    button('Move student').click();
    const targetLesson: ResourceLesson = { ...saved.lesson, id: 'lesson-2' };
    listRequest().flush({ items: [saved.lesson, targetLesson] });
    await fixture.whenStable();
    await change('destination-lesson', 'lesson-2');
    http.expectOne('/api/v1/lessons/lesson-2/attendance').flush({ ...saved, lesson: targetLesson });
    await fixture.whenStable();
    expect(button('Save move').disabled).toBe(true);
    expect(element.textContent).toContain('already has an active booking or lesson history');
    await change('destination-lesson', 'lesson-2');
    http
      .expectOne('/api/v1/lessons/lesson-2/attendance')
      .flush({ ...saved, lesson: targetLesson, participants: [] });
    await fixture.whenStable();
    button('Save move').click();
    http
      .expectOne('/api/v1/participants/participant-1/move')
      .flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#destination-lesson')?.value).toBe('lesson-2');
    expect(button('Save move').disabled).toBe(false);
    expect(pending).toBe(true);
  });

  it('cancels obsolete destination reads when the month changes', async (): Promise<void> => {
    await load();
    button('Move student').click();
    const old: TestRequest = listRequest();
    await fixture.whenStable();
    await change('destination-month', '2027-02');
    expect(old.cancelled).toBe(true);
    listRequest().flush({ items: [] });
    await fixture.whenStable();
    expect(element.textContent).toContain('No other confirmed lessons in this month');
    expect(button('Save move').disabled).toBe(true);
  });

  it('edits a moved source note without changing attendance or losing the original booking', async (): Promise<void> => {
    saved = {
      ...saved,
      participants: [
        {
          ...participant(),
          attendance_status: AttendanceStatus.Absent,
          attendance_note: 'Original note',
          booking_status: BookingStatus.Moved,
          effective_included: false,
          moved_to_participant_id: 'participant-2',
          moved_to_lesson_id: 'lesson-2',
        },
      ],
    };
    await load();
    expect(element.textContent).toContain('Saved note: Original note');
    button('Edit note').click();
    await fixture.whenStable();
    await change('attendance-note', 'Corrected reason', 'input');
    button('Save attendance').click();
    const request: TestRequest = http.expectOne('/api/v1/participants/participant-1/attendance');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      attendance_status: 'absent',
      attendance_note: 'Corrected reason',
    });
    request.flush({
      ...saved,
      version: 2,
      participants: [{ ...saved.participants[0], attendance_note: 'Corrected reason' }],
    });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resourceResponse(saved.lesson));
    await fixture.whenStable();
    expect(element.textContent).toContain('Saved note: Corrected reason');
    expect(element.textContent).toContain('Moved to another lesson');
    expect(
      element.querySelector<HTMLOptionElement>('#attendance-participant-1 option[value="present"]')
        ?.disabled,
    ).toBe(true);
  });

  it('keeps excluded destination attendance notes from being overwritten by a move', async (): Promise<void> => {
    await load();
    button('Move student').click();
    const targetLesson: ResourceLesson = { ...saved.lesson, id: 'lesson-2' };
    listRequest().flush({ items: [targetLesson] });
    await fixture.whenStable();
    await change('destination-lesson', 'lesson-2');
    http.expectOne('/api/v1/lessons/lesson-2/attendance').flush({
      ...saved,
      lesson: targetLesson,
      participants: [
        {
          ...participant(),
          included: false,
          effective_included: false,
          attendance_note: 'Retained history',
        },
      ],
    });
    await fixture.whenStable();
    expect(button('Save move').disabled).toBe(true);
    expect(element.textContent).toContain('already has an active booking or lesson history');
  });

  it('offers a pristine excluded student for a late addition while preserving the saved exclusion until save', async (): Promise<void> => {
    saved = {
      ...saved,
      participants: [
        {
          ...participant(),
          student_id: 'student-2',
          student_name: 'Ben',
          included: false,
          effective_included: false,
        },
      ],
    };
    await load();
    button('Add participant').click();
    await fixture.whenStable();
    expect(
      element.querySelector<HTMLOptionElement>('#addition-student option[value="student-2"]')
        ?.textContent,
    ).toBe('Ben');
    await change('addition-student', 'student-2');
    expect(button('Save participant').disabled).toBe(false);
    expect(element.textContent).toContain('Excluded during monthly planning');
    button('Save participant').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/participants');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      student_id: 'student-2',
      kind: 'ad_hoc',
      participation_type_id: 'ad_hoc',
      fee_amount_minor: null,
    });
    request.flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.textContent).toContain('Excluded during monthly planning');
  });
});
