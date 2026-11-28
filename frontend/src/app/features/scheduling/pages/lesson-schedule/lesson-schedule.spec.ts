import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { DataMode } from '../../../accounts/data-access/auth.models';

import { LessonListResponse } from '../../data-access/lesson-api';
import { LessonSchedule } from './lesson-schedule';

const sampleResponse: LessonListResponse = {
  data_mode: DataMode.Sample,
  business_timezone: 'Asia/Singapore',
  lessons: [
    {
      id: 'sample-lesson-001',
      title: 'Adult group',
      starts_at: '2026-12-05T01:00:00Z',
      ends_at: '2026-12-05T02:00:00Z',
      venue_name: 'Sample Sports Hall',
      participant_count: 6,
    },
  ],
};

describe('Lesson schedule', (): void => {
  let fixture: ComponentFixture<LessonSchedule>;
  let http: HttpTestingController;
  let element: HTMLElement;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [LessonSchedule],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });

    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(LessonSchedule);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach((): void => {
    http.verify();
  });

  function expectLessonsRequest(): TestRequest {
    const request: TestRequest = http.expectOne('/api/v1/lessons');
    expect(request.request.method).toBe('GET');
    return request;
  }

  function renderedText(): string {
    return element.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  }

  it('announces loading until the lesson request completes', async (): Promise<void> => {
    expect(element.querySelector('[role="status"]')?.textContent).toContain('Loading lessons');
    expect(element.querySelector('article')).toBeNull();

    expectLessonsRequest().flush(sampleResponse);
    await fixture.whenStable();

    expect(element.querySelector('[role="status"]')).toBeNull();
    expect(element.querySelector('article')).not.toBeNull();
  });

  it('renders the API lesson with its venue, headcount, and Singapore date and time', async (): Promise<void> => {
    expectLessonsRequest().flush(sampleResponse);
    await fixture.whenStable();

    expect(renderedText()).toContain('Adult group');
    expect(renderedText()).toContain('Sample Sports Hall');
    expect(renderedText()).toContain('6 players');
    expect(renderedText()).toMatch(/Saturday,? 5 December 2026/);
    expect(renderedText()).toMatch(/9:00\s*am/);
    expect(renderedText()).toMatch(/10:00\s*am/);
    expect(renderedText()).toContain('Singapore Standard Time');
    expect(element.querySelector('article')?.getAttribute('aria-labelledby')).toBe(
      'lesson-title-sample-lesson-001',
    );
  });

  it('uses the timezone returned by the API, including a different calendar date', async (): Promise<void> => {
    expectLessonsRequest().flush({ ...sampleResponse, business_timezone: 'America/Los_Angeles' });
    await fixture.whenStable();

    expect(renderedText()).toMatch(/Friday,? 4 December 2026/);
    expect(renderedText()).toMatch(/5:00\s*pm/);
    expect(renderedText()).toMatch(/6:00\s*pm/);
    expect(renderedText()).toContain('Pacific Standard Time');
    expect(renderedText()).not.toContain('Singapore Standard Time');
  });

  it('keeps an unassigned venue visible without inventing a location', async (): Promise<void> => {
    expectLessonsRequest().flush({
      ...sampleResponse,
      lessons: [{ ...sampleResponse.lessons[0], venue_name: null }],
    });
    await fixture.whenStable();

    expect(element.querySelector('.venue')?.textContent).toContain('Venue not set');
    expect(renderedText()).not.toContain('Sample Sports Hall');
  });

  it('shows an empty schedule without inserting fallback lessons', async (): Promise<void> => {
    expectLessonsRequest().flush({ ...sampleResponse, lessons: [] });
    await fixture.whenStable();

    expect(element.querySelector('[role="status"]')?.textContent).toContain('No lessons scheduled');
    expect(element.querySelector('article')).toBeNull();
    expect(renderedText()).not.toContain('Adult group');
  });

  it('shows a recoverable error and reloads from the API when Retry is selected', async (): Promise<void> => {
    expectLessonsRequest().flush('Unavailable', { status: 503, statusText: 'Service Unavailable' });
    await fixture.whenStable();

    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to load lessons',
    );
    expect(element.querySelector('article')).toBeNull();

    const retryButton: HTMLButtonElement | null =
      element.querySelector<HTMLButtonElement>('button');
    expect(retryButton?.textContent).toBe('Retry');
    retryButton?.click();
    fixture.detectChanges();

    expect(element.querySelector('[role="status"]')?.textContent).toContain('Loading lessons');
    expectLessonsRequest().flush(sampleResponse);
    await fixture.whenStable();

    expect(element.querySelector('[role="alert"]')).toBeNull();
    expect(renderedText()).toContain('Adult group');
    expect(renderedText()).toContain('6 players');
  });

  it('reports a connection failure without presenting invented lesson data', async (): Promise<void> => {
    expectLessonsRequest().error(new ProgressEvent('error'));
    await fixture.whenStable();

    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to load lessons',
    );
    expect(element.querySelector('article')).toBeNull();
  });
});
