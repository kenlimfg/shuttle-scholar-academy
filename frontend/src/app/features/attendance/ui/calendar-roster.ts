import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  inject,
  input,
  InputSignal,
  OnChanges,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { WorkspaceNavigation, WorkspaceView } from '../../../workspace-navigation';
import { finalize, map, Observable, Subscription } from 'rxjs';

import { authErrorMessage } from '../../accounts/data-access/auth-error';
import { ResourceLesson } from '../../planning/data-access/lesson-resource.models';
import { AttendanceApi } from '../data-access/attendance-api';
import { PublishedLessonChange } from './published-lesson-change';
import {
  AdvanceNoticeOptions,
  AttendanceMark,
  AttendanceParticipant,
  AttendanceRoster,
  AttendanceStatus,
  BookingStatus,
  ChangedLesson,
  MoveResult,
  WeeklyMoveOption,
} from '../data-access/attendance.models';

interface SavedMarks {
  readonly version: number;
  readonly previous: readonly AttendanceMark[];
}

enum LessonChangeAction {
  Reschedule = 'reschedule',
  Cancel = 'cancel',
}

@Component({
  selector: 'app-calendar-roster',
  imports: [PublishedLessonChange],
  templateUrl: './calendar-roster.html',
  styleUrl: './calendar-roster.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CalendarRoster implements OnChanges {
  readonly lessonId: InputSignal<string> = input.required<string>();
  readonly back: OutputEmitterRef<void> = output<void>();
  readonly addStudent: OutputEmitterRef<void> = output<void>();
  readonly busyChange: OutputEmitterRef<boolean> = output<boolean>();
  readonly rosterChanged: OutputEmitterRef<AttendanceRoster> = output<AttendanceRoster>();
  readonly lessonChanged: OutputEmitterRef<ChangedLesson> = output<ChangedLesson>();
  protected readonly lessonChange: WritableSignal<LessonChangeAction | null> = signal(null);
  protected readonly changeAction: typeof LessonChangeAction = LessonChangeAction;
  private readonly api: AttendanceApi = inject(AttendanceApi);
  private readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readRequest: Subscription | null = null;
  protected readonly roster: WritableSignal<AttendanceRoster | null> = signal(null);
  protected readonly busy: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly message: WritableSignal<string> = signal('');
  protected readonly undo: WritableSignal<SavedMarks | null> = signal(null);
  protected readonly selected: WritableSignal<AttendanceParticipant | null> = signal(null);
  protected readonly options: WritableSignal<AdvanceNoticeOptions | null> = signal(null);
  protected readonly showMoves: WritableSignal<boolean> = signal(false);
  protected readonly targetId: WritableSignal<string> = signal('');
  protected readonly moveMonth: WritableSignal<string | null> = signal(null);
  private readonly agreedTargets: WritableSignal<readonly WeeklyMoveOption[] | null> = signal(null);
  protected readonly targets: Signal<readonly WeeklyMoveOption[] | null> = computed(() =>
    this.moveMonth() !== null ? this.agreedTargets() : (this.options()?.lessons ?? null),
  );
  protected readonly status: typeof AttendanceStatus = AttendanceStatus;
  protected readonly visible: Signal<readonly AttendanceParticipant[]> = computed(
    () =>
      this.roster()?.participants.filter(
        (p: AttendanceParticipant): boolean =>
          p.effective_included ||
          p.advance_notice === true ||
          p.booking_status === BookingStatus.Moved,
      ) ?? [],
  );
  protected readonly unmarked: Signal<readonly AttendanceParticipant[]> = computed(() =>
    this.visible().filter(
      (p: AttendanceParticipant): boolean =>
        p.effective_included && p.attendance_status === AttendanceStatus.Unmarked,
    ),
  );
  protected readonly upcoming: Signal<boolean> = computed((): boolean => {
    const lesson: ResourceLesson | undefined = this.roster()?.lesson;
    if (!lesson) return false;
    const day: Intl.DateTimeFormat = new Intl.DateTimeFormat('sv-SE', {
      timeZone: lesson.business_timezone,
    });
    return day.format(new Date(lesson.starts_at)) >= day.format(new Date());
  });
  protected readonly canChangeLesson: Signal<boolean> = computed(
    (): boolean =>
      this.upcoming() &&
      !this.visible().some(
        (person: AttendanceParticipant): boolean =>
          person.booking_status !== BookingStatus.Moved &&
          person.attendance_status !== AttendanceStatus.Unmarked,
      ),
  );

  ngOnChanges(): void {
    this.reload();
  }

  protected reload(): void {
    this.readRequest?.unsubscribe();
    this.roster.set(null);
    this.lessonChange.set(null);
    this.clearOptions();
    this.undo.set(null);
    this.message.set('');
    this.error.set(null);
    this.readRequest = this.api
      .get(this.lessonId())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (roster: AttendanceRoster): void => this.roster.set(roster),
        error: (error: unknown): void =>
          this.error.set(authErrorMessage(error, 'Could not load this lesson.')),
      });
  }

  protected dateText(lesson: ResourceLesson): string {
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      timeZone: lesson.business_timezone,
    }).format(new Date(lesson.starts_at));
  }

  protected timeText(lesson: ResourceLesson): string {
    return new Intl.DateTimeFormat('en-SG', {
      hour: 'numeric',
      minute: '2-digit',
      timeZone: lesson.business_timezone,
    }).format(new Date(lesson.starts_at));
  }

  protected mark(people: readonly AttendanceParticipant[], status: AttendanceStatus): void {
    const roster: AttendanceRoster | null = this.roster();
    const changes: readonly AttendanceParticipant[] = people.filter(
      (p: AttendanceParticipant): boolean => p.effective_included && p.attendance_status !== status,
    );
    if (!roster || changes.length === 0) return;
    const previous: AttendanceMark[] = changes.map((p) => ({
      participant_id: p.id,
      status: p.attendance_status,
    }));
    const marks: AttendanceMark[] = changes.map((p) => ({ participant_id: p.id, status }));
    this.save(
      this.api.markRoster(roster.lesson.id, roster.version, marks),
      'Saved · ' +
        (changes.length === 1 ? changes[0].student_name : changes.length + ' students') +
        ' marked ' +
        status +
        '.',
      previous,
    );
  }

  protected undoMarks(): void {
    const changes: SavedMarks | null = this.undo();
    if (changes)
      this.save(
        this.api.markRoster(this.lessonId(), changes.version, changes.previous),
        'Attendance change undone.',
      );
  }

  protected openOptions(participant: AttendanceParticipant): void {
    if (this.busy() || this.error()) return;
    this.readRequest?.unsubscribe();
    this.clearOptions();
    this.selected.set(participant);
    this.readRequest = this.api
      .noticeOptions(participant.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (options: AdvanceNoticeOptions): void => {
          if (options.version !== this.roster()?.version) {
            this.error.set('This roster changed. Reload it before choosing a replacement.');
          } else {
            this.options.set(options);
          }
        },
        error: (error: unknown): void =>
          this.error.set(authErrorMessage(error, 'Could not load booking options.')),
      });
  }

  protected reviewDates(month: string): void {
    this.navigation.planningMonth.set(month);
    this.navigation.navigate(WorkspaceView.MonthlyPlanning, { month, lessonId: this.lessonId() });
  }

  protected openAgreedMove(participant: AttendanceParticipant): void {
    const roster: AttendanceRoster | null = this.roster();
    if (!roster || this.busy() || this.error()) return;
    this.clearOptions();
    this.selected.set(participant);
    this.showMoves.set(true);
    const localDate: string = new Intl.DateTimeFormat('sv-SE', {
      timeZone: roster.lesson.business_timezone,
    }).format(new Date(roster.lesson.starts_at));
    this.loadMoveMonth(localDate.slice(0, 7));
  }

  protected loadMoveMonth(month: string): void {
    const person: AttendanceParticipant | null = this.selected();
    if (!person || this.busy()) return;
    this.readRequest?.unsubscribe();
    this.moveMonth.set(month);
    this.agreedTargets.set(null);
    this.targetId.set('');
    this.error.set(null);
    if (!month) return;
    this.readRequest = this.api
      .moveOptions(person.id, month)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (options: readonly WeeklyMoveOption[]): void => this.agreedTargets.set(options),
        error: (error: unknown): void =>
          this.error.set(authErrorMessage(error, 'Could not load replacement lessons.')),
      });
  }

  protected clearOptions(): void {
    this.readRequest?.unsubscribe();
    this.selected.set(null);
    this.options.set(null);
    this.showMoves.set(false);
    this.moveMonth.set(null);
    this.agreedTargets.set(null);
    this.targetId.set('');
  }

  protected recordNotice(): void {
    const participant: AttendanceParticipant | null = this.selected();
    const options: AdvanceNoticeOptions | null = this.options();
    if (!participant || !options) return;
    this.save(
      this.api.recordNotice(participant.id, options),
      options.can_carry_over
        ? 'Paid lesson carried forward. No bill has been adjusted.'
        : 'Saved as not coming. No bill has been adjusted.',
    );
  }

  protected move(lessonId: string): void {
    const participant: AttendanceParticipant | null = this.selected();
    const version: number | undefined = this.roster()?.version;
    const target: WeeklyMoveOption | undefined = this.targets()?.find(
      (item) => item.lesson.id === lessonId,
    );
    if (!participant || version === undefined || !target) return;
    const month: string | null = this.moveMonth();
    const source: Observable<AttendanceRoster> = this.api
      .move(participant.id, {
        version,
        target_lesson_id: target.lesson.id,
        target_version: target.version,
        ...(month ? { target_month: month } : { same_week: true }),
      })
      .pipe(map((result: MoveResult): AttendanceRoster => result.source));
    this.save(
      source,
      participant.student_name +
        ' moved to ' +
        this.dateText(target.lesson) +
        '. No second charge.',
    );
  }

  protected restorePlace(participant: AttendanceParticipant): void {
    const roster: AttendanceRoster | null = this.roster();
    if (roster)
      this.save(
        this.api.restorePlace(participant.id, roster.version),
        'Place restored. Any unused rollover from this notice was reversed.',
      );
  }

  private save(
    request: Observable<AttendanceRoster>,
    message: string,
    previous?: readonly AttendanceMark[],
  ): void {
    if (this.busy() || this.error()) return;
    this.busy.set(true);
    this.busyChange.emit(true);
    this.message.set('');
    this.undo.set(null);
    request
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize((): void => {
          this.busy.set(false);
          if (!this.destroyRef.destroyed) this.busyChange.emit(false);
        }),
      )
      .subscribe({
        next: (roster: AttendanceRoster): void => {
          this.clearOptions();
          this.roster.set(roster);
          this.undo.set(previous ? { version: roster.version, previous } : null);
          this.message.set(message);
          this.rosterChanged.emit(roster);
        },
        error: (error: unknown): void =>
          this.error.set(
            authErrorMessage(
              error,
              'Could not verify the save. Reload this roster to see the latest record.',
            ),
          ),
      });
  }
}
