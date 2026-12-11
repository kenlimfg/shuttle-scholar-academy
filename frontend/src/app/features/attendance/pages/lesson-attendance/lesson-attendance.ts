import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  LessonContext,
  WorkspaceNavigation,
  WorkspaceView,
} from '../../../../workspace-navigation';
import { finalize, forkJoin, Observable, Subscription } from 'rxjs';

import { CatalogApi } from '../../../academy/data-access/catalog-api';
import {
  CatalogList,
  FeeScope,
  ParticipationTypeRecord,
  RateUnit,
  StudentRecord,
} from '../../../academy/data-access/catalog.models';
import { amountInput, parseAmountMinor } from '../../../academy/ui/field-values';
import { LessonResourceApi } from '../../../planning/data-access/lesson-resource-api';
import {
  LessonResources,
  ResourceLesson,
  ResourceLessonList,
  ResourceKind,
} from '../../../planning/data-access/lesson-resource.models';
import { PlanningErrorCode } from '../../../planning/data-access/monthly-plan.models';
import { AttendanceApi } from '../../data-access/attendance-api';
import {
  AttendanceHistory,
  AttendanceParticipant,
  AttendanceRoster,
  AttendanceStatus,
  BookingStatus,
  MoveResult,
  ParticipationKind,
} from '../../data-access/attendance.models';

enum AttendanceLoadStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface AttendanceDraft {
  readonly participantId: string;
  readonly status: AttendanceStatus;
  readonly note: string;
}

interface AdditionDraft {
  readonly studentId: string;
  readonly kind: ParticipationKind.AdHoc | ParticipationKind.Trial;
  readonly participationTypeId: string;
  readonly fee: string;
}

interface MoveDraft {
  readonly participant: AttendanceParticipant;
  readonly month: string;
  readonly lessonId: string;
}

interface RosterLoad {
  readonly roster: AttendanceRoster;
  readonly students: CatalogList<StudentRecord>;
  readonly participationTypes: CatalogList<ParticipationTypeRecord>;
}

