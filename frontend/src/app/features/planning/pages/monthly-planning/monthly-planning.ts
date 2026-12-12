import { HttpErrorResponse } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  HostListener,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { finalize, Observable, Subscription, tap } from 'rxjs';

import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';
import { FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import { amountInput, parseCourtNumbers } from '../../../academy/ui/field-values';
import { MonthlyPlanApi } from '../../data-access/monthly-plan-api';
import {
  ClosureRequest,
  MonthlyPlan,
  MonthlyPlanStatus,
  PlannedLesson,
  PlannedParticipant,
  PlanningErrorCode,
  StudentSelection,
} from '../../data-access/monthly-plan.models';

enum PlanningLoadStatus {
  Loading = 'loading',
  Ready = 'ready',
  Unprepared = 'unprepared',
  Error = 'error',
}

interface ClosureControls {
  readonly start_date: FormControl<string>;
  readonly end_date: FormControl<string>;
  readonly recurring_slot_id: FormControl<string>;
}

interface ClosureValues {
  readonly start_date: string;
  readonly end_date: string;
  readonly recurring_slot_id: string;
}

interface ClassOption {
  readonly id: string;
  readonly name: string;
}

interface LessonView {
  readonly lesson: PlannedLesson;
  readonly dateLabel: string;
  readonly startTime: string;
  readonly endTime: string;
  readonly feeLabel: string;
  readonly includedCount: number;
  readonly hasUnsavedSelections: boolean;
}

interface MemberDate {
  readonly view: LessonView;
  readonly participant: PlannedParticipant;
}

interface MemberReview {
  readonly id: string;
  readonly name: string;
  readonly dates: MemberDate[];
  confirmed: boolean;
  includedCount: number;
}

interface ClassReview {
  readonly id: string;
  readonly name: string;
  readonly dates: LessonView[];
  readonly members: Map<string, MemberReview>;
  confirmedCount: number;
  awaiting: MemberReview[];
}

interface ReplyMember {
  readonly slotId: string;
  readonly studentId: string;
}

@Component({
  selector: 'app-monthly-planning',
  imports: [ReactiveFormsModule],
  templateUrl: './monthly-planning.html',
  styleUrls: ['../../../academy/ui/catalog.css', './monthly-planning.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MonthlyPlanning {
  readonly pendingSelectionsChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: MonthlyPlanApi = inject(MonthlyPlanApi);
  private readonly document: Document = inject(DOCUMENT);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  private readSubscription: Subscription | null = null;
  private autosaveTimer: ReturnType<typeof setTimeout> | null = null;
  protected readonly loadStatus: typeof PlanningLoadStatus = PlanningLoadStatus;
  protected readonly planStatus: typeof MonthlyPlanStatus = MonthlyPlanStatus;
  protected readonly selectedMonth: WritableSignal<string> = signal(
    this.navigation.planningMonth() ?? this.currentMonth(),
  );
  protected readonly status: WritableSignal<PlanningLoadStatus> = signal(
    PlanningLoadStatus.Loading,
  );
  protected readonly plan: WritableSignal<MonthlyPlan | null> = signal(null);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly showInactive: WritableSignal<boolean> = signal(false);
  protected readonly changes: WritableSignal<ReadonlyMap<string, StudentSelection>> = signal(
    new Map(),
  );
  protected readonly lateReply: WritableSignal<ReplyMember | null> = signal(null);
  protected readonly hasChanges: Signal<boolean> = computed((): boolean => this.changes().size > 0);
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.saving() || this.status() === PlanningLoadStatus.Loading,
  );
  protected readonly canEdit: Signal<boolean> = computed(
    (): boolean => this.plan()?.status === MonthlyPlanStatus.Draft && !this.busy() && !this.stale(),
  );
  protected readonly monthStart: Signal<string> = computed(
    (): string => `${this.selectedMonth()}-01`,
  );
  protected readonly monthEnd: Signal<string> = computed((): string =>
    this.lastDate(this.selectedMonth()),
  );
  protected readonly lessons: Signal<readonly LessonView[]> = computed((): readonly LessonView[] =>
    this.buildLessonViews(),
  );
  protected readonly classReviews: Signal<readonly ClassReview[]> = computed(
    (): readonly ClassReview[] => {
      const groups: Map<string, ClassReview> = new Map();
      for (const view of this.lessons()) {
        const lesson: PlannedLesson = view.lesson;
        if (!lesson.source_active) continue;
        let group: ClassReview | undefined = groups.get(lesson.recurring_slot_id);
        if (!group) {
          group = {
            id: lesson.recurring_slot_id,
            name: lesson.title,
            dates: [],
            members: new Map(),
            confirmedCount: 0,
            awaiting: [],
          };
          groups.set(group.id, group);
        }
        group.dates.push(view);
        for (const participant of lesson.participants) {
          if (!participant.source_active || !participant.is_regular_enrolment) continue;
          let member: MemberReview | undefined = group.members.get(participant.student_id);
          if (!member) {
            member = {
              id: participant.student_id,
              name: participant.student_name,
              dates: [],
              confirmed: true,
              includedCount: 0,
            };
            group.members.set(member.id, member);
          }
          member.dates.push({ view, participant });
          member.confirmed &&= participant.reply_confirmed;
          if (!lesson.is_closed && this.expectedOnDate(participant)) member.includedCount++;
        }
      }
      for (const group of groups.values()) {
        group.confirmedCount = Array.from(group.members.values()).filter(
          (member: MemberReview): boolean => member.confirmed,
        ).length;
        group.awaiting = Array.from(group.members.values()).filter(
          (member: MemberReview): boolean => !member.confirmed && member.includedCount > 0,
        );
      }
      return Array.from(groups.values());
    },
  );
  protected readonly waitingClasses: Signal<readonly ClassReview[]> = computed(() =>
    this.classReviews().filter((group: ClassReview): boolean => group.awaiting.length > 0),
  );
  protected readonly monthLabel: Signal<string> = computed((): string =>
    this.validMonth(this.selectedMonth())
      ? new Intl.DateTimeFormat('en-SG', { month: 'long', timeZone: 'UTC' }).format(
          new Date(this.selectedMonth() + '-01T12:00:00Z'),
        )
      : '',
  );
  protected readonly inactiveCount: Signal<number> = computed(
    (): number =>
      this.plan()?.lessons.filter((lesson: PlannedLesson): boolean => !lesson.source_active)
        .length ?? 0,
  );
  protected readonly classOptions: Signal<readonly ClassOption[]> = computed(
    (): readonly ClassOption[] => {
      const options: Map<string, PlannedLesson> = new Map();
      this.plan()?.lessons.forEach((lesson: PlannedLesson): void => {
        const existing: PlannedLesson | undefined = options.get(lesson.recurring_slot_id);
        if (!existing || (!existing.source_active && lesson.source_active)) {
          options.set(lesson.recurring_slot_id, lesson);
        }
      });
      return Array.from(options, ([id, lesson]: [string, PlannedLesson]): ClassOption => ({
        id,
        name: lesson.title,
      }));
    },
  );
  protected readonly timeZoneLabel: Signal<string> = computed((): string => {
    const plan: MonthlyPlan | null = this.plan();
    if (!plan) return '';
    const formatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      timeZone: plan.business_timezone,
      timeZoneName: 'long',
    });
    const date: Date = plan.lessons[0] ? new Date(plan.lessons[0].starts_at) : new Date();
    return (
      formatter
        .formatToParts(date)
        .find((part: Intl.DateTimeFormatPart): boolean => part.type === 'timeZoneName')?.value ??
      plan.business_timezone
    );
  });
  protected readonly closureForm: FormGroup<ClosureControls> = new FormGroup<ClosureControls>({
    start_date: new FormControl(this.monthStart(), {
      nonNullable: true,
      validators: [Validators.required],
    }),
    end_date: new FormControl(this.monthEnd(), {
      nonNullable: true,
      validators: [Validators.required],
    }),
    recurring_slot_id: new FormControl('', { nonNullable: true }),
  });

  constructor() {
    effect((): void => this.pendingSelectionsChange.emit(this.hasChanges() || this.saving()));
    this.destroyRef.onDestroy((): void => this.clearAutosave());
    this.loadMonth(this.navigation.request()?.view === WorkspaceView.MonthlyPlanning);
  }

  @HostListener('window:beforeunload', ['$event'])
  protected protectPending(event: BeforeUnloadEvent): void {
    if (this.hasChanges() || this.saving()) event.preventDefault();
  }

  protected changeMonth(event: Event): void {
    if (this.saving() || this.hasChanges()) return;
    const month: string = (event.target as HTMLInputElement).value;
    this.selectedMonth.set(month);
    this.closureForm.reset({
      start_date: `${month}-01`,
      end_date: this.lastDate(month),
      recurring_slot_id: '',
    });
    this.showInactive.set(false);
    this.loadMonth();
  }

  protected loadMonth(prepareMissing: boolean = false): void {
    this.clearAutosave();
    this.readSubscription?.unsubscribe();
    this.error.set(null);
    this.notice.set(null);
    this.stale.set(false);
    this.changes.set(new Map());
    this.lateReply.set(null);
    // Keep the current view mounted during a same-month refresh: a stale edit can
    // be reloaded without closing the coach's class, student or tools disclosure.
    if (this.plan()?.month !== this.selectedMonth()) this.plan.set(null);
    if (!this.validMonth(this.selectedMonth())) {
      this.status.set(PlanningLoadStatus.Error);
      this.error.set('Choose a valid month.');
      return;
    }
    this.navigation.planningMonth.set(this.selectedMonth());
    this.navigation.calendarMonth.set(this.selectedMonth());
    this.status.set(PlanningLoadStatus.Loading);
    this.readSubscription = this.api
      .get(this.selectedMonth())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (plan: MonthlyPlan): void => this.acceptPlan(plan),
        error: (error: unknown): void => {
          if (error instanceof HttpErrorResponse && error.status === 404) {
            this.plan.set(null);
            this.status.set(PlanningLoadStatus.Unprepared);
            if (prepareMissing) this.prepare();
          } else {
            this.status.set(PlanningLoadStatus.Error);
            this.error.set(this.errorMessage(error, 'Unable to load this month. Try again.'));
          }
        },
      });
  }

  protected prepare(): void {
    if (this.busy() || this.status() !== PlanningLoadStatus.Unprepared) return;
    this.mutate(
      this.api.generate(this.selectedMonth(), null),
      'Draft prepared. Usual dates are selected; student replies are still outstanding.',
    );
  }

  protected rebuild(): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || plan.is_revision || this.hasChanges()) return;
    this.mutate(
      this.api.generate(plan.month, plan.version),
      'Draft rebuilt. Saved exclusions have been kept.',
    );
  }

  protected selectionIncluded(participant: PlannedParticipant): boolean {
    return this.changes().get(participant.id)?.included ?? participant.included;
  }

  protected expectedOnDate(participant: PlannedParticipant): boolean {
    return this.changes().get(participant.id)?.included ?? participant.effective_included;
  }

  protected changeSelection(
    lesson: PlannedLesson,
    participant: PlannedParticipant,
    event: Event,
  ): void {
    if (
      !this.canEdit() ||
      !lesson.source_active ||
      !participant.source_active ||
      participant.selection_editable === false
    )
      return;
    this.stageDate(lesson, participant, event);
    this.clearAutosave();
    if (this.hasChanges()) this.autosaveTimer = setTimeout((): void => this.saveSelections(), 350);
  }

  private stageDate(lesson: PlannedLesson, participant: PlannedParticipant, event: Event): void {
    const included: boolean = (event.target as HTMLInputElement).checked;
    const changes: Map<string, StudentSelection> = new Map(this.changes());
    if (included === participant.included) changes.delete(participant.id);
    else
      changes.set(participant.id, {
        lesson_id: lesson.id,
        student_id: participant.student_id,
        included,
      });
    this.changes.set(changes);
    this.notice.set(null);
  }

  protected isEditingReply(group: ClassReview, member: MemberReview): boolean {
    const reply: ReplyMember | null = this.lateReply();
    return reply?.slotId === group.id && reply.studentId === member.id;
  }

  protected canRecordReply(group: ClassReview, member: MemberReview): boolean {
    return (
      !this.busy() && !this.stale() && (!this.hasChanges() || this.isEditingReply(group, member))
    );
  }

  protected canChangeMemberDate(
    group: ClassReview,
    member: MemberReview,
    date: MemberDate,
  ): boolean {
    if (date.view.lesson.is_closed) return false;
    return (
      (this.canEdit() && date.participant.selection_editable !== false) ||
      (this.plan()?.status === MonthlyPlanStatus.Confirmed &&
        date.participant.late_selection_editable === true &&
        this.canRecordReply(group, member))
    );
  }

  protected changeMemberDate(
    group: ClassReview,
    member: MemberReview,
    date: MemberDate,
    event: Event,
  ): void {
    if (!this.canChangeMemberDate(group, member, date)) return;
    if (this.canEdit()) {
      this.changeSelection(date.view.lesson, date.participant, event);
      return;
    }
    this.stageDate(date.view.lesson, date.participant, event);
    this.lateReply.set(this.hasChanges() ? { slotId: group.id, studentId: member.id } : null);
  }

  private clearAutosave(): void {
    if (this.autosaveTimer !== null) clearTimeout(this.autosaveTimer);
    this.autosaveTimer = null;
  }

  protected discardSelections(): void {
    if (this.busy()) return;
    this.clearAutosave();
    this.changes.set(new Map());
    this.lateReply.set(null);
  }

  protected saveSelections(): void {
    this.clearAutosave();
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || !this.hasChanges()) return;
    const selections: readonly StudentSelection[] = Array.from(this.changes().values());
    this.mutate(this.api.saveSelections(plan.month, plan.version, selections), 'Draft saved.');
  }

  protected recordReply(
    group: ClassReview,
    member: MemberReview,
    confirmed: boolean,
    includeAll?: boolean,
  ): void {
    const plan: MonthlyPlan | null = this.plan();
    if (!plan || !this.canRecordReply(group, member)) return;
    const expected: readonly string[] | undefined = this.isEditingReply(group, member)
      ? member.dates
          .filter(
            (date: MemberDate): boolean =>
              !date.view.lesson.is_closed && this.selectionIncluded(date.participant),
          )
          .map((date: MemberDate): string => date.view.lesson.id)
      : undefined;
    this.mutate(
      this.api.recordReply(
        plan.month,
        plan.version,
        group.id,
        member.id,
        confirmed,
        includeAll,
        expected,
      ),
      confirmed ? `Dates confirmed for ${member.name}.` : `Awaiting reply from ${member.name}.`,
    );
  }

  protected changeClosures(closed: boolean): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || this.hasChanges()) return;
    const values: ClosureValues = this.closureForm.getRawValue();
    if (
      this.closureForm.invalid ||
      !this.dateInMonth(values.start_date) ||
      !this.dateInMonth(values.end_date) ||
      values.start_date > values.end_date
    ) {
      this.error.set(
        'Choose a valid start and end date within this month, with the end on or after the start.',
      );
      return;
    }
    const request: ClosureRequest = {
      version: plan.version,
      start_date: values.start_date,
      end_date: values.end_date,
      recurring_slot_id: values.recurring_slot_id || null,
      closed,
    };
    this.mutate(
      this.api.updateClosures(plan.month, request),
      closed
        ? 'Selected class dates closed. Saved student selections are unchanged.'
        : 'Selected class dates reopened. Saved student exclusions are unchanged.',
    );
  }

  protected confirm(): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || this.hasChanges()) return;
    this.mutate(
      this.api.confirm(plan.month, plan.version),
      'Month confirmed. Lessons are on the calendar; no charges were created.',
    );
  }

  protected requestConfirmation(dialog: HTMLDialogElement): void {
    if (this.waitingClasses().length) dialog.showModal();
    else this.confirm();
  }

  protected reviewReplies(dialog: HTMLDialogElement): void {
    dialog.close();
    const group: ClassReview | undefined = this.waitingClasses()[0];
    if (!group) return;
    const member: HTMLElement | null = this.document.getElementById(
      'plan-member-' + group.id + '-' + group.awaiting[0].id,
    );
    for (let current: HTMLElement | null = member; current; current = current.parentElement) {
      if (current instanceof HTMLDetailsElement) current.open = true;
    }
    member?.querySelector('summary')?.focus();
  }

  protected reopen(): void {
    const plan: MonthlyPlan | null = this.plan();
    if (
      !plan ||
      plan.status !== MonthlyPlanStatus.Confirmed ||
      this.hasChanges() ||
      this.busy() ||
      this.stale()
    )
      return;
    this.mutate(
      this.api.reopen(plan.month, plan.version),
      'Plan re-opened. Published lessons stay on the calendar until you confirm these changes.',
    );
  }

  protected discardRevision(): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (
      !plan?.is_revision ||
      this.hasChanges() ||
      !window.confirm('Discard draft changes? Your published lessons will stay as they are.')
    )
      return;
    this.mutate(
      this.api.discardRevision(plan.month, plan.version),
      'Draft changes discarded. The published plan is unchanged.',
    );
  }

  protected toggleLesson(lesson: PlannedLesson): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || this.hasChanges() || lesson.closure_editable === false) return;
    this.mutate(
      this.api.updateClosures(plan.month, {
        version: plan.version,
        start_date: lesson.local_date,
        end_date: lesson.local_date,
        recurring_slot_id: lesson.recurring_slot_id,
        closed: !lesson.is_closed,
        keep_assignments: true,
      }),
      lesson.is_closed ? 'Lesson restored.' : 'Lesson skipped. Other lessons are unchanged.',
    );
  }

  protected openPublishedRoster(lesson: PlannedLesson): void {
    if (!this.plan()?.is_revision || lesson.is_closed || this.busy() || this.hasChanges()) return;
    this.navigation.calendarMonth.set(this.selectedMonth());
    this.navigation.calendarDay.set(lesson.local_date);
    this.navigation.calendarDayOpen.set(true);
    this.navigation.navigate(WorkspaceView.Schedule, {
      month: this.selectedMonth(),
      lessonId: lesson.id,
    });
  }

  protected bulkDatesLocked(member: MemberReview): boolean {
    const restore: boolean = member.includedCount === 0;
    return (
      member.dates.every((date: MemberDate): boolean => date.view.lesson.is_closed) ||
      member.dates.some(
        (date: MemberDate): boolean =>
          !date.view.lesson.is_closed &&
          date.participant.selection_editable === false &&
          date.participant.included !== restore,
      )
    );
  }

  protected changeCourt(lesson: PlannedLesson, courtId: string, event: Event): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || this.hasChanges() || lesson.is_closed) return;
    const ids: Set<string> = new Set(lesson.court_ids);
    const input: HTMLInputElement = event.target as HTMLInputElement;
    if (input.checked) ids.add(courtId);
    else ids.delete(courtId);
    input.checked = !input.checked;
    this.mutate(
      this.api.saveCourts(plan.month, lesson.id, plan.version, [...ids]),
      'Court selection saved in the plan.',
    );
  }

  protected addCourtNumbers(lesson: PlannedLesson, input: HTMLInputElement): void {
    const plan: MonthlyPlan | null = this.editablePlan();
    if (!plan || this.hasChanges() || lesson.is_closed) return;
    const numbers: readonly number[] | null = parseCourtNumbers(input.value);
    if (!numbers?.length) {
      input.setCustomValidity('Enter positive whole court numbers separated by commas.');
      input.reportValidity();
      return;
    }
    this.mutate(
      this.api
        .saveCourts(plan.month, lesson.id, plan.version, lesson.court_ids ?? [], numbers)
        .pipe(
          tap((): void => {
            input.value = '';
          }),
        ),
      'Court numbers saved in the plan.',
    );
  }

  protected arrangeResources(lesson: PlannedLesson): void {
    if (
      this.busy() ||
      this.stale() ||
      this.hasChanges() ||
      !lesson.source_active ||
      lesson.is_closed
    )
      return;
    this.navigation.navigate(WorkspaceView.LessonResources, {
      month: this.selectedMonth(),
      lessonId: lesson.id,
    });
  }

  protected participantState(lesson: PlannedLesson, participant: PlannedParticipant): string {
    if (!participant.source_active) return 'Inactive enrolment; saved selection retained';
    if (!lesson.source_active) return 'Inactive class; saved selection retained';
    if (lesson.is_closed) return 'Class closed; saved selection retained';
    if (this.plan()?.status === MonthlyPlanStatus.Confirmed) {
      if (participant.effective_included)
        return participant.included
          ? 'Currently booked'
          : 'Added after confirmation; planned exclusion retained';
      return participant.included ? 'No longer booked; planned selection retained' : 'Excluded';
    }
    return this.selectionIncluded(participant) ? 'Included' : 'Excluded';
  }

  private editablePlan(): MonthlyPlan | null {
    return this.canEdit() ? this.plan() : null;
  }

  private mutate(request: Observable<MonthlyPlan>, success: string): void {
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (plan: MonthlyPlan): void => {
          this.acceptPlan(plan);
          this.notice.set(success);
        },
        error: (error: unknown): void => {
          if (this.isStaleVersion(error)) {
            this.stale.set(true);
            this.error.set(
              'This month was changed by someone else. Your unsaved selections and date-range settings have been kept. Reload the latest month before making another change.',
            );
          } else
            this.error.set(
              this.errorMessage(error, 'Unable to save this change. Please try again.'),
            );
        },
      });
  }

  private acceptPlan(plan: MonthlyPlan): void {
    this.plan.set(plan);
    this.changes.set(new Map());
    this.lateReply.set(null);
    this.stale.set(false);
    this.status.set(PlanningLoadStatus.Ready);
  }

  private buildLessonViews(): readonly LessonView[] {
    const plan: MonthlyPlan | null = this.plan();
    if (!plan) return [];
    const dateFormatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      timeZone: plan.business_timezone,
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    });
    const timeFormatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      timeZone: plan.business_timezone,
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
    return plan.lessons
      .filter((lesson: PlannedLesson): boolean => this.showInactive() || lesson.source_active)
      .map((lesson: PlannedLesson): LessonView => {
        const includedCount: number =
          plan.status === MonthlyPlanStatus.Confirmed
            ? lesson.participant_count
            : lesson.source_active && !lesson.is_closed
              ? lesson.participants.filter(
                  (participant: PlannedParticipant): boolean =>
                    participant.source_active && this.expectedOnDate(participant),
                ).length
              : 0;
        const feeLabel: string =
          lesson.fee_amount_minor === null
            ? 'Fee not set'
            : `${plan.currency} ${amountInput(lesson.fee_amount_minor)} · ${lesson.fee_scope === FeeScope.Student ? 'per student' : 'whole lesson'} · ${lesson.fee_unit === RateUnit.Hour ? 'per hour' : 'per lesson'}`;
        return {
          lesson,
          dateLabel: dateFormatter.format(new Date(lesson.starts_at)),
          startTime: timeFormatter.format(new Date(lesson.starts_at)),
          endTime: timeFormatter.format(new Date(lesson.ends_at)),
          feeLabel,
          includedCount,
          hasUnsavedSelections: lesson.participants.some(
            (participant: PlannedParticipant): boolean => this.changes().has(participant.id),
          ),
        };
      });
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

  private validMonth(month: string): boolean {
    return /^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(month);
  }

  private lastDate(month: string): string {
    if (!this.validMonth(month)) return '';
    const year: number = Number(month.slice(0, 4));
    const monthNumber: number = Number(month.slice(5));
    const day: number = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
    return `${month}-${day}`;
  }

  private dateInMonth(date: string): boolean {
    return /^\d{4}-\d{2}-\d{2}$/.test(date) && date >= this.monthStart() && date <= this.monthEnd();
  }

  private currentMonth(): string {
    const formatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      timeZone: 'Asia/Singapore',
      year: 'numeric',
      month: '2-digit',
    });
    const parts: Intl.DateTimeFormatPart[] = formatter.formatToParts(new Date());
    const year: string =
      parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'year')?.value ?? '';
    const month: string =
      parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'month')?.value ?? '';
    return `${year}-${month}`;
  }
}
