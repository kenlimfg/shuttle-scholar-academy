import {
  afterRenderEffect,
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  viewChild,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Subscription } from 'rxjs';

import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';
import { UserRole } from '../../../accounts/data-access/auth.models';
import { AuthService } from '../../../accounts/data-access/auth.service';
import { AttendanceRoster } from '../../../attendance/data-access/attendance.models';
import { LessonParticipantAddition } from '../../../attendance/ui/lesson-participant-addition';
import { CalendarRoster } from '../../../attendance/ui/calendar-roster';
import { MonthlyPlanStatus } from '../../../planning/data-access/monthly-plan.models';
import { ResourceKind } from '../../../planning/data-access/lesson-resource.models';
import { DatedLessonEditor } from './dated-lesson-editor';
import { CalendarAssignments } from '../../ui/calendar-assignments';
import { CurrencyFigures, LessonFigures } from '../../../reporting/data-access/reporting.models';
import { CalendarDay, CalendarLesson, CalendarResponse } from '../../data-access/calendar.models';
import { LessonApi } from '../../data-access/lesson-api';

enum CalendarEditor {
  Student = 'student',
  Lesson = 'lesson',
}

enum ScheduleStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface LoadingScheduleState {
  readonly status: ScheduleStatus.Loading;
}

interface ReadyScheduleState {
  readonly status: ScheduleStatus.Ready;
  readonly response: CalendarResponse;
}

interface ErrorScheduleState {
  readonly status: ScheduleStatus.Error;
}

type ScheduleState = LoadingScheduleState | ReadyScheduleState | ErrorScheduleState;
type CalendarFigures = CurrencyFigures | LessonFigures;

interface LessonViewModel extends CalendarLesson {
  readonly dateLabel: string;
  readonly startTimeLabel: string;
  readonly endTimeLabel: string;
  readonly timeZoneLabel: string;
  readonly participantLabel: string;
  readonly shortageLabel: string;
}

interface CalendarDayViewModel {
  readonly date: string;
  readonly dayNumber: number;
  readonly dateLabel: string;
  readonly summary: CalendarDay | null;
  readonly lessons: readonly LessonViewModel[];
  readonly hasShortage: boolean;
  readonly currentWeek: boolean;
}

interface ScheduleViewModel {
  readonly monthLabel: string;
  readonly timeZoneLabel: string;
  readonly leadingDays: readonly number[];
  readonly days: readonly CalendarDayViewModel[];
  readonly bookableLessons: readonly LessonViewModel[];
  readonly today: string;
  readonly planningLabel: string;
  readonly hasShortages: boolean;
}