@Component({
  selector: 'app-lesson-attendance',
  templateUrl: './lesson-attendance.html',
  styleUrl: './lesson-attendance.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LessonAttendance {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: AttendanceApi = inject(AttendanceApi);
  private readonly catalog: CatalogApi = inject(CatalogApi);
  private readonly resourceApi: LessonResourceApi = inject(LessonResourceApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly entryLesson: LessonContext | null = inject(WorkspaceNavigation).lessonFor(
    WorkspaceView.Attendance,
  );
  private requestedLessonId: string | null = this.entryLesson?.lessonId ?? null;
  private readSubscription: Subscription | null = null;
  private destinationSubscription: Subscription | null = null;
  private resourceSubscription: Subscription | null = null;
  protected readonly loadStatus: typeof AttendanceLoadStatus = AttendanceLoadStatus;
  protected readonly attendanceStatus: typeof AttendanceStatus = AttendanceStatus;
  protected readonly bookingStatus: typeof BookingStatus = BookingStatus;
  protected readonly participationKind: typeof ParticipationKind = ParticipationKind;
  protected readonly resourceKind: typeof ResourceKind = ResourceKind;
  protected readonly month: WritableSignal<string> = signal(
    this.entryLesson?.month ?? this.currentMonth(),
  );
  protected readonly lessons: WritableSignal<readonly ResourceLesson[]> = signal([]);
  protected readonly selectedLesson: WritableSignal<string> = signal('');
  protected readonly roster: WritableSignal<AttendanceRoster | null> = signal(null);
  protected readonly unmarkedCount: Signal<number> = computed(
    (): number =>
      this.roster()?.participants.filter(
        (participant: AttendanceParticipant): boolean =>
          participant.effective_included &&
          participant.attendance_status === AttendanceStatus.Unmarked,
      ).length ?? 0,
  );
  protected readonly students: WritableSignal<readonly StudentRecord[]> = signal([]);
  protected readonly participationTypes: WritableSignal<readonly ParticipationTypeRecord[]> =
    signal([]);
  protected readonly status: WritableSignal<AttendanceLoadStatus> = signal(
    AttendanceLoadStatus.Loading,
  );
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly attendanceDraft: WritableSignal<AttendanceDraft | null> = signal(null);
  protected readonly additionDraft: WritableSignal<AdditionDraft | null> = signal(null);
  protected readonly moveDraft: WritableSignal<MoveDraft | null> = signal(null);
  protected readonly destinations: WritableSignal<readonly ResourceLesson[]> = signal([]);
  protected readonly target: WritableSignal<AttendanceRoster | null> = signal(null);
  protected readonly destinationLoading: WritableSignal<boolean> = signal(false);
  protected readonly destinationError: WritableSignal<string | null> = signal(null);
  protected readonly resources: WritableSignal<LessonResources | null> = signal(null);
  protected readonly resourceError: WritableSignal<string | null> = signal(null);
  protected readonly resourcesLoading: WritableSignal<boolean> = signal(false);
  protected readonly hasChanges: Signal<boolean> = computed(
    (): boolean =>
      this.attendanceDraft() !== null || this.additionDraft() !== null || this.moveDraft() !== null,
  );
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.saving() || this.status() === AttendanceLoadStatus.Loading,
  );
  protected readonly availableStudents: Signal<readonly StudentRecord[]> = computed(
    (): readonly StudentRecord[] => {
      const unavailableIds: Set<string> = new Set(
        this.roster()
          ?.participants.filter(
            (participant: AttendanceParticipant): boolean => !this.isUnusedExclusion(participant),
          )
          .map((participant: AttendanceParticipant): string => participant.student_id),
      );
      return this.students().filter(
        (student: StudentRecord): boolean => student.is_active && !unavailableIds.has(student.id),
      );
    },
  );
  protected readonly additionError: Signal<string | null> = computed((): string | null => {
    const draft: AdditionDraft | null = this.additionDraft();
    if (!draft) return null;
    if (!draft.studentId) return 'Choose a student.';
    if (
      !this.participationTypes().some(
        (type: ParticipationTypeRecord): boolean => type.id === draft.participationTypeId,
      )
    )
      return 'Choose an active participation type.';
    try {
      const fee: number | null = parseAmountMinor(draft.fee);
      if (draft.kind === ParticipationKind.Trial && fee === null)
        return 'Enter an explicit trial fee. Zero is allowed.';
    } catch (error: unknown) {
      return error instanceof Error ? error.message : 'Check the fee.';
    }
    return null;
  });

  constructor() {
    effect((): void => this.pendingChangesChange.emit(this.hasChanges() || this.saving()));
    this.loadMonth();
  }

  protected changeMonth(event: Event): void {
    const input: HTMLInputElement = event.target as HTMLInputElement;
    if (this.hasChanges() || this.busy()) {
      input.value = this.month();
      return;
    }
    this.requestedLessonId = null;
    this.month.set(input.value);
    this.loadMonth();
  }

  protected selectLesson(event: Event): void {
    const select: HTMLSelectElement = event.target as HTMLSelectElement;
    if (this.hasChanges() || this.busy()) {
      select.value = this.selectedLesson();
      return;
    }
    this.requestedLessonId = null;
    this.selectedLesson.set(select.value);
    this.loadLesson();
  }

  protected loadMonth(): void {
    if (this.hasChanges() || this.saving()) return;
    this.readSubscription?.unsubscribe();
    this.resourceSubscription?.unsubscribe();
    this.roster.set(null);
    this.resources.set(null);
    this.lessons.set([]);
    this.selectedLesson.set('');
    this.error.set(null);
    this.notice.set(null);
    if (!this.validMonth(this.month())) {
      this.status.set(AttendanceLoadStatus.Error);
      this.error.set('Choose a valid month.');
      return;
    }
    this.status.set(AttendanceLoadStatus.Loading);
    this.readSubscription = this.api
      .list(this.month())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: ResourceLessonList): void => {
          this.lessons.set(response.items);
          const requestedLessonId: string | null = this.requestedLessonId;
          if (
            requestedLessonId &&
            !response.items.some(
              (lesson: ResourceLesson): boolean => lesson.id === requestedLessonId,
            )
          ) {
            this.status.set(AttendanceLoadStatus.Ready);
            this.error.set(
              'The selected calendar lesson is no longer available. Choose another lesson.',
            );
          } else if (response.items.length === 0) this.status.set(AttendanceLoadStatus.Ready);
          else {
            this.selectedLesson.set(requestedLessonId ?? response.items[0].id);
            this.requestedLessonId = null;
            this.loadLesson();
          }
        },
        error: (error: unknown): void =>
          this.loadFailed(error, 'Unable to load confirmed lessons. Please try again.'),
      });
  }

  protected loadLesson(): void {
    if (this.hasChanges() || this.saving() || !this.selectedLesson()) return;
    this.readSubscription?.unsubscribe();
    this.roster.set(null);
    this.error.set(null);
    this.notice.set(null);
    this.status.set(AttendanceLoadStatus.Loading);
    this.readSubscription = forkJoin({
      roster: this.api.get(this.selectedLesson()),
      students: this.catalog.students.list(false),
      participationTypes: this.catalog.participationTypes.list(false),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: RosterLoad): void => {
          this.students.set(response.students.items);
          this.participationTypes.set(
            response.participationTypes.items.filter(
              (type: ParticipationTypeRecord): boolean =>
                type.is_active && type.kind !== ParticipationKind.Regular,
            ),
          );
          this.accept(response.roster);
          this.loadResources();
        },
        error: (error: unknown): void =>
          this.loadFailed(error, 'Unable to load attendance. Please try again.'),
      });
  }

  protected loadResources(): void {
    if (!this.selectedLesson()) return;
    this.resourceSubscription?.unsubscribe();
    this.resources.set(null);
    this.resourceError.set(null);
    this.resourcesLoading.set(true);
    this.resourceSubscription = this.resourceApi
      .get(this.selectedLesson())
      .pipe(
        finalize((): void => this.resourcesLoading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (resources: LessonResources): void => this.resources.set(resources),
        error: (error: unknown): void =>
          this.resourceError.set(
            this.errorMessage(
              error,
              'Resource impact could not be loaded. Retry to see the saved capacity and costs.',
            ),
          ),
      });
  }

  protected changeAttendance(participant: AttendanceParticipant, event: Event): void {
    const select: HTMLSelectElement = event.target as HTMLSelectElement;
    const value: string = select.value;
    if (
      !this.canEditParticipant(participant) ||
      (participant.booking_status === BookingStatus.Moved && value === AttendanceStatus.Present) ||
      !Object.values(AttendanceStatus).includes(value as AttendanceStatus)
    ) {
      select.value = this.participantStatus(participant);
      return;
    }
    const note: string = this.attendanceDraft()?.note ?? participant.attendance_note;
    this.attendanceDraft.set({
      participantId: participant.id,
      status: value as AttendanceStatus,
      note,
    });
    this.clearMessages();
  }

  protected editAttendance(participant: AttendanceParticipant): void {
    if (!this.canStart() || !this.canEditParticipant(participant)) return;
    this.attendanceDraft.set({
      participantId: participant.id,
      status: participant.attendance_status,
      note: participant.attendance_note,
    });
    this.clearMessages();
  }

  protected changeNote(event: Event): void {
    if (this.busy() || this.stale()) return;
    this.attendanceDraft.update((draft: AttendanceDraft | null): AttendanceDraft | null =>
      draft ? { ...draft, note: (event.target as HTMLTextAreaElement).value } : null,
    );
  }

  protected saveAttendance(): void {
    const draft: AttendanceDraft | null = this.attendanceDraft();
    const roster: AttendanceRoster | null = this.roster();
    if (!draft || !roster || this.busy() || this.stale()) return;
    this.save(
      this.api.record(draft.participantId, {
        version: roster.version,
        attendance_status: draft.status,
        attendance_note: draft.note,
      }),
      'Attendance saved. Payment has not changed.',
    );
  }

  protected startAddition(): void {
    if (!this.canStart()) return;
    const type: ParticipationTypeRecord | undefined =
      this.participationTypes().find(
        (record: ParticipationTypeRecord): boolean => record.id === ParticipationKind.AdHoc,
      ) ?? this.participationTypes()[0];
    this.additionDraft.set({
      studentId: '',
      kind:
        type?.kind === ParticipationKind.Trial ? ParticipationKind.Trial : ParticipationKind.AdHoc,
      participationTypeId: type?.id ?? '',
      fee: '',
    });
    this.clearMessages();
  }

  protected changeStudent(event: Event): void {
    if (this.busy() || this.stale()) return;
    this.additionDraft.update((draft: AdditionDraft | null): AdditionDraft | null =>
      draft ? { ...draft, studentId: (event.target as HTMLSelectElement).value } : null,
    );
  }

  protected changeKind(event: Event): void {
    if (this.busy() || this.stale()) return;
    const typeId: string = (event.target as HTMLSelectElement).value;
    const type: ParticipationTypeRecord | undefined = this.participationTypes().find(
      (record: ParticipationTypeRecord): boolean => record.id === typeId,
    );
    if (!type || (type.kind !== ParticipationKind.AdHoc && type.kind !== ParticipationKind.Trial))
      return;
    const kind: ParticipationKind.AdHoc | ParticipationKind.Trial = type.kind;
    this.additionDraft.update((draft: AdditionDraft | null): AdditionDraft | null =>
      draft ? { ...draft, kind, participationTypeId: type.id } : null,
    );
  }

  protected changeFee(event: Event): void {
    if (this.busy() || this.stale()) return;
    this.additionDraft.update((draft: AdditionDraft | null): AdditionDraft | null =>
      draft ? { ...draft, fee: (event.target as HTMLInputElement).value } : null,
    );
  }

  protected saveAddition(): void {
    const draft: AdditionDraft | null = this.additionDraft();
    const roster: AttendanceRoster | null = this.roster();
    if (!draft || !roster || this.busy() || this.stale() || this.additionError()) return;
    this.save(
      this.api.add(roster.lesson.id, {
        version: roster.version,
        student_id: draft.studentId,
        kind: draft.kind,
        participation_type_id: draft.participationTypeId,
        fee_amount_minor: parseAmountMinor(draft.fee),
      }),
      'Participant added for this date. Weekly enrolment and payment have not changed.',
    );
  }

  protected startMove(participant: AttendanceParticipant): void {
    if (
      !this.canStart() ||
      !participant.effective_included ||
      participant.attendance_status === AttendanceStatus.Present
    )
      return;
    this.moveDraft.set({ participant, month: this.month(), lessonId: '' });
    this.clearMessages();
    this.loadDestinations();
  }

  protected changeDestinationMonth(event: Event): void {
    const draft: MoveDraft | null = this.moveDraft();
    if (!draft || this.busy() || this.stale()) return;
    this.moveDraft.set({ ...draft, month: (event.target as HTMLInputElement).value, lessonId: '' });
    this.loadDestinations();
  }

  protected loadDestinations(): void {
    const draft: MoveDraft | null = this.moveDraft();
    if (!draft || this.busy() || this.stale()) return;
    this.destinationSubscription?.unsubscribe();
    this.destinations.set([]);
    this.target.set(null);
    this.destinationError.set(null);
    this.moveDraft.set({ ...draft, lessonId: '' });
    if (!this.validMonth(draft.month)) {
      this.destinationError.set('Choose a valid destination month.');
      return;
    }
    this.destinationLoading.set(true);
    this.destinationSubscription = this.api
      .list(draft.month)
      .pipe(
        finalize((): void => this.destinationLoading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (response: ResourceLessonList): void =>
          this.destinations.set(
            response.items.filter(
              (lesson: ResourceLesson): boolean => lesson.id !== this.selectedLesson(),
            ),
          ),
        error: (error: unknown): void =>
          this.destinationError.set(
            this.errorMessage(error, 'Unable to load destination lessons. Please try again.'),
          ),
      });
  }

  protected selectDestination(event: Event): void {
    const draft: MoveDraft | null = this.moveDraft();
    if (!draft || this.busy() || this.stale()) return;
    this.destinationSubscription?.unsubscribe();
    const lessonId: string = (event.target as HTMLSelectElement).value;
    this.moveDraft.set({ ...draft, lessonId });
    this.target.set(null);
    this.destinationError.set(null);
    if (!lessonId) return;
    this.destinationLoading.set(true);
    this.destinationSubscription = this.api
      .get(lessonId)
      .pipe(
        finalize((): void => this.destinationLoading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (target: AttendanceRoster): void => {
          const existing: AttendanceParticipant | undefined = target.participants.find(
            (participant: AttendanceParticipant): boolean =>
              participant.student_id === draft.participant.student_id,
          );
          if (existing && !this.isUnusedExclusion(existing)) {
            this.destinationError.set(
              'This student already has an active booking or lesson history on that date. Choose another lesson.',
            );
            return;
          }
          this.target.set(target);
        },
        error: (error: unknown): void =>
          this.destinationError.set(
            this.errorMessage(error, 'Unable to check the destination. Choose it again to retry.'),
          ),
      });
  }

  protected saveMove(): void {
    const draft: MoveDraft | null = this.moveDraft();
    const roster: AttendanceRoster | null = this.roster();
    const target: AttendanceRoster | null = this.target();
    if (!draft || !roster || !target || this.busy() || this.stale() || this.destinationLoading())
      return;
    this.saving.set(true);
    this.clearMessages();
    this.api
      .move(draft.participant.id, {
        version: roster.version,
        target_lesson_id: target.lesson.id,
        target_version: target.version,
      })
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (result: MoveResult): void => {
          this.clearDrafts();
          this.accept(result.source);
          this.notice.set(
            `Student moved to ${this.lessonLabel(result.target.lesson)}. The original lesson remains linked. Payment has not changed.`,
          );
          this.loadResources();
        },
        error: (error: unknown): void => this.saveFailed(error),
      });
  }

  protected discard(): void {
    if (this.busy()) return;
    this.clearDrafts();
    if (!this.stale()) this.error.set(null);
    this.notice.set('Unsaved changes discarded.');
  }

  protected discardAndReload(): void {
    if (this.busy()) return;
    this.clearDrafts();
    this.loadLesson();
  }

  protected canEditParticipant(participant: AttendanceParticipant): boolean {
    return (
      !this.busy() &&
      !this.stale() &&
      (participant.effective_included || participant.booking_status === BookingStatus.Moved) &&
      (!this.hasChanges() || this.attendanceDraft()?.participantId === participant.id)
    );
  }

  protected canStart(): boolean {
    return !this.busy() && !this.stale() && !this.hasChanges() && this.roster() !== null;
  }

  protected participantStatus(participant: AttendanceParticipant): AttendanceStatus {
    const draft: AttendanceDraft | null = this.attendanceDraft();
    return draft?.participantId === participant.id ? draft.status : participant.attendance_status;
  }

  protected historyFor(participant: AttendanceParticipant): readonly AttendanceHistory[] {
    return (
      this.roster()?.history.filter(
        (item: AttendanceHistory): boolean =>
          item.root_participant_id === participant.root_participant_id,
      ) ?? []
    );
  }

  protected attendanceLabel(status: AttendanceStatus): string {
    if (status === AttendanceStatus.Unmarked) return 'Not recorded';
    return status === AttendanceStatus.Present ? 'Present' : 'Absent';
  }

  protected feeLabel(participant: AttendanceParticipant): string {
    const scope: string =
      participant.fee_scope === FeeScope.Lesson ? 'whole lesson' : 'per student';
    const unit: string = participant.fee_unit === RateUnit.Hour ? 'per hour' : 'per lesson';
    const amount: string =
      participant.fee_amount_minor === null
        ? 'Not set'
        : `${participant.fee_currency} ${amountInput(participant.fee_amount_minor)}`;
    const duration: string = participant.previous_participant_id
      ? ` · original duration ${participant.fee_duration_minutes} minutes`
      : '';
    return `${amount} · ${scope} · ${unit}${duration}`;
  }

  protected amount(value: number | null): string {
    return value === null
      ? 'Not set'
      : `${this.roster()?.lesson.currency ?? 'SGD'} ${amountInput(value)}`;
  }

  protected lessonLabel(lesson: ResourceLesson): string {
    return `${this.dateTime(lesson.starts_at)} · ${lesson.title}`;
  }

  protected dateTime(value: string): string {
    return new Intl.DateTimeFormat('en-SG', {
      timeZone: this.roster()?.lesson.business_timezone ?? 'Asia/Singapore',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(value));
  }

  private save(request: Observable<AttendanceRoster>, notice: string): void {
    this.saving.set(true);
    this.clearMessages();
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (roster: AttendanceRoster): void => {
          this.clearDrafts();
          this.accept(roster);
          this.notice.set(notice);
          this.loadResources();
        },
        error: (error: unknown): void => this.saveFailed(error),
      });
  }

  private accept(roster: AttendanceRoster): void {
    this.roster.set(roster);
    this.lessons.update((lessons: readonly ResourceLesson[]): readonly ResourceLesson[] =>
      lessons.map((lesson: ResourceLesson): ResourceLesson =>
        lesson.id === roster.lesson.id ? roster.lesson : lesson,
      ),
    );
    this.status.set(AttendanceLoadStatus.Ready);
    this.stale.set(false);
  }

  private clearDrafts(): void {
    this.destinationSubscription?.unsubscribe();
    this.attendanceDraft.set(null);
    this.additionDraft.set(null);
    this.moveDraft.set(null);
    this.target.set(null);
    this.destinations.set([]);
    this.destinationError.set(null);
  }

  private clearMessages(): void {
    this.error.set(null);
    this.notice.set(null);
  }

  private loadFailed(error: unknown, fallback: string): void {
    this.status.set(AttendanceLoadStatus.Error);
    this.error.set(this.errorMessage(error, fallback));
  }

  private saveFailed(error: unknown): void {
    const body: unknown = error instanceof HttpErrorResponse ? error.error : null;
    if (
      error instanceof HttpErrorResponse &&
      error.status === 409 &&
      typeof body === 'object' &&
      body !== null &&
      'code' in body &&
      body.code === PlanningErrorCode.StaleVersion
    ) {
      this.stale.set(true);
      this.error.set(
        'This lesson or its destination changed elsewhere. Your unsaved changes have been kept. Discard and reload the latest roster before trying again.',
      );
    } else
      this.error.set(
        this.errorMessage(
          error,
          'Unable to save. Your unsaved changes have been kept. Please try again.',
        ),
      );
  }

  private errorMessage(error: unknown, fallback: string): string {
    const body: unknown = error instanceof HttpErrorResponse ? error.error : null;
    return typeof body === 'object' &&
      body !== null &&
      'detail' in body &&
      typeof body.detail === 'string'
      ? body.detail
      : fallback;
  }

  private validMonth(month: string): boolean {
    return /^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(month);
  }

  private isUnusedExclusion(participant: AttendanceParticipant): boolean {
    return (
      !participant.included &&
      participant.source_active &&
      !participant.operational_added &&
      participant.booking_status === BookingStatus.Booked &&
      participant.attendance_status === AttendanceStatus.Unmarked &&
      participant.attendance_note === '' &&
      participant.root_participant_id === participant.id &&
      participant.previous_participant_id === null &&
      participant.moved_to_participant_id === null
    );
  }

  private currentMonth(): string {
    const parts: Intl.DateTimeFormatPart[] = new Intl.DateTimeFormat('en-SG', {
      timeZone: 'Asia/Singapore',
      year: 'numeric',
      month: '2-digit',
    }).formatToParts(new Date());
    return `${parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'year')?.value}-${parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'month')?.value}`;
  }
}
