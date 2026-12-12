import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';
import { BillingFrequency, FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import {
  MonthlyPlan,
  MonthlyPlanStatus,
  PlannedLesson,
  PlannedParticipant,
  PlanningErrorCode,
} from '../../data-access/monthly-plan.models';
import { MonthlyPlanning } from './monthly-planning';

const ana: PlannedParticipant = {
  id: 'participant-ana',
  student_id: 'student-ana',
  student_name: 'Ana',
  billing_frequency: BillingFrequency.Monthly,
  source_active: true,
  included: true,
  effective_included: true,
  is_regular_enrolment: true,
  reply_confirmed: false,
};
const ben: PlannedParticipant = {
  id: 'participant-ben',
  student_id: 'student-ben',
  student_name: 'Ben',
  billing_frequency: BillingFrequency.Monthly,
  source_active: true,
  included: true,
  effective_included: true,
  is_regular_enrolment: true,
  reply_confirmed: false,
};
const lesson: PlannedLesson = {
  id: 'lesson-1',
  title: 'Saturday adults',
  recurring_slot_id: 'slot-1',
  local_date: '2026-12-05',
  starts_at: '2026-12-05T01:00:00Z',
  ends_at: '2026-12-05T02:00:00Z',
  venue_name: null,
  class_type_name: 'Adults',
  fee_amount_minor: null,
  fee_unit: RateUnit.Lesson,
  fee_scope: FeeScope.Student,
  players_per_court: null,
  players_per_coach: 6,
  source_active: true,
  is_closed: false,
  participant_count: 2,
  participants: [ana, ben],
};
const draft: MonthlyPlan = {
  id: 'plan-1',
  month: '2026-12',
  version: 1,
  status: MonthlyPlanStatus.Draft,
  business_timezone: 'Asia/Singapore',
  currency: 'SGD',
  created_at: '2026-11-28T01:00:00Z',
  updated_at: '2026-11-28T01:00:00Z',
  lessons: [lesson],
  carried_lessons: [],
};

describe('Monthly planning', (): void => {
  let fixture: ComponentFixture<MonthlyPlanning>;
  let http: HttpTestingController;
  let element: HTMLElement;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [MonthlyPlanning],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(MonthlyPlanning);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    const initialRequest: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean =>
        request.method === 'GET' && request.url.startsWith('/api/v1/monthly-plans/'),
    );
    initialRequest.flush({ detail: 'Not prepared' }, { status: 404, statusText: 'Not Found' });
    fixture.detectChanges();
    setInput('#planning-month', '2026-12');
  });

  afterEach((): void => {
    http.verify();
  });

  function setInput(selector: string, value: string): void {
    const input: HTMLInputElement = element.querySelector<HTMLInputElement>(selector)!;
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    fixture.detectChanges();
  }

  function checkbox(id: string): HTMLInputElement {
    return element.querySelector<HTMLInputElement>(`#participant-${id}`)!;
  }

  function setIncluded(id: string, included: boolean): void {
    const input: HTMLInputElement = checkbox(id);
    input.checked = included;
    input.dispatchEvent(new Event('change', { bubbles: true }));
    fixture.detectChanges();
  }

  function button(name: string): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((candidate: HTMLButtonElement): boolean => candidate.textContent?.trim() === name);
    expect(result, `Expected button: ${name}`).toBeDefined();
    return result!;
  }

  function request(suffix: string = '', method: string = 'GET'): TestRequest {
    const result: TestRequest = http.expectOne(`/api/v1/monthly-plans/2026-12${suffix}`);
    expect(result.request.method).toBe(method);
    return result;
  }

  function confirmWithPendingReplies(): void {
    const dialog: HTMLDialogElement = element.querySelector<HTMLDialogElement>('.reply-dialog')!;
    dialog.showModal = (): void => {
      dialog.open = true;
    };
    dialog.close = (): void => {
      dialog.open = false;
    };
    button('Confirm December').click();
    expect(dialog.open).toBe(true);
    http.expectNone('/api/v1/monthly-plans/2026-12/confirm');
    button('Confirm anyway').click();
    expect(dialog.open).toBe(false);
  }

  function text(): string {
    return element.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  }

  it('autosaves an exception without treating selected dates as a reply', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    const field: HTMLInputElement = element.querySelector('.reply-student input')!;
    field.click();
    await new Promise<void>((resolve): void => {
      setTimeout(resolve, 400);
    });
    const save: TestRequest = request('/selections', 'PUT');
    expect(save.request.body.selections).toEqual([
      { lesson_id: lesson.id, student_id: ana.student_id, included: false },
    ]);
    save.flush({
      ...draft,
      version: 2,
      lessons: [
        { ...lesson, participants: [{ ...ana, included: false, effective_included: false }, ben] },
      ],
    });
    await fixture.whenStable();
    expect(text()).toContain('1 awaiting reply');
    button('Confirm listed dates').click();
    const reply: TestRequest = request('/replies', 'PUT');
    expect(reply.request.body).toMatchObject({
      version: 2,
      recurring_slot_id: lesson.recurring_slot_id,
      student_id: ana.student_id,
      confirmed: true,
    });
    reply.flush({
      ...draft,
      version: 3,
      lessons: [
        {
          ...lesson,
          participants: [
            { ...ana, reply_confirmed: true, included: false, effective_included: false },
            ben,
          ],
        },
      ],
    });
    await fixture.whenStable();
    expect(text()).toContain('1 confirmed · 1 awaiting reply');
  });

  it('prepares a missing month once, then requires an explicit versioned rebuild', async (): Promise<void> => {
    request().flush({ detail: 'Not prepared' }, { status: 404, statusText: 'Not Found' });
    await fixture.whenStable();
    expect(text()).toContain('Month not prepared');
    button('Prepare draft').click();
    fixture.detectChanges();
    expect(button('Prepare draft').disabled).toBe(true);
    const generate: TestRequest = request('/generate', 'POST');
    expect(generate.request.body as unknown).toEqual({ version: null });
    generate.flush(draft);
    await fixture.whenStable();
    expect(text()).toContain('Saturday adults');
    http.expectNone('/api/v1/monthly-plans/2026-12/generate');
    button('Rebuild from current defaults').click();
    const rebuild: TestRequest = request('/generate', 'POST');
    expect(rebuild.request.body as unknown).toEqual({ version: 1 });
    rebuild.flush({ ...draft, version: 2 });
    await fixture.whenStable();
    expect(text()).toContain('Saved exclusions have been kept');
    expect(text()).toContain('2 awaiting reply');
    expect(text()).toContain('Confirm listed dates');
  });

  it('keeps the last valid month for Lesson resources when the planning month is cleared', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    setInput('#planning-month', '');
    await fixture.whenStable();
    expect(text()).toContain('Choose a valid month.');
    expect(TestBed.inject(WorkspaceNavigation).planningMonth()).toBe('2026-12');
  });

  it('saves a pending student’s exact late dates together with their reply', async (): Promise<void> => {
    const first: PlannedLesson = {
      ...lesson,
      participants: [{ ...ana, late_selection_editable: true }],
    };
    const second: PlannedLesson = {
      ...first,
      id: 'lesson-2',
      local_date: '2026-12-12',
      participants: [{ ...ana, id: 'ana-2', late_selection_editable: true }],
    };
    const published: MonthlyPlan = {
      ...draft,
      status: MonthlyPlanStatus.Confirmed,
      lessons: [first, second],
    };
    request().flush(published);
    await fixture.whenStable();
    const dates: NodeListOf<HTMLInputElement> = element.querySelectorAll('.reply-student input');
    expect(dates[0].disabled).toBe(false);
    dates[0].click();
    fixture.detectChanges();
    http.expectNone('/api/v1/monthly-plans/2026-12/selections');
    button('Confirm listed dates').click();
    const save: TestRequest = request('/replies', 'PUT');
    expect(save.request.body).toMatchObject({
      student_id: ana.student_id,
      confirmed: true,
      expected_lesson_ids: ['lesson-2'],
    });
    save.flush({
      ...published,
      version: 2,
      lessons: [
        {
          ...first,
          participants: [
            { ...ana, included: false, effective_included: false, reply_confirmed: true },
          ],
        },
        {
          ...second,
          participants: [
            { ...second.participants[0], reply_confirmed: true, late_selection_editable: false },
          ],
        },
      ],
    });
    await fixture.whenStable();
    expect(text()).toContain('1 confirmed');
    expect(element.querySelector<HTMLInputElement>('.reply-student input')?.checked).toBe(false);
  });

  it('opens resource planning for a saved lesson and blocks leaving with unsaved selections', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    setIncluded(ana.id, false);
    expect(button('Arrange resources').disabled).toBe(true);
    button('Arrange resources').dispatchEvent(new Event('click'));
    expect(navigation.request()).toBeNull();
    button('Discard selection changes').click();
    await fixture.whenStable();
    button('Arrange resources').click();
    expect(navigation.request()).toEqual({
      view: WorkspaceView.LessonResources,
      lesson: { month: '2026-12', lessonId: 'lesson-1' },
    });
    expect(navigation.planningMonth()).toBe('2026-12');
  });

  it('renders unknown values truthfully and uses the response timezone for dates and times', async (): Promise<void> => {
    request().flush({ ...draft, business_timezone: 'America/Los_Angeles' });
    await fixture.whenStable();
    expect(text()).toContain('Venue not set');
    expect(text()).toContain('Fee not set');
    expect(text()).toContain('Court capacity not set');
    expect(text()).toContain('6 players per coach');
    expect(text()).toContain('Pacific Standard Time');
    expect(text()).toMatch(/Friday,? 4 December 2026/);
    expect(text()).toMatch(/5:00\s*pm/);
    expect(text()).not.toContain('SGD 0.00');
  });

  it('saves only changed student dates as a versioned batch and blocks competing actions', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    setIncluded(ana.id, false);
    expect(button('Confirm December').disabled).toBe(true);
    expect(button('Rebuild from current defaults').disabled).toBe(true);
    expect(element.querySelector('form fieldset')?.hasAttribute('disabled')).toBe(true);
    expect(text()).toContain('1 included (unsaved)');
    button('Save selections').click();
    const save: TestRequest = request('/selections', 'PUT');
    expect(save.request.body as unknown).toEqual({
      version: 1,
      selections: [{ lesson_id: lesson.id, student_id: ana.student_id, included: false }],
    });
    save.flush({
      ...draft,
      version: 2,
      lessons: [
        {
          ...lesson,
          participant_count: 1,
          participants: [{ ...ana, included: false, effective_included: false }, ben],
        },
      ],
    });
    await fixture.whenStable();
    expect(checkbox(ana.id).checked).toBe(false);
    expect(checkbox(ben.id).checked).toBe(true);
    expect(button('Confirm December').disabled).toBe(false);
    expect(text()).not.toContain('Student date changes are not saved yet');
  });

  it('closes and reopens a class range without reselecting excluded students', async (): Promise<void> => {
    const excludedAna: PlannedParticipant = { ...ana, included: false, effective_included: false };
    const reviewedLesson: PlannedLesson = {
      ...lesson,
      participant_count: 1,
      participants: [excludedAna, ben],
    };
    request().flush({ ...draft, lessons: [reviewedLesson] });
    await fixture.whenStable();
    setInput('#closure-start', '2026-12-05');
    setInput('#closure-end', '2026-12-06');
    const classSelect: HTMLSelectElement =
      element.querySelector<HTMLSelectElement>('#closure-class')!;
    classSelect.value = lesson.recurring_slot_id;
    classSelect.dispatchEvent(new Event('change', { bubbles: true }));
    button('Close dates').click();
    const close: TestRequest = request('/closures', 'PUT');
    expect(close.request.body as unknown).toEqual({
      version: 1,
      start_date: '2026-12-05',
      end_date: '2026-12-06',
      recurring_slot_id: lesson.recurring_slot_id,
      closed: true,
    });
    close.flush({
      ...draft,
      version: 2,
      lessons: [
        {
          ...reviewedLesson,
          is_closed: true,
          participant_count: 0,
          participants: [excludedAna, { ...ben, effective_included: false }],
        },
      ],
    });
    await fixture.whenStable();
    expect(checkbox(ana.id).checked).toBe(false);
    expect(checkbox(ben.id).checked).toBe(true);
    expect(text()).toContain('0 included');
    button('Reopen dates').click();
    const reopen: TestRequest = request('/closures', 'PUT');
    expect(reopen.request.body as unknown).toEqual({
      version: 2,
      start_date: '2026-12-05',
      end_date: '2026-12-06',
      recurring_slot_id: lesson.recurring_slot_id,
      closed: false,
    });
    reopen.flush({ ...draft, version: 3, lessons: [reviewedLesson] });
    await fixture.whenStable();
    expect(checkbox(ana.id).checked).toBe(false);
    expect(checkbox(ben.id).checked).toBe(true);
    expect(text()).toContain('1 included');
  });

  it('validates date ranges before writing and sends null for all classes', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    setInput('#closure-start', '2026-12-20');
    setInput('#closure-end', '2026-12-05');
    button('Close dates').click();
    fixture.detectChanges();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'end on or after the start',
    );
    http.expectNone('/api/v1/monthly-plans/2026-12/closures');
    setInput('#closure-start', '2026-11-30');
    button('Close dates').click();
    http.expectNone('/api/v1/monthly-plans/2026-12/closures');
    setInput('#closure-start', '2026-12-01');
    button('Close dates').click();
    const close: TestRequest = request('/closures', 'PUT');
    expect(close.request.body as unknown).toEqual({
      version: 1,
      start_date: '2026-12-01',
      end_date: '2026-12-05',
      recurring_slot_id: null,
      closed: true,
    });
    close.flush({ ...draft, version: 2 });
    await fixture.whenStable();
  });

  it('preserves pending choices and date settings after a stale write until explicit reload', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    setInput('#closure-start', '2026-12-20');
    setInput('#closure-end', '2026-12-25');
    setIncluded(ana.id, false);
    button('Save selections').click();
    request('/selections', 'PUT').flush(
      { detail: 'Stale version', code: PlanningErrorCode.StaleVersion },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(checkbox(ana.id).checked).toBe(false);
    expect(element.querySelector<HTMLInputElement>('#closure-start')?.value).toBe('2026-12-20');
    expect(button('Save selections').disabled).toBe(true);
    expect(button('Confirm December').disabled).toBe(true);
    expect(text()).toContain('Reloading replaces your unsaved student selections');
    button('Reload latest').click();
    request().flush({ ...draft, version: 4 });
    await fixture.whenStable();
    expect(checkbox(ana.id).checked).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#closure-start')?.value).toBe('2026-12-20');
    confirmWithPendingReplies();
    const confirm: TestRequest = request('/confirm', 'POST');
    expect(confirm.request.body as unknown).toEqual({ version: 4 });
    confirm.flush({ ...draft, version: 5, status: MonthlyPlanStatus.Confirmed });
    await fixture.whenStable();
  });

  it('does not classify other conflicts as stale or discard pending selections', async (): Promise<void> => {
    request().flush(draft);
    await fixture.whenStable();
    setIncluded(ana.id, false);
    button('Save selections').click();
    request('/selections', 'PUT').flush(
      { detail: 'This draft cannot be edited.', code: PlanningErrorCode.Conflict },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'This draft cannot be edited.',
    );
    expect(text()).not.toContain('Reload latest');
    expect(checkbox(ana.id).checked).toBe(false);
    expect(button('Save selections').disabled).toBe(false);
    button('Discard selection changes').click();
    fixture.detectChanges();
    expect(checkbox(ana.id).checked).toBe(true);
  });

  it('freezes the confirmed snapshot and makes no further writes after confirmation', async (): Promise<void> => {
    request().flush({
      ...draft,
      lessons: [
        { ...lesson, fee_amount_minor: 0, fee_unit: RateUnit.Hour, fee_scope: FeeScope.Lesson },
      ],
    });
    await fixture.whenStable();
    expect(text()).toContain('SGD 0.00 · whole lesson · per hour');
    confirmWithPendingReplies();
    fixture.detectChanges();
    expect(button('Confirm December').disabled).toBe(true);
    expect(checkbox(ana.id).disabled).toBe(true);
    const confirm: TestRequest = request('/confirm', 'POST');
    expect(confirm.request.body as unknown).toEqual({ version: 1 });
    confirm.flush({ ...draft, version: 2, status: MonthlyPlanStatus.Confirmed });
    await fixture.whenStable();
    expect(text()).toContain('Confirmed');
    expect(text()).toContain('did not generate bills');
    expect(element.querySelector('form')).toBeNull();
    expect(button('Rebuild from current defaults').disabled).toBe(true);
    expect(checkbox(ana.id).disabled).toBe(true);
    button('Rebuild from current defaults').click();
    setIncluded(ana.id, false);
    expect(text()).not.toContain('Save selections');
    http.expectNone((outgoing: HttpRequest<unknown>): boolean => outgoing.method !== 'GET');
  });

  it('retains inactive occurrences for review without permitting edits to their selections', async (): Promise<void> => {
    const inactiveLesson: PlannedLesson = {
      ...lesson,
      id: 'lesson-inactive',
      title: 'Former class',
      source_active: false,
      participant_count: 0,
      participants: [{ ...ana, id: 'participant-inactive', effective_included: false }],
    };
    request().flush({ ...draft, lessons: [lesson, inactiveLesson] });
    await fixture.whenStable();
    expect(element.querySelectorAll('article')).toHaveLength(1);
    const toggle: HTMLInputElement =
      element.querySelector<HTMLInputElement>('.lesson-toolbar input')!;
    toggle.click();
    fixture.detectChanges();
    expect(element.querySelectorAll('article')).toHaveLength(2);
    expect(checkbox('participant-inactive').checked).toBe(true);
    expect(checkbox('participant-inactive').disabled).toBe(true);
    expect(text()).toContain('Inactive class; saved selection retained');
  });

  it('uses the active class name when later inactive dates retain an older name', async (): Promise<void> => {
    const currentLesson: PlannedLesson = {
      ...lesson,
      title: 'Sunday adults',
      local_date: '2026-12-27',
      starts_at: '2026-12-27T01:00:00Z',
      ends_at: '2026-12-27T02:00:00Z',
    };
    const formerLesson: PlannedLesson = {
      ...lesson,
      id: 'former-monday',
      title: 'Monday adults',
      local_date: '2026-12-28',
      starts_at: '2026-12-28T01:00:00Z',
      ends_at: '2026-12-28T02:00:00Z',
      source_active: false,
    };
    request().flush({ ...draft, lessons: [currentLesson, formerLesson] });
    await fixture.whenStable();

    const options: HTMLOptionElement[] = Array.from(
      element.querySelectorAll<HTMLOptionElement>('#closure-class option'),
    );
    expect(options.map((option: HTMLOptionElement): string => option.textContent ?? '')).toEqual([
      'All classes',
      'Sunday adults',
    ]);
    expect(options[1].value).toBe(lesson.recurring_slot_id);
  });

  it('cancels superseded reads so the latest selected month wins', async (): Promise<void> => {
    const december: TestRequest = request();
    setInput('#planning-month', '2027-01');
    expect(december.cancelled).toBe(true);
    const january: TestRequest = http.expectOne('/api/v1/monthly-plans/2027-01');
    setInput('#planning-month', '2027-02');
    expect(january.cancelled).toBe(true);
    http
      .expectOne('/api/v1/monthly-plans/2027-02')
      .flush({ ...draft, month: '2027-02', lessons: [] });
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#planning-month')?.value).toBe('2027-02');
    expect(element.querySelector<HTMLInputElement>('#closure-start')?.value).toBe('2027-02-01');
    expect(element.querySelector<HTMLInputElement>('#closure-end')?.value).toBe('2027-02-28');
    expect(text()).toContain('No active lesson dates');
  });

  it('offers a read retry after a server failure without treating it as an unprepared month', async (): Promise<void> => {
    request().flush('Unavailable', { status: 503, statusText: 'Service Unavailable' });
    await fixture.whenStable();
    expect(text()).not.toContain('Prepare draft');
    button('Retry').click();
    request().flush(draft);
    await fixture.whenStable();
    expect(text()).toContain('Saturday adults');
    expect(element.querySelector('[role="alert"]')).toBeNull();
  });

  it('shows current confirmed headcounts while retaining original planning selections after moves', async (): Promise<void> => {
    request().flush({
      ...draft,
      status: MonthlyPlanStatus.Confirmed,
      lessons: [
        {
          ...lesson,
          participant_count: 1,
          participants: [
            { ...ana, effective_included: false },
            { ...ben, included: false, effective_included: true },
          ],
        },
      ],
    });
    await fixture.whenStable();
    expect(text()).toContain('1 currently booked');
    expect(text()).toContain('No longer booked; planned selection retained');
    expect(text()).toContain('Added after confirmation; planned exclusion retained');
    expect(checkbox(ana.id).checked).toBe(true);
    expect(checkbox(ben.id).checked).toBe(false);
    expect(checkbox(ana.id).disabled).toBe(true);
  });
});
