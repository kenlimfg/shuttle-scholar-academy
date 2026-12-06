import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  DOCUMENT,
  effect,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed, toObservable, toSignal } from '@angular/core/rxjs-interop';
import {
  LessonContext,
  WorkspaceNavigation,
  WorkspaceView,
} from '../../../../workspace-navigation';
import {
  catchError,
  EMPTY,
  exhaustMap,
  filter,
  finalize,
  interval,
  Observable,
  of,
  Subscription,
  switchMap,
} from 'rxjs';

import { RateUnit } from '../../../academy/data-access/catalog.models';
import { amountInput } from '../../../academy/ui/field-values';
import { AttendanceApi } from '../../../attendance/data-access/attendance-api';
import { AttendanceRoster } from '../../../attendance/data-access/attendance.models';
import { LessonResourceApi } from '../../data-access/lesson-resource-api';
import {
  AssignmentStatus,
  LessonResources as LessonResourcesResponse,
  LessonResourcesInput,
  ResourceAssignment,
  ResourceCandidate,
  ResourceCapacity,
  ResourceConflict,
  ResourceCost,
  ResourceKind,
  ResourceLesson,
  ResourceLessonList,
} from '../../data-access/lesson-resource.models';
import { MonthlyPlanStatus, PlanningErrorCode } from '../../data-access/monthly-plan.models';
import { AssignmentDraft, CapacityAdvice, LessonResourceDraft } from './lesson-resource-draft';

enum ResourceLoadStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface CostView {
  readonly label: string;
  readonly value: ResourceCost;
}

