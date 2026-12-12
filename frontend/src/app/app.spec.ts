import { HttpRequest, provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import {
  ComponentFixture,
  DeferBlockBehavior,
  DeferBlockFixture,
  DeferBlockState,
  TestBed,
} from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { App } from './app';
import { WorkspaceNavigation, WorkspaceView } from './workspace-navigation';
import {
  BillingFrequency,
  FeeScope,
  RateUnit,
} from './features/academy/data-access/catalog.models';
import { authInterceptor } from './features/accounts/data-access/auth.interceptor';
import { AuthSession, DataMode, UserRole } from './features/accounts/data-access/auth.models';
import { AuthService } from './features/accounts/data-access/auth.service';
import {
  MonthlyPlan,
  MonthlyPlanStatus,
  PlannedLesson,
  PlannedParticipant,
} from './features/planning/data-access/monthly-plan.models';
import { LessonResources as LessonResourcesResponse } from './features/planning/data-access/lesson-resource.models';
import { AttendanceRoster } from './features/attendance/data-access/attendance.models';
import { BillingResponse } from './features/billing/data-access/billing.models';

const ownerSession: AuthSession = {
  user: {
    id: 'owner-1',
    email: 'owner@example.test',
    display_name: 'Sample Owner',
    business_id: 'business-1',
    role: UserRole.Owner,
  },
  csrf_token: 'test-csrf-token',
  data_mode: DataMode.Sample,
};

describe('Monthly planning workspace navigation', (): void => {
  let fixture: ComponentFixture<App>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let currentPlan: MonthlyPlan;

  beforeEach(async (): Promise<void> => {
    TestBed.configureTestingModule({
      deferBlockBehavior: DeferBlockBehavior.Manual,
      imports: [App],
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(App);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Sample });
    http.expectOne('/api/v1/auth/session').flush(ownerSession);
    await fixture.whenStable();
    openMore();
    button('Monthly planning').click();
    fixture.detectChanges();
    const request: TestRequest = expectPlanRead();
    const month: string = request.request.url.slice('/api/v1/monthly-plans/'.length);
    currentPlan = createPlan(month);
    request.flush(currentPlan);
    await fixture.whenStable();
  });

  afterEach((): void => http.verify());

  function createPlan(month: string): MonthlyPlan {
    const participant: PlannedParticipant = {
      id: 'participant-1',
      student_id: 'student-1',
      student_name: 'Ana',
      billing_frequency: BillingFrequency.Monthly,
      source_active: true,
      included: true,
      effective_included: true,
      reply_confirmed: true,
      is_regular_enrolment: true,
    };
    const lesson: PlannedLesson = {
      id: 'lesson-1',
      title: 'Group lesson',
      recurring_slot_id: 'slot-1',
      local_date: `${month}-05`,
      starts_at: `${month}-05T01:00:00Z`,
      ends_at: `${month}-05T02:00:00Z`,
      venue_name: null,
      class_type_name: 'Adults',
      fee_amount_minor: null,
      fee_unit: RateUnit.Lesson,
      fee_scope: FeeScope.Student,
      players_per_court: 6,
      players_per_coach: 6,
      source_active: true,
      is_closed: false,
      participant_count: 1,
      participants: [participant],
    };
    return {
      id: 'plan-1',
      month,
      version: 1,
      status: MonthlyPlanStatus.Draft,
      business_timezone: 'Asia/Singapore',
      currency: 'SGD',
      created_at: '2026-11-28T01:00:00Z',
      updated_at: '2026-11-28T01:00:00Z',
      carried_lessons: [],
      lessons: [lesson],
    };
  }

  function buttonName(candidate: HTMLButtonElement): string {
    return candidate.getAttribute('aria-label') ?? candidate.textContent?.trim() ?? '';
  }

  function button(name: string): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find(
      (candidate: HTMLButtonElement): boolean =>
        !candidate.closest('[hidden]') && buttonName(candidate) === name,
    );
    expect(result, `Expected button: ${name}`).toBeDefined();
    return result!;
  }

  function openMore(): void {
    button('More tools').click();
    fixture.detectChanges();
    expect(button('More tools').getAttribute('aria-expanded')).toBe('true');
  }

  function selection(): HTMLInputElement {
    return element.querySelector<HTMLInputElement>('#participant-participant-1')!;
  }

  async function excludeStudent(): Promise<void> {
    selection().click();
    await fixture.whenStable();
    expect(selection().checked).toBe(false);
  }

  function expectPlanRead(): TestRequest {
    return http.expectOne(
      (request: HttpRequest<unknown>): boolean =>
        request.method === 'GET' && request.url.startsWith('/api/v1/monthly-plans/'),
    );
  }

  function selectionSave(): TestRequest {
    const request: TestRequest = http.expectOne(
      `/api/v1/monthly-plans/${currentPlan.month}/selections`,
    );
    expect(request.request.method).toBe('PUT');
    return request;
  }

  function navigationNotice(): Element | null {
    return element.querySelector('.navigation-notice');
  }

  function navigationButtonNames(): readonly string[] {
    return Array.from(
      element.querySelectorAll<HTMLButtonElement>('.workspace-nav button, .header-actions button'),
    )
      .filter((candidate: HTMLButtonElement): boolean => !candidate.closest('[hidden]'))
      .map(buttonName);
  }

  it('protects an open regular-class edit on tab close and releases the guard after cancellation', async (): Promise<void> => {
    button('Regular classes').click();
    fixture.detectChanges();
    http.expectOne('/api/v1/recurring-slots?include_inactive=false').flush({ items: [] });
    http
      .expectOne('/api/v1/class-types?include_inactive=true')
      .flush({ items: [{ id: 'group', name: 'Group', is_active: true }] });
    http.expectOne('/api/v1/venues?include_inactive=true').flush({ items: [] });
    http.expectOne('/api/v1/coaches?include_inactive=true').flush({ items: [] });
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: [] });
    await fixture.whenStable();
    button('New regular class').click();
    await fixture.whenStable();
    expect(window.dispatchEvent(new Event('beforeunload', { cancelable: true }))).toBe(false);
    button('Cancel').click();
    await fixture.whenStable();
    expect(window.dispatchEvent(new Event('beforeunload', { cancelable: true }))).toBe(true);
  });

  it('keeps everyday tasks visible and opens other destinations on request', (): void => {
    expect(navigationButtonNames()).toEqual([
      'Sign out',
      'Calendar',
      'Regular classes',
      'Settings',
      'More tools',
      'Dates & students',
      'Lesson resources',
    ]);
    openMore();
    expect(button('Manage accounts')).toBeDefined();
    expect(button('Billing')).toBeDefined();
    button('Billing').focus();
    button('Billing').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(button('More tools').getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(button('More tools'));
  });

  it('groups students under Resources and lesson resources under Monthly planning', async (): Promise<void> => {
    expect(
      element.querySelector('nav[aria-label="Monthly planning sections"]')?.textContent,
    ).toContain('Lesson resources');

    openMore();
    button('Settings').click();
    fixture.detectChanges();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    http.expectOne('/api/v1/class-types?include_inactive=false').flush({ items: [] });
    await fixture.whenStable();
    expect(button('More tools').getAttribute('aria-expanded')).toBe('false');
    expect(element.querySelector('nav[aria-label="Resource settings"]')?.textContent).toContain(
      'Students',
    );
    expect(element.querySelector('nav[aria-label="Resource settings"]')?.textContent).toContain(
      'Participation types',
    );
    button('Students').click();
    fixture.detectChanges();
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: [] });
    http.expectOne('/api/v1/recurring-slots?include_inactive=true').flush({ items: [] });
    await fixture.whenStable();
    expect(element.querySelector('app-students h1')?.textContent).toBe('Students');
    openMore();
    expect(button('Settings').getAttribute('aria-pressed')).toBe('true');
  });

  it('keeps the month and lesson when arranging resources and returning to dates', async (): Promise<void> => {
    const month: HTMLInputElement = element.querySelector<HTMLInputElement>('#planning-month')!;
    month.value = '2027-02';
    month.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    currentPlan = createPlan('2027-02');
    expectPlanRead().flush(currentPlan);
    await fixture.whenStable();

    button('Arrange resources').click();
    await fixture.whenStable();
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    expect(navigation.lessonFor(WorkspaceView.LessonResources)).toEqual({
      month: '2027-02',
      lessonId: 'lesson-1',
    });
    const resources: TestRequest = http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/lesson-resources',
    );
    expect(resources.request.params.get('month')).toBe('2027-02');
    resources.flush({ items: [] });
    await fixture.whenStable();
    openMore();
    expect(button('Monthly planning').getAttribute('aria-pressed')).toBe('true');
    expect(button('Lesson resources').getAttribute('aria-pressed')).toBe('true');

    button('Dates & students').click();
    fixture.detectChanges();
    http.expectOne('/api/v1/monthly-plans/2027-02').flush(currentPlan);
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#planning-month')?.value).toBe('2027-02');
  });

  it('preserves direct navigation to students within Resources', async (): Promise<void> => {
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    navigation.navigate(WorkspaceView.Students);
    await fixture.whenStable();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: [] });
    http.expectOne('/api/v1/recurring-slots?include_inactive=true').flush({ items: [] });
    await fixture.whenStable();
    expect(element.querySelector('app-students h1')?.textContent).toBe('Students');
    openMore();
    expect(button('Settings').getAttribute('aria-pressed')).toBe('true');
    expect(button('Students').getAttribute('aria-pressed')).toBe('true');
  });

  it('keeps unsaved selections in place across attempted navigation until a successful save', async (): Promise<void> => {
    openMore();
    await excludeStudent();
    const navigationNames: readonly string[] = navigationButtonNames();
    navigationNames.forEach((name: string): void => expect(button(name).disabled).toBe(true));
    expect(navigationNotice()?.textContent).toContain('before switching views or signing out');
    button('Settings').dispatchEvent(new Event('click'));
    button('Manage accounts').dispatchEvent(new Event('click'));
    button('Sign out').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    expect(selection().checked).toBe(false);
    expect(element.querySelector('h1')?.textContent).toBe('Monthly planning');
    http.expectNone('/api/v1/auth/logout');
    http.expectNone('/api/v1/auth/users');
    http.expectNone((request: HttpRequest<unknown>): boolean =>
      request.url.startsWith('/api/v1/class-types'),
    );

    button('Save selections').click();
    fixture.detectChanges();
    expect(button('Settings').disabled).toBe(true);
    const save: TestRequest = selectionSave();
    expect(save.request.body as unknown).toEqual({
      version: 1,
      selections: [{ lesson_id: 'lesson-1', student_id: 'student-1', included: false }],
    });
    const lesson: PlannedLesson = currentPlan.lessons[0];
    const savedPlan: MonthlyPlan = {
      ...currentPlan,
      version: 2,
      lessons: [
        {
          ...lesson,
          participant_count: 0,
          participants: [{ ...lesson.participants[0], included: false, effective_included: false }],
        },
      ],
    };
    save.flush(savedPlan);
    await fixture.whenStable();
    navigationNames.forEach((name: string): void => expect(button(name).disabled).toBe(false));
    expect(navigationNotice()).toBeNull();

    button('Settings').click();
    fixture.detectChanges();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    http.expectOne('/api/v1/class-types?include_inactive=false').flush({ items: [] });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Settings');
    openMore();
    button('Monthly planning').click();
    fixture.detectChanges();
    expectPlanRead().flush(savedPlan);
    await fixture.whenStable();
    expect(selection().checked).toBe(false);
  });

  it('rejects calendar navigation while a draft is pending without replaying it later', async (): Promise<void> => {
    await excludeStudent();
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    navigation.navigate(WorkspaceView.Attendance, { month: '2027-02', lessonId: 'lesson-2' });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Monthly planning');
    expect(navigation.request()).toBeNull();
    button('Discard selection changes').click();
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Monthly planning');
  });

  it('opens calendar billing in its selected month and clears the selection on sign-out', async (): Promise<void> => {
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    navigation.calendarMonth.set('2027-02');
    navigation.navigate(WorkspaceView.Billing, { month: '2027-02', lessonId: 'lesson-2' });
    await fixture.whenStable();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    const request: TestRequest = http.expectOne(
      (candidate: HttpRequest<unknown>): boolean => candidate.url === '/api/v1/billing',
    );
    expect(request.request.params.get('month')).toBe('2027-02');
    request.flush({
      month: '2027-02',
      currency: 'SGD',
      business_timezone: 'Asia/Singapore',
      bookings: [],
      bills: [],
    });
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#billing-month')?.value).toBe('2027-02');
    button('Sign out').click();
    http.expectOne('/api/v1/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    await fixture.whenStable();
    expect(navigation.request()).toBeNull();
    expect(navigation.calendarMonth()).toBeNull();
  });

  it('allows account navigation and sign-out after explicitly discarding selection changes', async (): Promise<void> => {
    await excludeStudent();
    button('Discard selection changes').click();
    await fixture.whenStable();
    expect(selection().checked).toBe(true);
    openMore();
    expect(button('Manage accounts').disabled).toBe(false);
    expect(button('Sign out').disabled).toBe(false);
    expect(navigationNotice()).toBeNull();
    button('Manage accounts').click();
    fixture.detectChanges();
    http.expectOne('/api/v1/auth/users').flush({ users: [ownerSession.user] });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Team accounts');
    button('Sign out').click();
    http.expectOne('/api/v1/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Sign in');
    expect(navigationNotice()).toBeNull();
  });

  it('clears the navigation guard when an expired session removes a pending draft', async (): Promise<void> => {
    await excludeStudent();
    button('Save selections').click();
    selectionSave().flush(
      { detail: 'Session expired' },
      { status: 401, statusText: 'Unauthorized' },
    );
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Sign in');
    expect(navigationNotice()).toBeNull();

    const auth: AuthService = TestBed.inject(AuthService);
    auth.signIn({ email: ownerSession.user.email, password: 'test-only-password' }).subscribe();
    http.expectOne('/api/v1/auth/login').flush(ownerSession);
    await fixture.whenStable();
    openMore();
    expect(button('Settings').disabled).toBe(false);
    expect(button('Manage accounts').disabled).toBe(false);
    expect(button('Sign out').disabled).toBe(false);
    button('Monthly planning').click();
    fixture.detectChanges();
    expectPlanRead().flush(currentPlan);
    await fixture.whenStable();
    expect(selection().checked).toBe(true);
    expect(navigationNotice()).toBeNull();
  });

  it('guards all workspace, account and sign-out navigation while resource changes are unsaved', async (): Promise<void> => {
    button('Lesson resources').click();
    fixture.detectChanges();
    const resources: LessonResourcesResponse = {
      lesson: {
        id: 'lesson-1',
        title: 'Group lesson',
        starts_at: `${currentPlan.month}-05T01:00:00Z`,
        ends_at: `${currentPlan.month}-05T02:00:00Z`,
        venue_id: null,
        venue_name: null,
        participant_count: 7,
        plan_status: MonthlyPlanStatus.Draft,
        currency: 'SGD',
        business_timezone: 'Asia/Singapore',
      },
      version: 1,
      players_per_court: 6,
      players_per_coach: 6,
      players_per_court_override: null,
      players_per_coach_override: null,
      capacity: [],
      assignments: [],
      candidates: [],
      costs: {
        confirmed: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
        proposed: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
        total: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
      },
      availability_note: 'Availability is not verified.',
    };
    http
      .expectOne(
        (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/lesson-resources',
      )
      .flush({ items: [resources.lesson] });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(resources);
    await fixture.whenStable();
    const capacity: HTMLInputElement = element.querySelector<HTMLInputElement>(
      '#resource-court-capacity',
    )!;
    capacity.value = '7';
    capacity.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    const navigation: readonly string[] = navigationButtonNames();
    navigation.forEach((name: string): void => {
      expect(button(name).disabled).toBe(true);
      button(name).dispatchEvent(new Event('click'));
    });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Lesson resources');
    expect(capacity.value).toBe('7');
    http.expectNone('/api/v1/auth/logout');
    http.expectNone('/api/v1/auth/users');
    expect(navigationNotice()?.textContent).toContain('before switching views or signing out');
    button('Discard resource changes').click();
    await fixture.whenStable();
    navigation.forEach((name: string): void => expect(button(name).disabled).toBe(false));
    expect(navigationNotice()).toBeNull();
    openMore();
    button('Monthly planning').click();
    fixture.detectChanges();
    expectPlanRead().flush(currentPlan);
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Monthly planning');
  });

  it('loads the attendance workspace on demand and guards navigation until its draft is discarded', async (): Promise<void> => {
    openMore();
    button('Attendance').click();
    fixture.detectChanges();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    const roster: AttendanceRoster = {
      lesson: {
        id: 'lesson-1',
        title: 'Group lesson',
        starts_at: `${currentPlan.month}-05T01:00:00Z`,
        ends_at: `${currentPlan.month}-05T02:00:00Z`,
        venue_id: null,
        venue_name: null,
        participant_count: 0,
        plan_status: MonthlyPlanStatus.Confirmed,
        currency: 'SGD',
        business_timezone: 'Asia/Singapore',
      },
      version: 1,
      participants: [],
      history: [],
    };
    http
      .expectOne(
        (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/attendance-lessons',
      )
      .flush({ items: [roster.lesson] });
    http.expectOne('/api/v1/lessons/lesson-1/attendance').flush(roster);
    http.expectOne('/api/v1/students?include_inactive=false').flush({ items: [] });
    http.expectOne('/api/v1/participation-types?include_inactive=false').flush({ items: [] });
    http
      .expectOne('/api/v1/lessons/lesson-1/resources')
      .flush({ detail: 'Resources unavailable' }, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Attendance');
    button('Add participant').click();
    await fixture.whenStable();
    const navigation: readonly string[] = navigationButtonNames();
    navigation.forEach((name: string): void => {
      expect(button(name).disabled).toBe(true);
      button(name).dispatchEvent(new Event('click'));
    });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Attendance');
    expect(navigationNotice()).not.toBeNull();
    http.expectNone('/api/v1/auth/logout');
    button('Discard changes').click();
    await fixture.whenStable();
    navigation.forEach((name: string): void => expect(button(name).disabled).toBe(false));
    expect(navigationNotice()).toBeNull();
  });

  it('explains recovery when the attendance workspace cannot be downloaded', async (): Promise<void> => {
    openMore();
    button('Attendance').click();
    fixture.detectChanges();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Error);
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Attendance could not load',
    );
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'reload this page to try again',
    );
    expect(button('Calendar').disabled).toBe(false);
    expect(navigationNotice()).toBeNull();
    http.expectNone(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/attendance-lessons',
    );
    button('Calendar').click();
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')).toBeNull();
  });

  it('loads billing on demand and guards navigation while a booking billing change is pending', async (): Promise<void> => {
    openMore();
    button('Billing').click();
    fixture.detectChanges();
    const blocks: DeferBlockFixture[] = await fixture.getDeferBlocks();
    await blocks[0].render(DeferBlockState.Complete);
    const billing: BillingResponse = {
      month: currentPlan.month,
      currency: 'SGD',
      business_timezone: 'Asia/Singapore',
      bills: [],
      bookings: [
        {
          participant_id: 'participant-1',
          lesson_id: 'lesson-1',
          lesson_title: 'Group lesson',
          starts_at: currentPlan.lessons[0].starts_at,
          student_id: 'student-1',
          student_name: 'Ana',
          currency: 'SGD',
          billing_frequency: BillingFrequency.Monthly,
          version: 1,
          fee_amount_minor: 6500,
          fee_scope: FeeScope.Student,
          fee_unit: RateUnit.Lesson,
          fee_duration_minutes: 60,
          amount_minor: 6500,
          pricing_issue: null,
          charge_id: null,
        },
      ],
    };
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/billing')
      .flush(billing);
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Billing');
    button('Booking details').click();
    await fixture.whenStable();
    button('Edit booking billing').click();
    await fixture.whenStable();
    expect(button('Calendar').disabled).toBe(true);
    expect(button('Sign out').disabled).toBe(true);
    button('Calendar').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Billing');
    expect(navigationNotice()).not.toBeNull();
    button('Discard changes').click();
    await fixture.whenStable();
    expect(button('Calendar').disabled).toBe(false);
    expect(navigationNotice()).toBeNull();
  });

  it('keeps the billing workspace unavailable to coaches', async (): Promise<void> => {
    button('Sign out').click();
    http.expectOne('/api/v1/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    await fixture.whenStable();
    const auth: AuthService = TestBed.inject(AuthService);
    auth.signIn({ email: 'coach@example.test', password: 'test-only-password' }).subscribe();
    http.expectOne('/api/v1/auth/login').flush({
      ...ownerSession,
      user: { ...ownerSession.user, id: 'coach-1', role: UserRole.Coach },
    });
    await fixture.whenStable();
    TestBed.inject(WorkspaceNavigation).navigate(WorkspaceView.Billing, {
      month: '2027-02',
      lessonId: 'lesson-2',
    });
    await fixture.whenStable();
    expect(element.querySelector('nav[aria-label="Workspace"]')).toBeNull();
    expect(element.querySelector('app-billing')).toBeNull();
    http.expectNone((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/billing');
  });
});
