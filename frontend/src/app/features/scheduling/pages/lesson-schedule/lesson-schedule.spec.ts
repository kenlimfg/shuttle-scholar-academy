import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { signal, WritableSignal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';

import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';
import { AuthSession, DataMode, UserRole } from '../../../accounts/data-access/auth.models';
import { AuthService } from '../../../accounts/data-access/auth.service';
import { CurrencyFigures, LessonFigures } from '../../../reporting/data-access/reporting.models';
import { CalendarResponse } from '../../data-access/calendar.models';
import { LessonSchedule } from './lesson-schedule';

const lessonFigures: LessonFigures = {
  lesson_id: 'sample-lesson-001',
  title: 'Adult group',
  starts_at: '2026-12-05T01:00:00Z',
  local_date: '2026-12-05',
  participant_count: 6,
  currency: 'SGD',
  attributable_income_minor: 18000,
  confirmed_resource_cost_minor: 5000,
  manual_lesson_cost_minor: 1000,
  estimated_profit_minor: 12000,
  proposed_resource_cost_minor: 2000,
  unknown_confirmed_cost_count: 0,
  unknown_proposed_cost_count: 0,
  unpriced_booking_count: 0,
};
const dayFigures: CurrencyFigures = {
  ...lessonFigures,
  cash_received_minor: 5000,
  outstanding_fees_minor: 13000,
  unused_credits_minor: 0,
  general_expense_minor: 0,
};
const sampleResponse: CalendarResponse = {
  month: '2026-12',
  today: '2026-12-11',
  plan_status: null,
  data_mode: DataMode.Sample,
  business_timezone: 'Asia/Singapore',
  lesson_count: 1,
  lessons: [
    {
      id: 'sample-lesson-001',
      title: 'Adult group',
      starts_at: '2026-12-05T01:00:00Z',
      ends_at: '2026-12-05T02:00:00Z',
      venue_name: 'Sample Sports Hall',
      participant_count: 6,
      local_date: '2026-12-05',
      time_zone: 'Asia/Singapore',
      workflow_month: '2026-12',
      coach_names: ['Mei Lin'],
      court_names: ['Court 1'],
      courts_short: 1,
      coaches_short: 0,
      figures: [lessonFigures],
    },
  ],
  days: [{ date: '2026-12-05', lesson_count: 1, participant_count: 6, figures: [dayFigures] }],
};
const ownerSession: AuthSession = {
  user: {
    id: 'owner',
    email: 'owner@example.test',
    display_name: 'Owner',
    business_id: 'academy',
    role: UserRole.Owner,
  },
  csrf_token: 'csrf',
  data_mode: DataMode.Sample,
};

describe('Lesson schedule', (): void => {
  let fixture: ComponentFixture<LessonSchedule>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let session: WritableSignal<AuthSession | null>;
  let navigation: WorkspaceNavigation;

  beforeAll((): void => {
    Object.defineProperties(HTMLDialogElement.prototype, {
      showModal: {
        configurable: true,
        value: function showModal(this: HTMLDialogElement): void {
          this.open = true;
        },
      },
      close: {
        configurable: true,
        value: function close(this: HTMLDialogElement): void {
          this.open = false;
        },
      },
    });
  });

  beforeEach((): void => {
    session = signal(ownerSession);
    TestBed.configureTestingModule({
      imports: [LessonSchedule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { session } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    navigation = TestBed.inject(WorkspaceNavigation);
    fixture = TestBed.createComponent(LessonSchedule);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach((): void => {
    http.verify();
  });

  function expectCalendarRequest(month?: string): TestRequest {
    const request: TestRequest = http.expectOne(
      month ? `/api/v1/calendar?month=${month}` : '/api/v1/calendar',
    );
    expect(request.request.method).toBe('GET');
    return request;
  }

  function renderedText(): string {
    return element.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  }

  function button(text: string, container: HTMLElement = element): HTMLButtonElement {
    const match: HTMLButtonElement | undefined = Array.from(
      container.querySelectorAll('button'),
    ).find((entry: HTMLButtonElement): boolean => entry.textContent?.trim() === text);
    if (!match) throw new Error(`Button not found: ${text}`);
    return match;
  }

  async function load(response: CalendarResponse = sampleResponse): Promise<void> {
    expectCalendarRequest().flush(response);
    await fixture.whenStable();
  }

  async function openDay(date: string = '2026-12-05'): Promise<HTMLElement> {
    const opener: HTMLButtonElement | null = element.querySelector(`[data-date="${date}"]`);
    if (!opener) throw new Error(`Missing day button: ${date}`);
    opener.focus();
    opener.click();
    await fixture.whenStable();
    const dialog: HTMLElement | null = element.querySelector('.day-open .day-panel');
    if (!dialog) throw new Error(`Day view did not open: ${date}`);
    return dialog;
  }

  it('uses the server current business month and announces loading', async (): Promise<void> => {
    expect(element.querySelector('[role="status"]')?.textContent).toContain('Loading lessons');
    expect(element.querySelector('article')).toBeNull();
    await load();
    expect(element.querySelector('[role="status"]')).toBeNull();
    expect(element.querySelector<HTMLInputElement>('#schedule-month')?.value).toBe('2026-12');
    expect(navigation.calendarMonth()).toBe('2026-12');
    expect(element.querySelectorAll('button[data-date]')).toHaveLength(31);
    expect(element.querySelectorAll('.current-week')).toHaveLength(7);
    expect(element.querySelector('[aria-current="date"]')?.getAttribute('data-date')).toBe(
      '2026-12-11',
    );
  });

  it('renders lesson times, venue, headcount and separate income, cost and profit estimates', async (): Promise<void> => {
    await load();
    expect(element.querySelector('article')).toBeNull();
    const cell: HTMLElement | null = element.querySelector('[data-date="2026-12-05"]');
    expect(cell?.textContent).toContain('1 lesson');
    expect(cell?.textContent).not.toContain('Adult group');
    expect(cell?.getAttribute('aria-label')).toContain('needs a court or coach');
    const dialog: HTMLElement = await openDay();
    const card: HTMLElement | null = dialog.querySelector('article');
    expect(card?.getAttribute('aria-labelledby')).toBe('lesson-title-sample-lesson-001');
    expect(card?.textContent).toContain('Sample Sports Hall');
    expect(card?.textContent).toContain('6 students');
    expect(dialog.querySelector('h2')?.textContent).toMatch(/Saturday,? 5 December 2026/);
    expect(dialog.textContent?.match(/Saturday,? 5 December 2026/g)).toHaveLength(1);
    expect(card?.textContent).toMatch(/9:00\s*am/);
    expect(card?.textContent).toMatch(/10:00\s*am/);
    expect(element.querySelector('.zone')?.textContent).toContain('Singapore Standard Time');
    expect(card?.querySelector<HTMLDetailsElement>('details')?.open).toBe(false);
    expect(card?.textContent).toContain('SGD 180.00');
    expect(card?.textContent).toContain('SGD 60.00');
    expect(card?.textContent).toContain('SGD 120.00');
    expect(card?.textContent).toContain('Proposed costs excluded: SGD 20.00');
  });

  it('uses each lesson saved timezone and local date when the business timezone differs', async (): Promise<void> => {
    await load({
      ...sampleResponse,
      lessons: [
        {
          ...sampleResponse.lessons[0],
          time_zone: 'America/Los_Angeles',
          local_date: '2026-12-04',
        },
      ],
      days: [{ ...sampleResponse.days[0], date: '2026-12-04' }],
    });
    const dialog: HTMLElement = await openDay('2026-12-04');
    const card: HTMLElement | null = dialog.querySelector('article');
    expect(dialog.querySelector('h2')?.textContent).toMatch(/Friday,? 4 December 2026/);
    expect(card?.textContent).toMatch(/5:00\s*pm/);
    expect(card?.textContent).toMatch(/6:00\s*pm/);
    expect(card?.textContent).toContain('Pacific Standard Time');
  });

  it('returns to the month grid if planning changed months while another day was open', async (): Promise<void> => {
    await load();
    await openDay();
    fixture.destroy();
    navigation.calendarMonth.set('2027-01');
    fixture = TestBed.createComponent(LessonSchedule);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    expectCalendarRequest('2027-01').flush({
      ...sampleResponse,
      month: '2027-01',
      lessons: [],
      days: [],
      lesson_count: 0,
    });
    await fixture.whenStable();
    expect(element.querySelector('.calendar-layout')?.classList.contains('day-open')).toBe(false);
    expect(navigation.calendarDay()).toBeNull();
    expect(element.querySelector('[data-date="2027-01-01"]')?.getAttribute('aria-pressed')).toBe(
      'true',
    );
  });

  it('keeps an unassigned venue visible without inventing a location', async (): Promise<void> => {
    await load({
      ...sampleResponse,
      lessons: [{ ...sampleResponse.lessons[0], venue_name: null }],
    });
    const dialog: HTMLElement = await openDay();
    expect(dialog.querySelector('article')?.textContent).toContain('Venue not set');
    expect(renderedText()).not.toContain('Sample Sports Hall');
  });

  it('shows an empty selected month without fallback lessons', async (): Promise<void> => {
    await load({ ...sampleResponse, lesson_count: 0, lessons: [], days: [] });
    expect(element.querySelector('.day-panel')?.textContent).toContain('No lessons scheduled');
    expect(element.querySelector('article')).toBeNull();
    expect(element.querySelectorAll('.day-button')).toHaveLength(31);
    expect(renderedText()).not.toContain('Add student');
    button('Plan December').click();
    expect(navigation.planningMonth()).toBe('2026-12');
    expect(navigation.request()?.view).toBe(WorkspaceView.MonthlyPlanning);
  });

  it('shows figures for the selected day and returns focus to the calendar on close', async (): Promise<void> => {
    await load();
    const dialog: HTMLElement = await openDay();
    const summary: HTMLDetailsElement | null = dialog.querySelector('.day-finances');
    expect(summary?.querySelector('summary')?.textContent?.trim()).toBe('Day finances');
    expect(summary?.open).toBe(false);
    expect(dialog.querySelector('.day-counts')?.textContent).toContain('1 lesson');
    expect(summary?.textContent).toContain('SGD 120.00');
    expect(summary?.textContent).toContain('Cash received SGD 50.00');
    expect(summary?.textContent).toContain('Outstanding fees SGD 130.00');
    expect(summary?.textContent).toContain('General monthly expenses are excluded');
    expect(element.querySelector('[data-date="2026-12-05"]')?.getAttribute('aria-pressed')).toBe(
      'true',
    );
    const close: HTMLButtonElement = button('← Back to calendar', dialog);
    close.focus();
    close.click();
    await fixture.whenStable();
    expect(element.querySelector('dialog')).toBeNull();
    expect(navigation.calendarDay()).toBe('2026-12-05');
    expect(navigation.calendarDayOpen()).toBe(false);
    expect(element.querySelector('.day-open')).toBeNull();
    const emptyDay: HTMLElement = await openDay('2026-12-06');
    expect(emptyDay.querySelector('article')).toBeNull();
    expect(emptyDay.textContent).toContain('No lessons scheduled');
  });

  it('preserves separate currencies and incomplete figures without treating unknown costs as zero', async (): Promise<void> => {
    const incomplete: LessonFigures = {
      ...lessonFigures,
      estimated_profit_minor: null,
      unknown_confirmed_cost_count: 1,
      unknown_proposed_cost_count: 2,
      unpriced_booking_count: 1,
    };
    await load({
      ...sampleResponse,
      lessons: [
        {
          ...sampleResponse.lessons[0],
          figures: [incomplete, { ...lessonFigures, currency: 'USD' }],
        },
      ],
    });
    const dialog: HTMLElement = await openDay();
    const card: HTMLElement | null = dialog.querySelector('article');
    expect(card?.textContent).toContain('Known costs');
    expect(card?.textContent).toContain('Estimated profit Incomplete');
    expect(card?.textContent).toContain('1 confirmed costs and 1 booking prices are unknown');
    expect(card?.textContent).toContain('SGD 20.00 known, 2 unknown');
    expect(card?.textContent).toContain('USD 120.00');
  });

  it('shows unavailable legacy lesson and mixed-day figures without false zero values', async (): Promise<void> => {
    await load({
      ...sampleResponse,
      lessons: [{ ...sampleResponse.lessons[0], figures: null, workflow_month: null }],
      days: [{ ...sampleResponse.days[0], figures: null }],
    });
    const dialog: HTMLElement = await openDay();
    const card: HTMLElement | null = dialog.querySelector('article');
    expect(dialog.textContent).not.toContain('SGD 0.00');
    expect(dialog.textContent).toContain('Figures unavailable for this day');
    expect(card?.textContent).toContain('Figures unavailable for this lesson');
    expect(card?.textContent).toContain('read-only');
    expect(card?.querySelector('button')).toBeNull();
  });

  it('opens owner actions directly for the chosen card and its saved workflow month', async (): Promise<void> => {
    await load({
      ...sampleResponse,
      lesson_count: 2,
      lessons: [
        sampleResponse.lessons[0],
        {
          ...sampleResponse.lessons[0],
          id: 'second-lesson',
          title: 'Evening group',
          workflow_month: '2026-11',
        },
      ],
      days: [{ ...sampleResponse.days[0], lesson_count: 2, participant_count: 12 }],
    });
    const dialog: HTMLElement = await openDay();
    const card: HTMLElement | null = dialog.querySelector(
      'article[data-lesson-id="second-lesson"]',
    );
    if (!card) throw new Error('Second lesson card not found');
    expect(card.textContent).toContain('Mei Lin');
    button('Billing', card).click();
    expect(navigation.request()).toEqual({
      view: WorkspaceView.Billing,
      lesson: { month: '2026-11', lessonId: 'second-lesson' },
    });
    button('Lesson resources', card).click();
    expect(navigation.request()).toEqual({
      view: WorkspaceView.LessonResources,
      lesson: { month: '2026-11', lessonId: 'second-lesson' },
    });
  });

  it('opens the flagged lesson assignments inside the calendar', async (): Promise<void> => {
    await load();
    const day: HTMLElement = await openDay();
    button('⚠︎ Needs 1 more court ›', day).click();
    await fixture.whenStable();
    expect(day.querySelector('app-calendar-assignments')).not.toBeNull();
    expect(navigation.request()).toBeNull();
    http
      .expectOne('/api/v1/lessons/sample-lesson-001/confirmed-resources?kind=court')
      .flush(null, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(day.querySelector('[role="alert"]')).not.toBeNull();
  });

  it('opens the in-schedule addition flow without navigating to Students', async (): Promise<void> => {
    await load();
    const opener: HTMLButtonElement = button('Add student');
    opener.focus();
    opener.click();
    await fixture.whenStable();
    expect(element.querySelector('dialog h2')?.textContent?.trim()).toBe('Add student to a lesson');
    expect(element.querySelector('#quick-lesson')).not.toBeNull();
    expect(navigation.request()).toBeNull();
    element.querySelector('dialog')?.dispatchEvent(new Event('cancel', { cancelable: true }));
    await fixture.whenStable();
    expect(element.querySelector('dialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it('retries an uncertain one-date lesson creation using the original date, roster and request ID', async (): Promise<void> => {
    await load();
    let pending: boolean = false;
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): void => {
      pending = value;
    });
    const day: HTMLElement = await openDay('2026-12-07');
    button('Add lesson', day).click();
    await fixture.whenStable();
    for (const [path, items] of Object.entries({
      'recurring-slots': [
        {
          id: 'regular',
          name: 'Juniors',
          usual_coach_ids: ['teaching-coach'],
          class_type_id: 'junior',
          venue_id: 'hall',
          start_time: '15:30',
          duration_minutes: 60,
        },
      ],
      'class-types': [{ id: 'junior', name: 'Junior group' }],
      venues: [{ id: 'hall', name: 'Sports hall' }],
      students: [{ id: 'maya', name: 'Maya', recurring_slot_ids: ['regular'] }],
      coaches: [{ id: 'teaching-coach', name: 'Regular teacher' }],
    })) {
      http.expectOne('/api/v1/' + path + '?include_inactive=false').flush({ items });
    }
    await fixture.whenStable();
    const select: HTMLSelectElement = element.querySelector('app-dated-lesson-editor select')!;
    select.value = 'regular';
    select.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(pending).toBe(true);
    const form: HTMLFormElement = element.querySelector('app-dated-lesson-editor form')!;
    form.dispatchEvent(new Event('submit', { cancelable: true }));
    const first: TestRequest = http.expectOne('/api/v1/monthly-plans/2026-12/lessons');
    expect(first.request.body).toMatchObject({
      request_id: expect.any(String),
      local_date: '2026-12-07',
      title: 'Juniors',
      start_time: '15:30',
      duration_minutes: 60,
      class_type_id: 'junior',
      venue_id: 'hall',
      student_ids: ['maya'],
      coach_ids: ['teaching-coach'],
    });
    first.error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(pending).toBe(true);
    expect(form.querySelector('fieldset')?.disabled).toBe(true);
    form.dispatchEvent(new Event('submit', { cancelable: true }));
    const retry: TestRequest = http.expectOne('/api/v1/monthly-plans/2026-12/lessons');
    expect(retry.request.body).toEqual(first.request.body);
    retry.flush({ id: 'created-lesson', local_date: '2026-12-07' });
    expectCalendarRequest('2026-12').flush(sampleResponse);
    await fixture.whenStable();
    expect(element.querySelector('dialog')).toBeNull();
    expect(navigation.calendarDay()).toBe('2026-12-07');
    expect(pending).toBe(false);
  });

  it('lets coaches inspect details without owner actions or financial placeholders', async (): Promise<void> => {
    session.set({ ...ownerSession, user: { ...ownerSession.user, role: UserRole.Coach } });
    await load({
      ...sampleResponse,
      lessons: [{ ...sampleResponse.lessons[0], figures: null }],
      days: [{ ...sampleResponse.days[0], figures: null }],
    });
    const dialog: HTMLElement = await openDay();
    expect(renderedText()).not.toContain('Add student');
    expect(renderedText()).not.toContain('Figures unavailable');
    expect(dialog.querySelector('details')).toBeNull();
    expect(renderedText()).not.toContain('Show daily profit');
    expect(dialog.textContent).toContain('6 students');
    expect(dialog.querySelector('article button')).toBeNull();
    expect(dialog.querySelector('article')?.textContent).toContain('Sample Sports Hall');
  });

  it('moves across December and January and refreshes the selected month', async (): Promise<void> => {
    await load();
    button('›').click();
    expectCalendarRequest('2027-01').flush({
      ...sampleResponse,
      month: '2027-01',
      lesson_count: 0,
      lessons: [],
      days: [],
    });
    await fixture.whenStable();
    expect(renderedText()).toContain('January 2027');
    button('‹').click();
    expectCalendarRequest('2026-12').flush(sampleResponse);
    await fixture.whenStable();
    button('Refresh calendar').click();
    expectCalendarRequest('2026-12').flush(sampleResponse);
    await fixture.whenStable();
    expect(navigation.calendarMonth()).toBe('2026-12');
  });

  it('validates month input and renders leap-day dates', async (): Promise<void> => {
    await load();
    const input: HTMLInputElement = element.querySelector<HTMLInputElement>('#schedule-month')!;
    input.value = '';
    input.dispatchEvent(new Event('change'));
    expect(input.value).toBe('2026-12');
    http.expectNone('/api/v1/calendar?month=');
    input.value = '2028-02';
    input.dispatchEvent(new Event('change'));
    expectCalendarRequest('2028-02').flush({ ...sampleResponse, month: '2028-02' });
    await fixture.whenStable();
    expect(element.querySelector('[data-date="2028-02-29"]')).not.toBeNull();
    expect(element.querySelector('[data-date="2028-02-30"]')).toBeNull();
  });

  it('restores the last calendar month when returning from another workspace', async (): Promise<void> => {
    await load();
    fixture.destroy();
    fixture = TestBed.createComponent(LessonSchedule);
    element = fixture.nativeElement as HTMLElement;
    expectCalendarRequest('2026-12').flush(sampleResponse);
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#schedule-month')?.value).toBe('2026-12');
  });

  it('offers retry after failure and retains the requested month', async (): Promise<void> => {
    await load();
    button('›').click();
    expectCalendarRequest('2027-01').flush('Unavailable', {
      status: 503,
      statusText: 'Service Unavailable',
    });
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to load lessons',
    );
    expect(element.querySelector('article')).toBeNull();
    button('Retry').click();
    fixture.detectChanges();
    expect(element.querySelector('[role="status"]')?.textContent).toContain('Loading lessons');
    expectCalendarRequest('2027-01').flush({
      ...sampleResponse,
      month: '2027-01',
      lesson_count: 0,
      lessons: [],
      days: [],
    });
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')).toBeNull();
  });

  it('reports a connection failure without invented lesson data', async (): Promise<void> => {
    expectCalendarRequest().error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to load lessons',
    );
    expect(element.querySelector('article')).toBeNull();
  });
});