@Component({
  selector: 'app-lesson-schedule',
  imports: [LessonParticipantAddition, CalendarRoster, CalendarAssignments, DatedLessonEditor],
  templateUrl: './lesson-schedule.html',
  styleUrl: './lesson-schedule.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LessonSchedule {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly lessonApi: LessonApi = inject(LessonApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly auth: AuthService = inject(AuthService);
  private readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  private calendarRefreshSubscription: Subscription | null = null;
  private readonly dialogElement: Signal<ElementRef<HTMLDialogElement> | undefined> =
    viewChild<ElementRef<HTMLDialogElement>>('dayDialog');
  private readonly keepEditingButton: Signal<ElementRef<HTMLButtonElement> | undefined> =
    viewChild<ElementRef<HTMLButtonElement>>('keepEditingButton');
  private dialogOpener: HTMLElement | null = null;
  private discardOpener: HTMLElement | null = null;

  protected readonly scheduleStatus: typeof ScheduleStatus = ScheduleStatus;
  protected readonly workspaceView: typeof WorkspaceView = WorkspaceView;
  protected readonly weekdays: readonly string[] = [
    'Mon',
    'Tue',
    'Wed',
    'Thu',
    'Fri',
    'Sat',
    'Sun',
  ];
  protected readonly month: WritableSignal<string> = signal(this.navigation.calendarMonth() ?? '');
  protected readonly selectedDate: WritableSignal<string | null> = signal(
    this.navigation.calendarDay(),
  );
  protected readonly dayOpen: WritableSignal<boolean> = this.navigation.calendarDayOpen;
  protected readonly rosterLessonId: WritableSignal<string> = signal(
    this.navigation.lessonFor(WorkspaceView.Schedule)?.lessonId ?? '',
  );
  protected readonly assignmentLessonId: WritableSignal<string> = signal('');
  protected readonly resourceKind: typeof ResourceKind = ResourceKind;
  protected readonly assignmentKind: WritableSignal<ResourceKind> = signal(ResourceKind.Court);
  protected readonly panelBusy: WritableSignal<boolean> = signal(false);
  protected readonly dayNotice: WritableSignal<string> = signal('');
  protected readonly editorKind: typeof CalendarEditor = CalendarEditor;
  protected readonly editor: WritableSignal<CalendarEditor | null> = signal(null);
  protected readonly additionLessonId: WritableSignal<string> = signal('');
  protected readonly pendingAddition: WritableSignal<boolean> = signal(false);
  protected readonly savingAddition: WritableSignal<boolean> = signal(false);
  protected readonly closeRequested: WritableSignal<boolean> = signal(false);
  protected readonly refreshError: WritableSignal<string | null> = signal(null);
  protected readonly calendarRefreshing: WritableSignal<boolean> = signal(false);
  protected readonly owner: Signal<boolean> = computed(
    (): boolean => this.auth.session()?.user.role === UserRole.Owner,
  );
  protected readonly state: WritableSignal<ScheduleState> = signal<ScheduleState>({
    status: ScheduleStatus.Loading,
  });
  protected readonly schedule: Signal<ScheduleViewModel | null> = computed(
    (): ScheduleViewModel | null => this.buildScheduleViewModel(),
  );
  protected readonly selectedDay: Signal<CalendarDayViewModel | null> = computed(
    (): CalendarDayViewModel | null =>
      this.schedule()?.days.find(
        (day: CalendarDayViewModel): boolean => day.date === this.selectedDate(),
      ) ?? null,
  );
  protected readonly additionLesson: Signal<LessonViewModel | null> = computed(
    (): LessonViewModel | null =>
      this.schedule()?.bookableLessons.find(
        (lesson: LessonViewModel): boolean => lesson.id === this.additionLessonId(),
      ) ?? null,
  );

  constructor() {
    afterRenderEffect((): void => {
      const button: HTMLButtonElement | undefined = this.keepEditingButton()?.nativeElement;
      if (button) {
        button.focus();
      } else if (this.discardOpener) {
        this.discardOpener.focus();
        this.discardOpener = null;
      }
    });
    effect((): void => {
      const dialog: HTMLDialogElement | undefined = this.dialogElement()?.nativeElement;
      if (this.editor() && dialog && !dialog.open) dialog.showModal();
    });
    effect((): void =>
      this.pendingChangesChange.emit(
        this.pendingAddition() || this.savingAddition() || this.panelBusy(),
      ),
    );
    this.loadLessons();
  }

  protected changeMonth(event: Event): void {
    const input: HTMLInputElement = event.target as HTMLInputElement;
    if (
      this.state().status === ScheduleStatus.Loading ||
      !/^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(input.value)
    ) {
      input.value = this.month();
      return;
    }
    this.openMonth(input.value);
  }

  protected moveMonth(offset: number): void {
    if (!this.month() || this.state().status === ScheduleStatus.Loading) return;
    const date: Date = new Date(`${this.month()}-01T12:00:00Z`);
    date.setUTCMonth(date.getUTCMonth() + offset);
    const year: number = date.getUTCFullYear();
    if (year < 1 || year > 9999) return;
    this.openMonth(
      `${year.toString().padStart(4, '0')}-${(date.getUTCMonth() + 1).toString().padStart(2, '0')}`,
    );
  }

  protected openMonth(month: string): void {
    if (this.panelBusy()) return;
    this.month.set(month);
    this.selectedDate.set(null);
    this.navigation.calendarDay.set(null);
    this.dayOpen.set(false);
    this.rosterLessonId.set('');
    this.assignmentLessonId.set('');
    this.loadLessons();
  }

  protected loadLessons(): void {
    this.calendarRefreshSubscription?.unsubscribe();
    this.dayNotice.set('');
    this.refreshError.set(null);
    this.state.set({ status: ScheduleStatus.Loading });
    this.lessonApi
      .getCalendar(this.month() || undefined)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: CalendarResponse): void => {
          this.month.set(response.month);
          this.navigation.calendarMonth.set(response.month);
          if (this.selectedDate()?.slice(0, 7) !== response.month) {
            this.navigation.calendarDay.set(null);
            this.dayOpen.set(false);
            this.selectedDate.set(
              response.today?.startsWith(response.month) ? response.today : response.month + '-01',
            );
          }
          this.state.set({ status: ScheduleStatus.Ready, response });
        },
        error: (): void => this.state.set({ status: ScheduleStatus.Error }),
      });
  }

  protected selectDay(date: string): void {
    if (this.pendingAddition() || this.savingAddition() || this.panelBusy()) return;
    this.selectedDate.set(date);
    this.dayNotice.set('');
    this.navigation.calendarDay.set(date);
    this.dayOpen.set(true);
    this.rosterLessonId.set('');
    this.assignmentLessonId.set('');
    this.focusAfterRender('day-title');
  }

  protected backToCalendar(): void {
    this.dayOpen.set(false);
    this.focusAfterRender('day-' + this.selectedDate());
  }

  protected openRoster(lesson: LessonViewModel): void {
    if (!this.owner() || !lesson.workflow_month || this.panelBusy()) return;
    this.rosterLessonId.set(lesson.id);
    this.dayOpen.set(true);
    this.navigation.calendarDay.set(lesson.local_date);
    this.focusAfterRender('calendar-detail');
  }

  protected openAssignments(lesson: LessonViewModel, kind: ResourceKind): void {
    if (!this.owner() || !lesson.workflow_month || this.panelBusy()) return;
    this.dayOpen.set(true);
    this.navigation.calendarDay.set(lesson.local_date);
    this.assignmentKind.set(kind);
    this.assignmentLessonId.set(lesson.id);
    this.focusAfterRender('calendar-detail');
  }

  protected backFromAssignments(saved: boolean): void {
    const id: string = this.assignmentLessonId();
    this.panelBusy.set(false);
    this.assignmentLessonId.set('');
    if (saved) {
      this.dayNotice.set(
        this.assignmentKind() === ResourceKind.Court ? 'Courts saved.' : 'Teaching coaches saved.',
      );
      this.refreshFigures();
    }
    this.focusAfterRender(this.assignmentKind() + '-' + id);
  }

  protected openRosterAddition(id: string): void {
    const lesson: LessonViewModel | undefined = this.selectedDay()?.lessons.find(
      (item) => item.id === id,
    );
    if (lesson) this.openAddition(lesson);
  }

  protected backFromRoster(): void {
    if (this.panelBusy()) return;
    const id: string = this.rosterLessonId();
    this.rosterLessonId.set('');
    this.focusAfterRender('open-lesson-' + id);
  }

  protected openDatedLesson(): void {
    if (!this.owner() || !this.selectedDate()) return;
    this.openDialog(CalendarEditor.Lesson);
  }

  protected publishedLessonChanged(date: string, rescheduled: boolean): void {
    this.panelBusy.set(false);
    this.selectDay(date);
    this.month.set(date.slice(0, 7));
    this.loadLessons();
    this.dayNotice.set(
      rescheduled
        ? 'Lesson rescheduled. Record the courts and teaching coaches for this date.'
        : 'Lesson cancelled.',
    );
  }

  protected datedLessonCreated(date: string): void {
    this.pendingAddition.set(false);
    this.savingAddition.set(false);
    this.finishClose();
    this.selectedDate.set(date);
    this.navigation.calendarDay.set(date);
    this.dayOpen.set(true);
    this.month.set(date.slice(0, 7));
    this.loadLessons();
    this.dayNotice.set('Lesson added.');
  }

  private focusAfterRender(id: string): void {
    requestAnimationFrame((): void => document.getElementById(id)?.focus());
  }

  protected openWorkspace(view: WorkspaceView, lesson: LessonViewModel): void {
    if (!this.owner() || this.pendingAddition() || this.savingAddition() || !lesson.workflow_month)
      return;
    this.navigation.calendarDay.set(lesson.local_date);
    this.dayOpen.set(true);
    this.navigation.navigate(view, { month: lesson.workflow_month, lessonId: lesson.id });
  }

  protected planThisMonth(): void {
    this.navigation.planningMonth.set(this.month());
    this.navigation.navigate(WorkspaceView.MonthlyPlanning);
  }

  protected openAddition(lesson?: LessonViewModel): void {
    if (!this.owner() || this.pendingAddition() || this.savingAddition()) return;
    if (lesson && !lesson.workflow_month) return;
    if (lesson) this.selectedDate.set(lesson.local_date);
    this.additionLessonId.set(lesson?.id ?? '');
    this.openDialog(CalendarEditor.Student);
  }

  protected chooseAdditionLesson(event: Event): void {
    const select: HTMLSelectElement = event.target as HTMLSelectElement;
    if (this.pendingAddition() || this.savingAddition()) {
      select.value = this.additionLessonId();
      return;
    }
    this.additionLessonId.set(select.value);
  }

  protected closeDialog(event?: Event): void {
    event?.preventDefault();
    if (this.savingAddition()) return;
    if (this.pendingAddition()) {
      if (!this.closeRequested()) {
        this.discardOpener =
          document.activeElement instanceof HTMLElement ? document.activeElement : null;
      }
      this.closeRequested.set(true);
      return;
    }
    this.finishClose();
  }

  protected discardAndClose(): void {
    if (this.savingAddition()) return;
    this.pendingAddition.set(false);
    this.finishClose();
  }

  protected updateCalendarFromRoster(roster: AttendanceRoster): void {
    this.pendingAddition.set(false);
    this.state.update((state: ScheduleState): ScheduleState => {
      if (state.status !== ScheduleStatus.Ready) return state;
      const previous: CalendarLesson | undefined = state.response.lessons.find(
        (lesson: CalendarLesson): boolean => lesson.id === roster.lesson.id,
      );
      if (!previous) return state;
      const difference: number = roster.lesson.participant_count - previous.participant_count;
      return {
        ...state,
        response: {
          ...state.response,
          lessons: state.response.lessons.map((lesson: CalendarLesson): CalendarLesson =>
            lesson.id === roster.lesson.id
              ? { ...lesson, participant_count: roster.lesson.participant_count }
              : lesson,
          ),
          days: state.response.days.map((day: CalendarDay): CalendarDay =>
            day.date === previous.local_date
              ? { ...day, participant_count: day.participant_count + difference }
              : day,
          ),
        },
      };
    });
    this.refreshFigures();
  }

  protected refreshFigures(): void {
    this.calendarRefreshSubscription?.unsubscribe();
    this.calendarRefreshing.set(true);
    this.refreshError.set(null);
    const requestedMonth: string = this.month();
    this.calendarRefreshSubscription = this.lessonApi
      .getCalendar(requestedMonth)
      .pipe(
        finalize((): void => this.calendarRefreshing.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (response: CalendarResponse): void => {
          if (this.month() !== requestedMonth) return;
          this.state.set({ status: ScheduleStatus.Ready, response });
        },
        error: (): void =>
          this.refreshError.set(
            'Calendar estimates could not be refreshed and may be out of date.',
          ),
      });
  }

  private openDialog(kind: CalendarEditor): void {
    if (!this.editor())
      this.dialogOpener =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
    this.closeRequested.set(false);
    this.editor.set(kind);
  }

  private finishClose(): void {
    this.discardOpener = null;
    this.dialogElement()?.nativeElement.close();
    this.editor.set(null);
    this.closeRequested.set(false);
    this.additionLessonId.set('');
    this.dialogOpener?.focus();
    if (this.rosterLessonId()) {
      requestAnimationFrame((): void =>
        document.querySelector<HTMLElement>('app-calendar-roster button')?.focus(),
      );
    }
    this.dialogOpener = null;
  }

  protected money(amount: number | null, currency: string): string {
    if (amount === null) return 'Incomplete';
    return `${currency} ${new Intl.NumberFormat('en-SG', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount / 100)}`;
  }

  protected costs(figures: CalendarFigures): string {
    return this.money(
      figures.confirmed_resource_cost_minor + figures.manual_lesson_cost_minor,
      figures.currency,
    );
  }

  private dateLabel(date: string): string {
    return new Intl.DateTimeFormat('en-SG', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      timeZone: 'UTC',
    }).format(new Date(`${date}T12:00:00Z`));
  }

  private timeZoneLabel(timeZone: string, date: Date): string {
    return (
      new Intl.DateTimeFormat('en-SG', { timeZone, timeZoneName: 'long' })
        .formatToParts(date)
        .find((part: Intl.DateTimeFormatPart): boolean => part.type === 'timeZoneName')?.value ??
      timeZone
    );
  }

  private lessonViewModel(lesson: CalendarLesson): LessonViewModel {
    const formatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZone: lesson.time_zone,
    });
    const start: Date = new Date(lesson.starts_at);
    return {
      ...lesson,
      dateLabel: this.dateLabel(lesson.local_date),
      startTimeLabel: formatter.format(start),
      endTimeLabel: formatter.format(new Date(lesson.ends_at)),
      timeZoneLabel: this.timeZoneLabel(lesson.time_zone, start),
      participantLabel: `${lesson.participant_count} ${lesson.participant_count === 1 ? 'student' : 'students'}`,
      shortageLabel: this.shortageLabel(lesson),
    };
  }

  private shortageLabel(lesson: CalendarLesson): string {
    if (!lesson.workflow_month) return '';
    const missing: string[] = [];
    if (lesson.courts_short)
      missing.push(`${lesson.courts_short} more ${lesson.courts_short === 1 ? 'court' : 'courts'}`);
    if (lesson.coaches_short)
      missing.push(
        `${lesson.coaches_short} more ${lesson.coaches_short === 1 ? 'coach' : 'coaches'}`,
      );
    return missing.length ? 'Needs ' + missing.join(' and ') : '';
  }

  private buildScheduleViewModel(): ScheduleViewModel | null {
    const state: ScheduleState = this.state();
    if (state.status !== ScheduleStatus.Ready) return null;
    const response: CalendarResponse = state.response;
    const monday: Date = new Date(response.today + 'T12:00:00Z');
    monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7));
    const sunday: Date = new Date(monday);
    sunday.setUTCDate(sunday.getUTCDate() + 6);
    const start: Date = new Date(`${response.month}-01T12:00:00Z`);
    const end: Date = new Date(start);
    end.setUTCMonth(end.getUTCMonth() + 1, 0);
    const lessons: readonly LessonViewModel[] = response.lessons.map(
      (lesson: CalendarLesson): LessonViewModel => this.lessonViewModel(lesson),
    );
    const days: CalendarDayViewModel[] = Array.from(
      { length: end.getUTCDate() },
      (_value: unknown, index: number): CalendarDayViewModel => {
        const date: string = `${response.month}-${(index + 1).toString().padStart(2, '0')}`;
        const dateLessons: readonly LessonViewModel[] = lessons.filter(
          (lesson: LessonViewModel): boolean => lesson.local_date === date,
        );
        const noon: Date = new Date(date + 'T12:00:00Z');
        return {
          date,
          dayNumber: index + 1,
          dateLabel: this.dateLabel(date),
          summary: response.days.find((day: CalendarDay): boolean => day.date === date) ?? null,
          lessons: dateLessons,
          currentWeek: noon >= monday && noon <= sunday,
          hasShortage:
            this.owner() &&
            dateLessons.some((lesson: LessonViewModel): boolean => !!lesson.shortageLabel),
        };
      },
    );
    return {
      today: response.today,
      planningLabel:
        response.plan_status === MonthlyPlanStatus.Draft
          ? 'Continue planning'
          : response.plan_status === MonthlyPlanStatus.Confirmed
            ? 'View plan'
            : 'Plan ' +
              new Intl.DateTimeFormat('en-SG', { month: 'long', timeZone: 'UTC' }).format(start),
      hasShortages: days.some((day: CalendarDayViewModel): boolean => day.hasShortage),
      monthLabel: new Intl.DateTimeFormat('en-SG', {
        month: 'long',
        year: 'numeric',
        timeZone: 'UTC',
      }).format(start),
      timeZoneLabel: this.timeZoneLabel(response.business_timezone, start),
      leadingDays: Array.from(
        { length: (start.getUTCDay() + 6) % 7 },
        (_value: unknown, index: number): number => index,
      ),
      days,
      bookableLessons: lessons.filter(
        (lesson: LessonViewModel): boolean => lesson.workflow_month !== null,
      ),
    };
  }
}
