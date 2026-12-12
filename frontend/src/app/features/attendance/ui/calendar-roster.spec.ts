import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { AttendanceStatus } from '../data-access/attendance.models';
import { CalendarRoster } from './calendar-roster';
import { WorkspaceNavigation, WorkspaceView } from '../../../workspace-navigation';

describe('CalendarRoster', () => {
  let fixture: ComponentFixture<CalendarRoster>;
  let http: HttpTestingController;
  let element: HTMLElement;

  function flushRoster(request: TestRequest, version: number, status: AttendanceStatus): void {
    request.flush({
      version,
      lesson: {
        id: 'one',
        title: 'Saturday juniors',
        starts_at: '2026-12-12T01:00:00Z',
        business_timezone: 'Asia/Singapore',
        participant_count: 2,
      },
      participants: [
        {
          id: 'amy',
          student_name: 'Amy',
          kind: 'regular',
          effective_included: true,
          attendance_status: 'absent',
        },
        {
          id: 'jay',
          student_name: 'Jay',
          kind: 'regular',
          effective_included: true,
          attendance_status: status,
        },
        {
          id: 'mei',
          student_name: 'Mei',
          kind: 'regular',
          effective_included: false,
          advance_notice: true,
          paid_rollover: true,
          attendance_status: 'unmarked',
        },
      ],
      history: [],
    });
    fixture.detectChanges();
  }

  function button(label: string): HTMLButtonElement {
    const match: HTMLButtonElement | undefined = [...element.querySelectorAll('button')].find(
      (item) => item.textContent?.trim() === label,
    );
    expect(match).toBeDefined();
    return match!;
  }

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [CalendarRoster],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(CalendarRoster);
    fixture.componentRef.setInput('lessonId', 'one');
    fixture.detectChanges();
    element = fixture.nativeElement as HTMLElement;
    http = TestBed.inject(HttpTestingController);
    flushRoster(http.expectOne('/api/v1/lessons/one/attendance'), 4, AttendanceStatus.Unmarked);
  });
  afterEach(() => http.verify());

  it('allows changes to an unmarked class when an absent student has already moved away', () => {
    fixture.componentRef.setInput('lessonId', 'future');
    fixture.detectChanges();
    http.expectOne('/api/v1/lessons/future/attendance').flush({
      version: 2,
      lesson: {
        id: 'future',
        title: 'Tuesday group',
        starts_at: '2099-12-29T11:00:00Z',
        business_timezone: 'Asia/Singapore',
        participant_count: 1,
      },
      participants: [
        {
          id: 'amy',
          student_name: 'Amy',
          effective_included: false,
          booking_status: 'moved',
          attendance_status: 'absent',
        },
        {
          id: 'jay',
          student_name: 'Jay',
          effective_included: true,
          booking_status: 'booked',
          attendance_status: 'unmarked',
        },
      ],
      history: [],
    });
    fixture.detectChanges();
    expect(element.textContent).toContain('Moved to another lesson');
    button('Reschedule lesson').click();
    fixture.detectChanges();
    expect(element.querySelector('#new-lesson-date')).not.toBeNull();
  });

  it('saves one batch for only the unmarked expected students and restores just those marks', () => {
    expect(element.textContent).toContain('Paid lesson carried forward');
    button('All Present').click();
    const save: TestRequest = http.expectOne('/api/v1/lessons/one/attendance-marks');
    expect(save.request.body).toEqual({
      version: 4,
      marks: [{ participant_id: 'jay', status: 'present' }],
    });
    flushRoster(save, 5, AttendanceStatus.Present);
    expect(button('All Present').disabled).toBe(true);
    button('Undo').click();
    const undo: TestRequest = http.expectOne('/api/v1/lessons/one/attendance-marks');
    expect(undo.request.body).toEqual({
      version: 5,
      marks: [{ participant_id: 'jay', status: 'unmarked' }],
    });
    flushRoster(undo, 6, AttendanceStatus.Unmarked);
    expect(button('All Present').disabled).toBe(false);
  });

  it('directs an unconfirmed student to planning without releasing their place or granting credit', () => {
    button("Can't attend").click();
    http.expectOne('/api/v1/participants/amy/advance-notice').flush({
      version: 4,
      bill_version: null,
      reply_month: '2026-12',
      can_carry_over: false,
      lessons: [],
      payment_note: 'Review the dates first.',
    });
    fixture.detectChanges();
    expect(element.textContent).not.toContain('Mark as not coming');
    button('Review dates in month plan').click();
    const navigation: WorkspaceNavigation = TestBed.inject(WorkspaceNavigation);
    expect(navigation.planningMonth()).toBe('2026-12');
    expect(navigation.request()?.view).toBe(WorkspaceView.MonthlyPlanning);
  });

  it('does not claim a failed save or let an obsolete Undo overwrite another editor', () => {
    button('All Present').click();
    http
      .expectOne('/api/v1/lessons/one/attendance-marks')
      .flush({ detail: 'This roster changed.' }, { status: 409, statusText: 'Conflict' });
    fixture.detectChanges();
    expect(element.querySelector('[role=alert]')?.textContent).toContain('This roster changed');
    expect(button('All Present').disabled).toBe(true);
    button('Reload roster').click();
    flushRoster(http.expectOne('/api/v1/lessons/one/attendance'), 5, AttendanceStatus.Present);
    expect(
      [...element.querySelectorAll('button')].some((item) => item.textContent?.trim() === 'Undo'),
    ).toBe(false);
  });
});
