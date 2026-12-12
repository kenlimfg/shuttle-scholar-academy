import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { expect, it } from 'vitest';
import { CalendarAssignments } from './calendar-assignments';

it('saves only booked courts for the chosen dates and retains choices on conflict', async (): Promise<void> => {
  TestBed.configureTestingModule({
    imports: [CalendarAssignments],
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture: ComponentFixture<CalendarAssignments> =
    TestBed.createComponent(CalendarAssignments);
  const http: HttpTestingController = TestBed.inject(HttpTestingController);
  const panel: HTMLElement = fixture.nativeElement;
  fixture.componentRef.setInput('lessonId', 'lesson-1');
  fixture.componentRef.setInput('kind', 'court');
  fixture.detectChanges();
  const savedRate = { amount_minor: 3500, unit: 'hour' };
  const endpoint = '/api/v1/lessons/lesson-1/confirmed-resources';
  const data = {
    lesson: {
      title: 'Juniors',
      participant_count: 7,
      business_timezone: 'Asia/Singapore',
      starts_at: '2026-12-01T11:00:00Z',
      ends_at: '2026-12-01T12:00:00Z',
    },
    version: 3,
    players_per_court_override: 5,
    players_per_coach_override: null,
    capacity: [
      { kind: 'court', required: 2 },
      { kind: 'coach', required: 1 },
    ],
    assignments: [
      {
        kind: 'coach',
        name: 'Mei',
        resource_id: 'a',
        status: 'proposed',
        rate_override: savedRate,
        is_active: true,
        venue_matches: true,
        conflicts: [],
      },
    ],
    candidates: [{ kind: 'court', name: 'Court 2', resource_id: 'b', conflicts: [] }],
  };
  http.expectOne(endpoint + '?kind=court').flush({
    resources: data,
    other_dates: [
      { lesson_id: 'other', version: 5, local_date: '2026-12-08', court_names: ['Court 1'] },
      { lesson_id: 'unselected', version: 9, local_date: '2026-12-15', court_names: [] },
    ],
    preferred_coach_ids: [],
  });
  await fixture.whenStable();
  expect(panel.querySelector('input[value="other"]')?.closest('label')?.textContent).toContain(
    'Tue, 8 Dec 2026',
  );
  panel.querySelector<HTMLInputElement>('fieldset input')!.click();
  panel.querySelector<HTMLDetailsElement>('details')!.open = true;
  panel.querySelector<HTMLInputElement>('details input')!.click();
  await fixture.whenStable();
  panel.querySelector<HTMLButtonElement>('button.primary')!.click();
  const pending = http.expectOne(endpoint);
  expect(pending.request.method).toBe('PUT');
  expect(pending.request.body).toEqual({
    version: 3,
    kind: 'court',
    resource_ids: ['b'],
    other_dates: [{ lesson_id: 'other', version: 5 }],
  });
  pending.flush(
    { code: 'stale_version', detail: 'Changed elsewhere' },
    { status: 409, statusText: 'Conflict' },
  );
  await fixture.whenStable();
  expect(panel.querySelector('button.primary')?.hasAttribute('disabled')).toBe(true);
  expect(panel.querySelector<HTMLInputElement>('fieldset input')?.checked).toBe(true);
  expect(panel.textContent).toContain('Discard and reload');
  http.verify();
});
