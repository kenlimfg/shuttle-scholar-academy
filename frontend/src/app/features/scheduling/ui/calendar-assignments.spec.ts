import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { expect, it } from 'vitest';
import { CalendarAssignments } from './calendar-assignments';

it('records a new booked court without deleting existing proposals or overriding saved rates', async (): Promise<void> => {
  TestBed.configureTestingModule({
    imports: [CalendarAssignments],
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture: ComponentFixture<CalendarAssignments> =
    TestBed.createComponent(CalendarAssignments);
  const http: HttpTestingController = TestBed.inject(HttpTestingController);
  const panel: HTMLElement = fixture.nativeElement;
  fixture.componentRef.setInput('lessonId', 'lesson-1');
  fixture.detectChanges();
  const savedRate = { amount_minor: 3500, unit: 'hour' };
  const endpoint = '/api/v1/lessons/lesson-1/resources';
  const data = {
    lesson: { title: 'Juniors', participant_count: 7 },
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
  http.expectOne(endpoint).flush(data);
  await fixture.whenStable();
  panel.querySelector<HTMLInputElement>('fieldset input')!.click();
  await fixture.whenStable();
  panel.querySelector<HTMLButtonElement>('button.primary')!.click();
  const pending = http.expectOne(endpoint);
  expect(pending.request.method).toBe('PUT');
  expect(pending.request.body).toEqual({
    version: 3,
    players_per_court_override: 5,
    players_per_coach_override: null,
    assignments: [
      { kind: 'coach', resource_id: 'a', status: 'proposed', rate_override: savedRate },
      { kind: 'court', resource_id: 'b', status: 'confirmed', rate_override: null },
    ],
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