@Component({
  selector: 'app-lesson-resources',
  templateUrl: './lesson-resources.html',
  styleUrl: './lesson-resources.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LessonResources {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: LessonResourceApi = inject(LessonResourceApi);
  private readonly attendance: AttendanceApi = inject(AttendanceApi);
  private readonly document: Document = inject(DOCUMENT);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  private readonly entryLesson: LessonContext | null = this.navigation.lessonFor(
    WorkspaceView.LessonResources,
  );
  private requestedLessonId: string | null = this.entryLesson?.lessonId ?? null;
  private readSubscription: Subscription | null = null;
  protected readonly loadStatus: typeof ResourceLoadStatus = ResourceLoadStatus;
  protected readonly assignmentStatus: typeof AssignmentStatus = AssignmentStatus;
  protected readonly rateUnit: typeof RateUnit = RateUnit;
  protected readonly resourceKind: typeof ResourceKind = ResourceKind;
  protected readonly kinds: readonly ResourceKind[] = [ResourceKind.Court, ResourceKind.Coach];
  protected readonly month: WritableSignal<string> = signal(
    this.entryLesson?.month ?? this.navigation.planningMonth() ?? this.currentMonth(),
  );
  protected readonly lessons: WritableSignal<readonly ResourceLesson[]> = signal([]);
  protected readonly selectedLesson: WritableSignal<string> = signal('');
  protected readonly status: WritableSignal<ResourceLoadStatus> = signal(
    ResourceLoadStatus.Loading,
  );
  protected readonly draft: WritableSignal<LessonResourceDraft | null> = signal(null);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly hasChanges: Signal<boolean> = computed(
    (): boolean => this.draft()?.hasChanges() ?? false,
  );
  private readonly refreshableDraft: Signal<LessonResourceDraft | null> = computed(() => {
    const draft: LessonResourceDraft | null = this.draft();
    return draft?.saved.lesson.plan_status === MonthlyPlanStatus.Confirmed &&
      draft.saved.lesson.id === this.selectedLesson() &&
      this.status() === ResourceLoadStatus.Ready &&
      !this.saving() &&
      !this.stale() &&
      !this.hasChanges()
      ? draft
      : null;
  });
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.saving() || this.status() === ResourceLoadStatus.Loading,
  );
  protected readonly validationError: Signal<string | null> = computed(
    (): string | null => this.draft()?.validationError() ?? null,
  );
  protected readonly capacities: Signal<readonly ResourceCapacity[]> = computed(
    (): readonly ResourceCapacity[] => {
      const draft: LessonResourceDraft | null = this.draft();
      return draft
        ? this.kinds.map((kind: ResourceKind): ResourceCapacity => draft.capacity(kind))
        : [];
    },
  );
  private readonly lessonNeedingAdvice: Signal<LessonResourcesResponse | null> = computed(() => {
    const saved: LessonResourcesResponse | undefined = this.draft()?.saved;
    if (
      saved?.lesson.plan_status !== MonthlyPlanStatus.Confirmed ||
      this.stale() ||
      this.status() !== ResourceLoadStatus.Ready
    )
      return null;
    return this.capacities().some((capacity: ResourceCapacity) => (capacity.shortfall ?? 0) > 0)
      ? saved
      : null;
  });
  private readonly adviceRoster: Signal<AttendanceRoster | null> = toSignal(
    toObservable(this.lessonNeedingAdvice).pipe(
      switchMap((saved: LessonResourcesResponse | null): Observable<AttendanceRoster | null> =>
        saved ? this.attendance.get(saved.lesson.id).pipe(catchError(() => of(null))) : of(null),
      ),
    ),
    { initialValue: null },
  );
  protected readonly advice: Signal<CapacityAdvice | null> = computed(() => {
    const draft: LessonResourceDraft | null = this.draft();
    if (!draft || !this.lessonNeedingAdvice() || this.validationError()) return null;
    const roster: AttendanceRoster | null = this.adviceRoster();
    return draft.capacityAdvice(
      roster?.lesson.id === draft.saved.lesson.id ? roster.participants : null,
    );
  });
  protected readonly costViews: Signal<readonly CostView[]> = computed((): readonly CostView[] => {
    const draft: LessonResourceDraft | null = this.draft();
    if (!draft || this.validationError()) return [];
    return [
      { label: 'Confirmed', value: draft.costs().confirmed },
      { label: 'Proposed', value: draft.costs().proposed },
      { label: 'Total', value: draft.costs().total },
    ];
  });

  constructor() {
    effect((): void => this.pendingChangesChange.emit(this.hasChanges() || this.saving()));
    effect((onCleanup): void => {
      const draft: LessonResourceDraft | null = this.refreshableDraft();
      if (!draft) return;
      const updates: Subscription = interval(15_000)
        .pipe(
          filter((): boolean => !this.document.hidden),
          exhaustMap((): Observable<LessonResourcesResponse> =>
            this.api.get(draft.saved.lesson.id).pipe(catchError(() => EMPTY)),
          ),
        )
        .subscribe((response: LessonResourcesResponse): void => {
          // Catalog availability and trial fees may change without bumping the resource version.
          if (
            !this.document.hidden &&
            this.refreshableDraft() === draft &&
            response.version >= draft.saved.version
          ) {
            this.accept(response);
          }
        });
      onCleanup((): void => updates.unsubscribe());
    });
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
    this.draft.set(null);
    this.loadLesson();
  }

  protected loadMonth(): void {
    if (this.hasChanges() || this.saving()) return;
    this.readSubscription?.unsubscribe();
    this.draft.set(null);
    this.lessons.set([]);
    this.selectedLesson.set('');
    this.error.set(null);
    this.notice.set(null);
    this.stale.set(false);
    if (!/^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(this.month())) {
      this.status.set(ResourceLoadStatus.Error);
      this.error.set('Choose a valid month.');
      return;
    }
    this.navigation.planningMonth.set(this.month());
    this.status.set(ResourceLoadStatus.Loading);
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
            this.status.set(ResourceLoadStatus.Ready);
            this.error.set(
              'The selected calendar lesson is no longer available. Choose another lesson.',
            );
          } else if (response.items.length === 0) this.status.set(ResourceLoadStatus.Ready);
          else {
            this.selectedLesson.set(requestedLessonId ?? response.items[0].id);
            this.requestedLessonId = null;
            this.loadLesson();
          }
        },
        error: (error: unknown): void => {
          this.status.set(ResourceLoadStatus.Error);
          this.error.set(this.errorMessage(error, 'Unable to load lessons. Please try again.'));
        },
      });
  }

  protected loadLesson(): void {
    if (this.saving() || !this.selectedLesson()) return;
    this.readSubscription?.unsubscribe();
    this.status.set(ResourceLoadStatus.Loading);
    this.error.set(null);
    this.notice.set(null);
    this.readSubscription = this.api
      .get(this.selectedLesson())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: LessonResourcesResponse): void => this.accept(response),
        error: (error: unknown): void => {
          this.status.set(ResourceLoadStatus.Error);
          this.error.set(
            this.errorMessage(error, 'Unable to load lesson resources. Please try again.'),
          );
        },
      });
  }

  protected changeCapacity(kind: ResourceKind, event: Event): void {
    if (!this.canEdit()) return;
    this.draft.update(
      (draft: LessonResourceDraft | null): LessonResourceDraft | null =>
        draft?.withCapacity(kind, (event.target as HTMLInputElement).value) ?? null,
    );
    this.notice.set(null);
  }

  protected changeRate(assignment: AssignmentDraft, event: Event): void {
    this.updateAssignment(assignment, {
      overrideRate: true,
      rate: (event.target as HTMLInputElement).value,
    });
  }

  protected changeUnit(assignment: AssignmentDraft, event: Event): void {
    const unit: string = (event.target as HTMLSelectElement).value;
    if (unit !== RateUnit.Hour && unit !== RateUnit.Lesson) return;
    this.updateAssignment(assignment, { overrideRate: true, unit });
  }

  protected resetRate(assignment: AssignmentDraft): void {
    this.updateAssignment(assignment, {
      overrideRate: false,
      rate: amountInput(assignment.resource.rate_amount_minor),
      unit: assignment.resource.rate_unit,
    });
  }

  protected setAssignmentStatus(assignment: AssignmentDraft, status: AssignmentStatus): void {
    if (
      status === AssignmentStatus.Confirmed &&
      (!assignment.resource.is_active || !assignment.resource.venue_matches)
    )
      return;
    this.updateAssignment(assignment, { status });
  }

  protected remove(assignment: AssignmentDraft): void {
    if (!this.canEdit()) return;
    this.draft.update(
      (draft: LessonResourceDraft | null): LessonResourceDraft | null =>
        draft?.remove(assignment.resource.kind, assignment.resource.resource_id) ?? null,
    );
    this.notice.set(null);
  }

  protected propose(candidate: ResourceCandidate): void {
    if (!this.canEdit()) return;
    this.draft.update(
      (draft: LessonResourceDraft | null): LessonResourceDraft | null =>
        draft?.propose(candidate) ?? null,
    );
    this.notice.set(null);
  }

  protected discard(): void {
    const draft: LessonResourceDraft | null = this.draft();
    if (!draft || this.busy()) return;
    this.draft.set(new LessonResourceDraft(draft.saved));
    if (!this.stale()) this.error.set(null);
    this.notice.set(
      this.stale()
        ? 'Unsaved resource changes discarded. Reload the latest lesson before editing.'
        : 'Unsaved resource changes discarded.',
    );
  }

  protected save(): void {
    const draft: LessonResourceDraft | null = this.draft();
    if (!draft || !this.canEdit() || !this.hasChanges() || this.validationError()) return;
    const input: LessonResourcesInput = draft.input();
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.api
      .save(draft.saved.lesson.id, input)
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (response: LessonResourcesResponse): void => {
          this.accept(response);
          this.notice.set(
            'Resource changes saved. Estimates do not create bills or record income.',
          );
        },
        error: (error: unknown): void => {
          if (this.isStaleVersion(error)) {
            this.stale.set(true);
            this.error.set(
              'This lesson or its monthly plan changed elsewhere. Your unsaved resource changes have been kept. Reload the latest lesson before saving again.',
            );
          } else
            this.error.set(
              this.errorMessage(error, 'Unable to save resource changes. Please try again.'),
            );
        },
      });
  }

  protected kindLabel(kind: ResourceKind): string {
    return kind === ResourceKind.Court ? 'Court' : 'Coach';
  }

  protected resourceNoun(kind: ResourceKind, count: number): string {
    if (count === 1) return kind;
    return kind === ResourceKind.Court ? 'courts' : 'coaches';
  }

  protected lessonLabel(lesson: ResourceLesson): string {
    return `${this.dateTime(lesson.starts_at, lesson.business_timezone)} · ${lesson.title} · ${lesson.plan_status === MonthlyPlanStatus.Draft ? 'Draft' : 'Confirmed'} month`;
  }

  protected conflictLabel(conflict: ResourceConflict): string {
    const zone: string = this.draft()?.saved.lesson.business_timezone ?? 'Asia/Singapore';
    const end: string = new Intl.DateTimeFormat('en-SG', {
      timeZone: zone,
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(conflict.ends_at));
    return `${conflict.title} · ${this.dateTime(conflict.starts_at, zone)} to ${end} · ${conflict.status}`;
  }

  protected assignmentLabel(assignment: AssignmentDraft): string {
    const saved: ResourceAssignment | undefined = this.savedAssignment(assignment);
    if (saved?.status === assignment.status)
      return assignment.status === AssignmentStatus.Confirmed ? 'Manually confirmed' : 'Proposed';
    return assignment.status === AssignmentStatus.Confirmed
      ? 'Confirmation pending save'
      : 'Proposal pending save';
  }

  protected hasSavedAssignment(assignment: AssignmentDraft): boolean {
    return this.savedAssignment(assignment) !== undefined;
  }

  protected amount(amount: number | null): string {
    return amount === null
      ? 'Unknown'
      : `${this.draft()?.saved.lesson.currency ?? 'SGD'} ${amountInput(amount)}`;
  }

  protected estimate(assignment: AssignmentDraft): string {
    try {
      return this.amount(this.draft()?.assignmentCost(assignment) ?? null);
    } catch {
      return 'Check rate';
    }
  }

  protected costChange(): string {
    const draft: LessonResourceDraft | null = this.draft();
    if (!draft || this.validationError()) return '';
    const delta: number =
      draft.costs().total.known_amount_minor - draft.saved.costs.total.known_amount_minor;
    const sign: string = delta < 0 ? '−' : '+';
    return `${sign}${this.amount(Math.abs(delta))}`;
  }

  private canEdit(): boolean {
    return !this.busy() && !this.stale();
  }

  private savedAssignment(assignment: AssignmentDraft): ResourceAssignment | undefined {
    return this.draft()?.saved.assignments.find(
      (resource: ResourceAssignment): boolean =>
        resource.kind === assignment.resource.kind &&
        resource.resource_id === assignment.resource.resource_id,
    );
  }

  private updateAssignment(assignment: AssignmentDraft, changes: Partial<AssignmentDraft>): void {
    if (!this.canEdit()) return;
    this.draft.update(
      (draft: LessonResourceDraft | null): LessonResourceDraft | null =>
        draft?.withAssignment(assignment.resource.kind, assignment.resource.resource_id, changes) ??
        null,
    );
    this.notice.set(null);
  }

  private accept(response: LessonResourcesResponse): void {
    this.draft.set(new LessonResourceDraft(response));
    this.lessons.update((lessons: readonly ResourceLesson[]): readonly ResourceLesson[] =>
      lessons.map((lesson: ResourceLesson): ResourceLesson =>
        lesson.id === response.lesson.id ? response.lesson : lesson,
      ),
    );
    this.stale.set(false);
    this.status.set(ResourceLoadStatus.Ready);
  }

  private dateTime(value: string, timeZone: string): string {
    return new Intl.DateTimeFormat('en-SG', {
      timeZone,
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(value));
  }

  private errorMessage(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse) {
      const body: unknown = error.error;
      if (
        typeof body === 'object' &&
        body !== null &&
        'detail' in body &&
        typeof body.detail === 'string'
      )
        return body.detail;
    }
    return fallback;
  }

  private isStaleVersion(error: unknown): boolean {
    if (!(error instanceof HttpErrorResponse) || error.status !== 409) return false;
    const body: unknown = error.error;
    return (
      typeof body === 'object' &&
      body !== null &&
      'code' in body &&
      body.code === PlanningErrorCode.StaleVersion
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
