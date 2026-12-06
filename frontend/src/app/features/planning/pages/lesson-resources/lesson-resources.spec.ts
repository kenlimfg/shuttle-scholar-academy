import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import {
  AttendanceParticipant,
  AttendanceStatus,
  ParticipationKind,
} from '../../../attendance/data-access/attendance.models';
import {
  AssignmentStatus,
  LessonResources as ResourceResponse,
  LessonResourcesInput,
  ResourceAssignment,
  ResourceCandidate,
  ResourceKind,
} from '../../data-access/lesson-resource.models';
import { MonthlyPlanStatus } from '../../data-access/monthly-plan.models';
import { LessonResourceDraft } from './lesson-resource-draft';
import { LessonResources } from './lesson-resources';
import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';

function resourceResponse(): ResourceResponse {
  const court: ResourceAssignment = {
    kind: ResourceKind.Court,
    resource_id: 'court-1',
    name: 'Court One',
    venue_name: 'Sports Hall',
    status: AssignmentStatus.Confirmed,
    rate_amount_minor: 1200,
    rate_unit: RateUnit.Hour,
    rate_override: null,
    estimated_cost_minor: 1800,
    conflicts: [],
    is_active: true,
    venue_matches: true,
  };
  const coach: ResourceAssignment = {
    ...court,
    kind: ResourceKind.Coach,
    resource_id: 'coach-1',
    name: 'Coach Ana',
    venue_name: null,
    rate_amount_minor: null,
    estimated_cost_minor: null,
  };
  const courtCandidate: ResourceCandidate = {
    kind: ResourceKind.Court,
    resource_id: 'court-2',
    name: 'Court Two',
    venue_id: 'venue-1',
    venue_name: 'Sports Hall',
    rate_amount_minor: 1000,
    rate_unit: RateUnit.Hour,
    conflicts: [],
    suggested: true,
  };
  return {
    lesson: {
      id: 'lesson-1',
      title: 'Adults group',
      starts_at: '2026-11-30T01:00:00Z',
      ends_at: '2026-11-30T02:30:00Z',
      venue_id: 'venue-1',
      venue_name: 'Sports Hall',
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
    assignments: [court, coach],
    candidates: [
      courtCandidate,
      {
        ...courtCandidate,
        kind: ResourceKind.Coach,
        resource_id: 'coach-2',
        name: 'Coach Ben',
        venue_id: null,
        venue_name: null,
        rate_amount_minor: 2000,
        rate_unit: RateUnit.Lesson,
        conflicts: [
          {
            lesson_id: 'other-lesson',
            title: 'Other class',
            starts_at: '2026-11-30T01:00:00Z',
            ends_at: '2026-11-30T02:00:00Z',
            status: AssignmentStatus.Proposed,
          },
        ],
      },
    ],
    costs: {
      confirmed: { known_amount_minor: 1800, unknown_count: 1, total_amount_minor: null },
      proposed: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
      total: { known_amount_minor: 1800, unknown_count: 1, total_amount_minor: null },
    },
    availability_note: 'Suggestions use local records only; availability is not verified.',
  };
}

describe('Lesson resources', (): void => {
  let fixture: ComponentFixture<LessonResources>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let saved: ResourceResponse;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [LessonResources],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(LessonResources);
    element = fixture.nativeElement as HTMLElement;
    saved = resourceResponse();
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  function listRequest(): TestRequest {
    return http.expectOne(
      (request: HttpRequest<unknown>): boolean =>
        request.url === '/api/v1/lesson-resources' && request.params.has('month'),
    );
  }

  it('keeps the last valid month for Dates & students when the resource month is cleared', async (): Promise<void> => {
    listRequest().flush({ items: [] });
    await fixture.whenStable();
    const monthInput: HTMLInputElement = input('resource-month');
    const validMonth: string = monthInput.value;
    monthInput.value = '';
    monthInput.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(element.textContent).toContain('Choose a valid month.');
    expect(TestBed.inject(WorkspaceNavigation).planningMonth()).toBe(validMonth);
  });

  it('opens the calendar resource selection instead of the first lesson', async (): Promise<void> => {
    listRequest().flush({ items: [] });
    fixture.destroy();
    TestBed.inject(WorkspaceNavigation).navigate(WorkspaceView.LessonResources, {
      month: '2026-11',
      lessonId: saved.lesson.id,
    });
    fixture = TestBed.createComponent(LessonResources);
    element = fixture.nativeElement as HTMLElement;
    const request: TestRequest = listRequest();
    expect(request.request.params.get('month')).toBe('2026-11');
    request.flush({ items: [{ ...saved.lesson, id: 'earlier-lesson' }, saved.lesson] });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(saved);
    await fixture.whenStable();
    expect(element.querySelector<HTMLSelectElement>('#resource-lesson')?.value).toBe(
      saved.lesson.id,
    );
    http.expectNone('/api/v1/lessons/earlier-lesson/resources');
  });

  async function load(): Promise<void> {
    listRequest().flush({
      items: [saved.lesson, { ...saved.lesson, id: 'lesson-2', title: 'Second lesson' }],
    });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(saved);
    await fixture.whenStable();
  }

  function section(label: string): HTMLElement {
    const result: HTMLElement | null = element.querySelector(`[aria-label="${label}"]`);
    expect(result, label).not.toBeNull();
    return result!;
  }

  function button(name: string, container: HTMLElement = element): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      container.querySelectorAll<HTMLButtonElement>('button'),
    ).find((candidate: HTMLButtonElement): boolean => candidate.textContent?.trim() === name);
    expect(result, name).toBeDefined();
    return result!;
  }

  function input(id: string): HTMLInputElement {
    return element.querySelector<HTMLInputElement>(`#${id}`)!;
  }

  async function fill(id: string, value: string): Promise<void> {
    input(id).value = value;
    input(id).dispatchEvent(new Event('input'));
    await fixture.whenStable();
  }

  function metric(kind: string, name: string): string | null {
    const term: HTMLElement | undefined = Array.from(
      section(`${kind} capacity`).querySelectorAll<HTMLElement>('dt'),
    ).find((candidate: HTMLElement): boolean => candidate.textContent === name);
    return term?.nextElementSibling?.textContent ?? null;
  }

  it('shows the seventh player shortfall, recorded overlaps, and incomplete estimates', async (): Promise<void> => {
    await load();
    expect(element.textContent).toContain('7 effective players');
    expect(metric('Court', 'Required')).toBe('2');
    expect(metric('Court', 'Confirmed')).toBe('1');
    expect(metric('Court', 'Shortfall')).toBe('1');
    expect(metric('Coach', 'Shortfall')).toBe('1');
    expect(section('Confirmed costs').textContent).toContain('SGD 18.00');
    expect(section('Total costs').textContent).toContain('1 unknown-rate resource');
    expect(section('Total costs').textContent).toContain('Incomplete');
    expect(section('Coach Ben suggestion').textContent).toContain('Recorded overlap');
    expect(section('Coach Ben suggestion').textContent).toContain('Other class');
    expect(section('Court Two suggestion').textContent).toContain('Sports Hall');
    expect(button('Save resource changes').disabled).toBe(true);
  });

  it('keeps seat and staffing advice available when the confirmed roster cannot be read', async (): Promise<void> => {
    saved = { ...saved, lesson: { ...saved.lesson, plan_status: MonthlyPlanStatus.Confirmed } };
    listRequest().flush({ items: [saved.lesson] });
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush(saved);
    fixture.detectChanges();
    http
      .expectOne('/api/v1/lessons/lesson-1/attendance')
      .flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    const advice: HTMLElement | null = element.querySelector(
      '[aria-labelledby="coach-advice-heading"]',
    );
    expect(advice?.textContent).toContain('5 more players');
    expect(advice?.textContent).toContain('Find 1 available coach');
    expect(advice?.textContent).not.toContain('per trial');
    expect(button('Save resource changes').disabled).toBe(true);
  });

  it('refreshes trial fees and recovers from roster errors without a resource version change', (): void => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const visibility = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    const resources: string = '/api/v1/lessons/lesson-1/resources';
    const attendance: string = '/api/v1/lessons/lesson-1/attendance';
    saved = {
      ...saved,
      lesson: { ...saved.lesson, plan_status: MonthlyPlanStatus.Confirmed },
      assignments: [saved.assignments[0], { ...saved.assignments[1], rate_amount_minor: 2500 }],
    };
    function pollRoster(): TestRequest {
      vi.advanceTimersByTime(15_000);
      http.expectOne(resources).flush({ ...saved });
      fixture.detectChanges();
      return http.expectOne(attendance);
    }
    function flushTrialFee(request: TestRequest, fee: number): void {
      const regulars: Pick<AttendanceParticipant, 'kind' | 'effective_included'>[] = Array.from(
        { length: 6 },
        () => ({ kind: ParticipationKind.Regular, effective_included: true }),
      );
      request.flush({
        lesson: saved.lesson,
        participants: [
          ...regulars,
          {
            id: 'trial',
            root_participant_id: 'trial',
            kind: ParticipationKind.Trial,
            attendance_status: AttendanceStatus.Unmarked,
            effective_included: true,
            operational_added: true,
            fee_scope: FeeScope.Student,
            fee_unit: RateUnit.Lesson,
            fee_currency: 'SGD',
            fee_amount_minor: fee,
          },
        ],
      });
      fixture.detectChanges();
    }
    try {
      listRequest().flush({ items: [saved.lesson] });
      http.expectOne(resources).flush(saved);
      fixture.detectChanges();
      flushTrialFee(http.expectOne(attendance), 2500);
      expect(element.textContent).toContain('SGD 25.00 per trial');

      expect(element.querySelector('[aria-label="Court Two suggestion"]')).not.toBeNull();
      saved = { ...saved, candidates: [] };
      const reprice: TestRequest = pollRoster();
      expect(element.querySelector('[aria-label="Court Two suggestion"]')).toBeNull();
      expect(element.textContent).toContain('SGD 25.00 per trial');
      flushTrialFee(reprice, 5000);
      expect(element.textContent).toContain('SGD 50.00 per trial');

      pollRoster().flush({}, { status: 503, statusText: 'Unavailable' });
      fixture.detectChanges();
      expect(element.textContent).not.toContain('per trial');
      flushTrialFee(pollRoster(), 5000);
      expect(element.textContent).toContain('SGD 50.00 per trial');
    } finally {
      fixture.destroy();
      visibility.mockRestore();
      vi.useRealTimers();
    }
  });

  it('refreshes a visible confirmed lesson as signups arrive without replacing local edits', (): void => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const visibility = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    const resources: string = '/api/v1/lessons/lesson-1/resources';
    const attendance: string = '/api/v1/lessons/lesson-1/attendance';
    try {
      saved = {
        ...saved,
        lesson: {
          ...saved.lesson,
          plan_status: MonthlyPlanStatus.Confirmed,
          participant_count: 6,
        },
      };
      listRequest().flush({ items: [saved.lesson] });
      http.expectOne(resources).flush(saved);
      fixture.detectChanges();
      expect(element.querySelector('#coach-advice-heading')).toBeNull();
      visibility.mockReturnValue(true);
      vi.advanceTimersByTime(15_000);
      http.expectNone(resources);
      visibility.mockReturnValue(false);
      for (const [version, count, free] of [
        [2, 7, 5],
        [3, 8, 4],
      ]) {
        vi.advanceTimersByTime(15_000);
        saved = { ...saved, version, lesson: { ...saved.lesson, participant_count: count } };
        http.expectOne(resources).flush(saved);
        fixture.detectChanges();
        http
          .expectOne(attendance)
          .flush({ lesson: saved.lesson, participants: [], history: [], version });
        fixture.detectChanges();
        expect(element.textContent).toContain(free + ' more players');
      }
      vi.advanceTimersByTime(15_000);
      const inFlight: TestRequest = http.expectOne(resources);
      const rate: HTMLInputElement = input('rate-court-1');
      rate.value = '43';
      rate.dispatchEvent(new Event('input'));
      inFlight.flush({ ...saved, version: 4 });
      fixture.detectChanges();
      expect(rate.value).toBe('43');
      expect(button('Save resource changes').disabled).toBe(false);
      vi.advanceTimersByTime(15_000);
      http.expectNone(resources);
    } finally {
      fixture.destroy();
      visibility.mockRestore();
      vi.useRealTimers();
    }
  });

  it('keeps proposals separate from confirmation and saves all resource changes together', async (): Promise<void> => {
    await load();
    button('Propose Court Two').click();
    await fixture.whenStable();
    expect(metric('Court', 'Shortfall')).toBe('1');
    expect(metric('Court', 'Shortfall after proposals')).toBe('0');
    expect(section('Court Two assignment').textContent).toContain('Proposal pending save');
    button('Confirm manually', section('Court Two assignment')).click();
    await fixture.whenStable();
    expect(section('Court Two assignment').textContent).toContain('Confirmation pending save');
    expect(metric('Court', 'Shortfall')).toBe('0');
    await fill('resource-coach-capacity', '8');
    expect(metric('Coach', 'Required')).toBe('1');
    http.expectNone((request: HttpRequest<unknown>): boolean => request.method === 'PUT');
    button('Save resource changes').click();
    const request: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/resources');
    const body: LessonResourcesInput = request.request.body as LessonResourcesInput;
    expect(request.request.method).toBe('PUT');
    expect(body.players_per_coach_override).toBe(8);
    expect(body.version).toBe(1);
    expect(body.assignments).toHaveLength(3);
    expect(body.assignments[2]).toEqual({
      kind: ResourceKind.Court,
      resource_id: 'court-2',
      status: AssignmentStatus.Confirmed,
      rate_override: null,
    });
    const added: ResourceAssignment = {
      ...saved.assignments[0],
      resource_id: 'court-2',
      name: 'Court Two',
      rate_amount_minor: 1000,
      estimated_cost_minor: 1500,
    };
    request.flush({
      ...saved,
      version: 2,
      players_per_coach_override: 8,
      assignments: [...saved.assignments, added],
      candidates: [saved.candidates[1]],
    });
    await fixture.whenStable();
    expect(section('Court Two assignment').textContent).toContain('Manually confirmed');
    expect(section('Court Two assignment').textContent).not.toContain('pending save');
    expect(button('Save resource changes').disabled).toBe(true);
    expect(input('resource-month').disabled).toBe(false);
  });

  it('displays the selected rate unit when loading, saving and discarding an override', async (): Promise<void> => {
    await load();
    const unit: HTMLSelectElement = element.querySelector<HTMLSelectElement>('#unit-court-1')!;
    expect(unit.value).toBe(RateUnit.Hour);
    expect(unit.selectedOptions[0].textContent).toBe('Per hour');
    unit.value = RateUnit.Lesson;
    unit.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(section('Court One assignment').textContent).toContain('SGD 12.00');
    button('Save resource changes').click();
    const save: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/resources');
    expect((save.request.body as LessonResourcesInput).assignments[0].rate_override).toEqual({
      amount_minor: 1200,
      unit: RateUnit.Lesson,
    });
    save.flush({
      ...saved,
      version: 2,
      assignments: [
        { ...saved.assignments[0], rate_override: { amount_minor: 1200, unit: RateUnit.Lesson } },
        saved.assignments[1],
      ],
    });
    await fixture.whenStable();
    expect(unit.value).toBe(RateUnit.Lesson);
    expect(unit.selectedOptions[0].textContent).toBe('Per lesson');
    unit.value = RateUnit.Hour;
    unit.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    button('Discard resource changes').click();
    await fixture.whenStable();
    expect(unit.value).toBe(RateUnit.Lesson);
    button('Use saved rate', section('Court One assignment')).click();
    await fixture.whenStable();
    expect(unit.value).toBe(RateUnit.Hour);
  });

  it('preserves zero and explicit unknown rate overrides and uses the saved snapshot on reset', async (): Promise<void> => {
    await load();
    await fill('rate-coach-1', '0');
    expect(section('Total costs').textContent).toContain('0 unknown-rate resources');
    expect(section('Total costs').textContent).not.toContain('Incomplete');
    button('Save resource changes').click();
    const zero: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/resources');
    expect((zero.request.body as LessonResourcesInput).assignments[1].rate_override).toEqual({
      amount_minor: 0,
      unit: RateUnit.Hour,
    });
    zero.flush({
      ...saved,
      version: 2,
      assignments: [
        saved.assignments[0],
        { ...saved.assignments[1], rate_override: { amount_minor: 0, unit: RateUnit.Hour } },
      ],
    });
    await fixture.whenStable();
    await fill('rate-coach-1', '');
    expect(section('Total costs').textContent).toContain('1 unknown-rate resource');
    button('Save resource changes').click();
    const unknown: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/resources');
    expect((unknown.request.body as LessonResourcesInput).assignments[1].rate_override).toEqual({
      amount_minor: null,
      unit: RateUnit.Hour,
    });
    unknown.flush({
      ...saved,
      version: 3,
      assignments: [
        saved.assignments[0],
        { ...saved.assignments[1], rate_override: { amount_minor: null, unit: RateUnit.Hour } },
      ],
    });
    await fixture.whenStable();
    button('Use saved rate', section('Coach Ana assignment')).click();
    await fixture.whenStable();
    button('Save resource changes').click();
    const reset: TestRequest = http.expectOne('/api/v1/lessons/lesson-1/resources');
    expect((reset.request.body as LessonResourcesInput).assignments[1].rate_override).toBeNull();
    reset.flush({ ...saved, version: 4 });
    await fixture.whenStable();
  });

  it('keeps a conflicting local draft through a failed reload until an explicit reload succeeds', async (): Promise<void> => {
    await load();
    await fill('rate-court-1', '55');
    button('Save resource changes').click();
    http
      .expectOne('/api/v1/lessons/lesson-1/resources')
      .flush(
        { detail: 'Stale version', code: 'stale_version' },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    expect(input('rate-court-1').value).toBe('55');
    expect(input('resource-month').disabled).toBe(true);
    expect(button('Save resource changes').disabled).toBe(true);
    button('Reload latest and discard changes').click();
    http
      .expectOne('/api/v1/lessons/lesson-1/resources')
      .flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(input('rate-court-1').value).toBe('55');
    button('Reload latest and discard changes').click();
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush({ ...saved, version: 2 });
    await fixture.whenStable();
    expect(input('rate-court-1').value).toBe('12.00');
    expect(input('resource-month').disabled).toBe(false);
  });

  it('guards month and lesson selection including programmatic events until changes are discarded', async (): Promise<void> => {
    await load();
    const pending: boolean[] = [];
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): number =>
      pending.push(value),
    );
    await fill('resource-court-capacity', '7');
    const month: string = input('resource-month').value;
    expect(pending.at(-1)).toBe(true);
    input('resource-month').value = '2027-01';
    input('resource-month').dispatchEvent(new Event('change'));
    const select: HTMLSelectElement = element.querySelector<HTMLSelectElement>('#resource-lesson')!;
    expect(select.disabled).toBe(true);
    select.value = 'lesson-2';
    select.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(input('resource-month').value).toBe(month);
    expect(select.value).toBe('lesson-1');
    http.expectNone((request: HttpRequest<unknown>): boolean => request.method === 'GET');
    button('Discard resource changes').click();
    await fixture.whenStable();
    expect(input('resource-court-capacity').value).toBe('');
    expect(pending.at(-1)).toBe(false);
    expect(select.disabled).toBe(false);
    select.value = 'lesson-2';
    select.dispatchEvent(new Event('change'));
    http
      .expectOne('/api/v1/lessons/lesson-2/resources')
      .flush({ ...saved, lesson: { ...saved.lesson, id: 'lesson-2', title: 'Second lesson' } });
    await fixture.whenStable();
    expect(select.value).toBe('lesson-2');
    expect(select.selectedOptions[0].textContent).toContain('Second lesson');
  });

  it('keeps ordinary conflicts editable and preserves the stale reload action after discarding', async (): Promise<void> => {
    await load();
    await fill('rate-court-1', '30');
    button('Save resource changes').click();
    http
      .expectOne('/api/v1/lessons/lesson-1/resources')
      .flush(
        { detail: 'Resource is inactive', code: 'conflict' },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    expect(element.textContent).toContain('Resource is inactive');
    expect(button('Save resource changes').disabled).toBe(false);
    await fill('rate-court-1', '35');
    expect(input('rate-court-1').value).toBe('35');
    button('Save resource changes').click();
    http
      .expectOne('/api/v1/lessons/lesson-1/resources')
      .flush(
        { detail: 'Stale version', code: 'stale_version' },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    button('Discard resource changes').click();
    await fixture.whenStable();
    expect(input('rate-court-1').value).toBe('12.00');
    button('Reload latest and discard changes').click();
    http.expectOne('/api/v1/lessons/lesson-1/resources').flush({ ...saved, version: 2 });
    await fixture.whenStable();
    await fill('rate-court-1', '20');
    expect(button('Save resource changes').disabled).toBe(false);
  });

  it('blocks invalid capacities, decimal rates and unsafe totals without showing a false zero', async (): Promise<void> => {
    await load();
    await fill('resource-court-capacity', '0');
    expect(element.textContent).toContain('Capacity must be a positive whole number');
    expect(button('Save resource changes').disabled).toBe(true);
    await fill('resource-court-capacity', '');
    await fill('rate-court-1', '2.333');
    expect(element.textContent).toContain('up to two decimal places');
    await fill('rate-court-1', '90071992547409.91');
    expect(element.textContent).toContain('estimated cost is too large');
    expect(element.querySelector('[aria-label="Total costs"]')).toBeNull();
    expect(button('Save resource changes').disabled).toBe(true);
  });

  it('retries list loading and explains an empty month', async (): Promise<void> => {
    listRequest().flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.textContent).toContain('Unable to load lessons');
    button('Retry').click();
    listRequest().flush({ items: [] });
    await fixture.whenStable();
    expect(element.textContent).toContain('No active lessons in this month');
  });

  it('does not offer new confirmation for inactive or mismatched saved resources', async (): Promise<void> => {
    saved = {
      ...saved,
      assignments: saved.assignments.map((resource: ResourceAssignment): ResourceAssignment => ({
        ...resource,
        status: AssignmentStatus.Proposed,
        is_active: false,
      })),
    };
    await load();
    expect(button('Confirm manually', section('Court One assignment')).disabled).toBe(true);
    expect(section('Court One assignment').textContent).toContain('cannot be newly confirmed');
  });
});

describe('Lesson resource cost arithmetic', (): void => {
  it('rounds each half-cent hourly estimate before summing and retains unknown costs', (): void => {
    const saved: ResourceResponse = resourceResponse();
    const draft: LessonResourceDraft = new LessonResourceDraft({
      ...saved,
      assignments: saved.assignments.map((resource: ResourceAssignment): ResourceAssignment => ({
        ...resource,
        rate_amount_minor: 1,
      })),
    });
    expect(draft.costs().total).toEqual({
      known_amount_minor: 4,
      unknown_count: 0,
      total_amount_minor: 4,
    });
  });

  it('keeps exact cents when an hourly calculation has an unsafe intermediate multiplication', (): void => {
    const saved: ResourceResponse = resourceResponse();
    const draft: LessonResourceDraft = new LessonResourceDraft({
      ...saved,
      lesson: { ...saved.lesson, ends_at: '2026-11-30T01:26:00Z' },
      assignments: [{ ...saved.assignments[0], rate_amount_minor: 9007199254740900 }],
    });
    expect(draft.costs().total.total_amount_minor).toBe(3903119677054390);
  });
});
