import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  ElementRef,
  HostListener,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
  viewChild,
} from '@angular/core';
import { WorkspaceNavigation } from '../../../../workspace-navigation';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable, Subscription } from 'rxjs';

import { UserRole } from '../../../accounts/data-access/auth.models';
import { AuthService } from '../../../accounts/data-access/auth.service';
import { amountInput } from '../../../academy/ui/field-values';
import { AttendanceApi } from '../../../attendance/data-access/attendance-api';
import { AttendanceRoster } from '../../../attendance/data-access/attendance.models';
import { BillingApi } from '../../../billing/data-access/billing-api';
import { Bill, BillingResponse } from '../../../billing/data-access/billing.models';
import {
  ResourceLesson,
  ResourceLessonList,
} from '../../../planning/data-access/lesson-resource.models';
import { ReconciliationApi } from '../../data-access/reconciliation-api';
import {
  Entitlement,
  EntitlementStatus,
  ReconciliationCandidate,
  ReconciliationEventAction,
  ReconciliationInput,
  ReconciliationResponse,
} from '../../data-access/reconciliation.models';

enum ReconciliationAction {
  Approve = 'approve',
  Makeup = 'makeup',
  Credit = 'credit',
  Reverse = 'reverse',
}

enum ReconciliationLoadStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface ReconciliationDraft {
  readonly action: ReconciliationAction;
  readonly id: string;
  readonly version: number;
  readonly billVersion: number | null;
  readonly note: string;
  readonly month: string;
  readonly targetId: string;
}

@Component({
  selector: 'app-reconciliation',
  templateUrl: './reconciliation.html',
  styleUrl: './reconciliation.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Reconciliation {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: ReconciliationApi = inject(ReconciliationApi);
  private readonly attendance: AttendanceApi = inject(AttendanceApi);
  private readonly billing: BillingApi = inject(BillingApi);
  private readonly auth: AuthService = inject(AuthService);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly decisionEditor: Signal<ElementRef<HTMLFormElement> | undefined> =
    viewChild<ElementRef<HTMLFormElement>>('decisionEditor');
  private readSubscription: Subscription | null = null;
  private targetSubscription: Subscription | null = null;
  protected readonly action: typeof ReconciliationAction = ReconciliationAction;
  protected readonly entitlementStatus: typeof EntitlementStatus = EntitlementStatus;
  protected readonly loadStatus: typeof ReconciliationLoadStatus = ReconciliationLoadStatus;
  protected readonly data: WritableSignal<ReconciliationResponse | null> = signal(null);
  protected readonly selectedMonth: WritableSignal<string> = signal(
    inject(WorkspaceNavigation).calendarMonth() ?? this.currentMonth(),
  );
  protected readonly status: WritableSignal<ReconciliationLoadStatus> = signal(
    ReconciliationLoadStatus.Loading,
  );
  protected readonly draft: WritableSignal<ReconciliationDraft | null> = signal(null);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly loadingTargets: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly targetError: WritableSignal<string | null> = signal(null);
  protected readonly targetLessons: WritableSignal<readonly ResourceLesson[]> = signal([]);
  protected readonly targetBills: WritableSignal<readonly Bill[]> = signal([]);
  protected readonly targetRoster: WritableSignal<AttendanceRoster | null> = signal(null);
  protected readonly isOwner: Signal<boolean> = computed(
    (): boolean => this.auth.session()?.user.role === UserRole.Owner,
  );
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.saving() || this.status() === ReconciliationLoadStatus.Loading,
  );
  protected readonly pending: Signal<boolean> = computed(
    (): boolean => this.saving() || this.draft() !== null,
  );
  protected readonly canEdit: Signal<boolean> = computed(
    (): boolean => this.isOwner() && !this.busy() && !this.pending() && !this.stale(),
  );
  protected readonly canSave: Signal<boolean> = computed((): boolean => {
    const draft: ReconciliationDraft | null = this.draft();
    if (
      !draft ||
      !this.isOwner() ||
      this.busy() ||
      this.stale() ||
      this.loadingTargets() ||
      draft.note.trim().length === 0
    )
      return false;
    if (draft.action === ReconciliationAction.Makeup)
      return this.targetRoster()?.lesson.id === draft.targetId;
    if (draft.action === ReconciliationAction.Credit)
      return this.targetBills().some((bill: Bill): boolean => bill.id === draft.targetId);
    return true;
  });
  protected readonly draftSummary: Signal<string> = computed((): string => {
    const draft: ReconciliationDraft | null = this.draft();
    const source: ReconciliationCandidate | Entitlement | undefined =
      draft?.action === ReconciliationAction.Approve
        ? this.data()?.candidates.find(
            (candidate: ReconciliationCandidate): boolean => candidate.participant_id === draft.id,
          )
        : this.editedEntitlement();
    return source
      ? `${source.student_name} · ${source.lesson_title} · ${this.dateLabel(source.starts_at)}`
      : '';
  });

  constructor() {
    effect((): void => this.pendingChangesChange.emit(this.pending()));
    effect((): void => this.decisionEditor()?.nativeElement.focus());
    this.load();
  }

  @HostListener('window:beforeunload', ['$event'])
  protected protectPendingChanges(event: BeforeUnloadEvent): void {
    if (this.pending()) event.preventDefault();
  }

  protected changeMonth(event: Event): void {
    if (this.busy() || this.pending()) return;
    this.selectedMonth.set((event.target as HTMLInputElement).value);
    this.load();
  }

  protected load(): void {
    if (this.saving()) return;
    this.readSubscription?.unsubscribe();
    this.clearDraft();
    this.stale.set(false);
    this.error.set(null);
    this.data.set(null);
    if (!this.validMonth(this.selectedMonth())) {
      this.status.set(ReconciliationLoadStatus.Error);
      this.error.set('Choose a valid month.');
      return;
    }
    this.status.set(ReconciliationLoadStatus.Loading);
    this.readSubscription = this.api
      .get(this.selectedMonth())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: ReconciliationResponse): void => {
          this.data.set(response);
          this.status.set(ReconciliationLoadStatus.Ready);
        },
        error: (error: unknown): void => {
          this.status.set(ReconciliationLoadStatus.Error);
          this.error.set(this.errorMessage(error, 'Unable to load missed lessons. Please retry.'));
        },
      });
  }

  protected approve(candidate: ReconciliationCandidate): void {
    if (!this.canEdit() || this.partiallyPaid(candidate)) return;
    this.begin(
      ReconciliationAction.Approve,
      candidate.participant_id,
      candidate.version,
      candidate.bill_version,
    );
  }

  protected edit(entitlement: Entitlement, action: ReconciliationAction): void {
    if (!this.canEdit() || entitlement.status === EntitlementStatus.Reversed) return;
    if (
      action !== ReconciliationAction.Reverse &&
      entitlement.status !== EntitlementStatus.Available
    )
      return;
    this.begin(action, entitlement.id, entitlement.version);
    if (action === ReconciliationAction.Makeup || action === ReconciliationAction.Credit)
      this.loadTargets();
  }

  protected changeNote(event: Event): void {
    const draft: ReconciliationDraft | null = this.draft();
    if (draft && !this.saving() && !this.stale())
      this.draft.set({ ...draft, note: (event.target as HTMLTextAreaElement).value });
  }

  protected changeTargetMonth(event: Event): void {
    const draft: ReconciliationDraft | null = this.draft();
    if (!draft || this.saving() || this.stale()) return;
    this.draft.set({ ...draft, month: (event.target as HTMLInputElement).value, targetId: '' });
    this.loadTargets();
  }

  protected changeTarget(event: Event): void {
    const draft: ReconciliationDraft | null = this.draft();
    if (!draft || this.saving() || this.stale()) return;
    const targetId: string = (event.target as HTMLSelectElement).value;
    this.draft.set({ ...draft, targetId });
    this.targetRoster.set(null);
    this.targetError.set(null);
    if (draft.action !== ReconciliationAction.Makeup) return;
    this.targetSubscription?.unsubscribe();
    if (!targetId) return;
    this.loadingTargets.set(true);
    this.targetSubscription = this.attendance
      .get(targetId)
      .pipe(
        finalize((): void => this.loadingTargets.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (roster: AttendanceRoster): void => this.targetRoster.set(roster),
        error: (error: unknown): void => {
          this.targetError.set(this.errorMessage(error, 'Unable to load the destination lesson.'));
        },
      });
  }

  protected loadTargets(): void {
    const draft: ReconciliationDraft | null = this.draft();
    const entitlement: Entitlement | undefined = this.editedEntitlement();
    if (!draft || !entitlement || this.saving() || this.stale()) return;
    this.targetSubscription?.unsubscribe();
    this.targetRoster.set(null);
    this.targetLessons.set([]);
    this.targetBills.set([]);
    this.targetError.set(null);
    if (!this.validMonth(draft.month)) {
      this.targetError.set('Choose a valid destination month.');
      return;
    }
    this.loadingTargets.set(true);
    if (draft.action === ReconciliationAction.Makeup) {
      this.targetSubscription = this.attendance
        .list(draft.month)
        .pipe(
          finalize((): void => this.loadingTargets.set(false)),
          takeUntilDestroyed(this.destroyRef),
        )
        .subscribe({
          next: (response: ResourceLessonList): void => {
            this.targetLessons.set(
              response.items.filter(
                (lesson: ResourceLesson): boolean =>
                  lesson.id !== entitlement.lesson_id &&
                  new Date(lesson.starts_at) > new Date(entitlement.starts_at),
              ),
            );
          },
          error: (error: unknown): void => {
            this.targetError.set(this.errorMessage(error, 'Unable to load destination lessons.'));
          },
        });
    } else if (draft.action === ReconciliationAction.Credit) {
      this.targetSubscription = this.billing
        .get(draft.month)
        .pipe(
          finalize((): void => this.loadingTargets.set(false)),
          takeUntilDestroyed(this.destroyRef),
        )
        .subscribe({
          next: (response: BillingResponse): void => {
            this.targetBills.set(
              response.bills.filter(
                (bill: Bill): boolean =>
                  bill.student_id === entitlement.student_id &&
                  bill.currency === entitlement.currency &&
                  bill.month > this.lessonMonth(entitlement.starts_at) &&
                  bill.balance_minor >= entitlement.amount_minor,
              ),
            );
          },
          error: (error: unknown): void => {
            this.targetError.set(this.errorMessage(error, 'Unable to load destination bills.'));
          },
        });
    }
  }

  protected save(): void {
    const draft: ReconciliationDraft | null = this.draft();
    if (!draft || !this.canSave()) return;
    const input: ReconciliationInput = { version: draft.version, note: draft.note.trim() };
    let request: Observable<Entitlement>;
    if (draft.action === ReconciliationAction.Approve) {
      if (draft.billVersion === null) return;
      request = this.api.approve(draft.id, { ...input, bill_version: draft.billVersion });
    } else if (draft.action === ReconciliationAction.Makeup) {
      const roster: AttendanceRoster | null = this.targetRoster();
      if (!roster) return;
      request = this.api.makeup(draft.id, {
        ...input,
        target_lesson_id: roster.lesson.id,
        target_version: roster.version,
      });
    } else if (draft.action === ReconciliationAction.Credit) {
      const bill: Bill | undefined = this.targetBills().find(
        (candidate: Bill): boolean => candidate.id === draft.targetId,
      );
      if (!bill) return;
      request = this.api.applyCredit(draft.id, {
        ...input,
        target_bill_id: bill.id,
        bill_version: bill.version,
      });
    } else {
      request = this.api.reverse(draft.id, input);
    }
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (): void => {
          this.saving.set(false);
          this.clearDraft();
          this.notice.set(
            'Reconciliation saved. The original lesson and decision history are retained.',
          );
          this.load();
        },
        error: (error: unknown): void => {
          if (error instanceof HttpErrorResponse && error.status === 409) this.stale.set(true);
          this.error.set(
            this.errorMessage(error, 'Unable to save. Your entries have been kept. Please retry.'),
          );
        },
      });
  }

  protected discard(): void {
    if (this.saving()) return;
    this.clearDraft();
    this.error.set(null);
  }

  protected partiallyPaid(candidate: ReconciliationCandidate): boolean {
    return candidate.received_minor > 0 && candidate.received_minor < candidate.amount_minor;
  }

  protected statusLabel(status: EntitlementStatus): string {
    const labels: Record<EntitlementStatus, string> = {
      [EntitlementStatus.Available]: 'Available for one makeup or later credit',
      [EntitlementStatus.Makeup]: 'Used for a makeup',
      [EntitlementStatus.CreditApplied]: 'Applied to a later bill',
      [EntitlementStatus.CancelledUnpaid]: 'Unpaid charge cancelled',
      [EntitlementStatus.Reversed]: 'Reversed',
    };
    return labels[status];
  }

  protected actionLabel(action: ReconciliationAction): string {
    const labels: Record<ReconciliationAction, string> = {
      [ReconciliationAction.Approve]: 'Approve reconciliation',
      [ReconciliationAction.Makeup]: 'Use for a makeup',
      [ReconciliationAction.Credit]: 'Apply credit to a later bill',
      [ReconciliationAction.Reverse]: 'Reverse reconciliation',
    };
    return labels[action];
  }

  protected eventLabel(action: ReconciliationEventAction): string {
    const labels: Record<ReconciliationEventAction, string> = {
      [ReconciliationEventAction.ApprovedPaid]: 'Paid absence approved',
      [ReconciliationEventAction.CancelledUnpaid]: 'Unpaid lesson cancelled',
      [ReconciliationEventAction.Makeup]: 'Makeup arranged',
      [ReconciliationEventAction.CreditApplied]: 'Credit applied',
      [ReconciliationEventAction.Reversed]: 'Decision reversed',
    };
    return labels[action];
  }

  protected money(amount: number, currency: string): string {
    return `${currency} ${amountInput(amount)}`;
  }

  protected dateLabel(value: string): string {
    return new Intl.DateTimeFormat('en-SG', {
      timeZone: this.data()?.business_timezone ?? 'Asia/Singapore',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }).format(new Date(value));
  }

  protected targetBillLabel(bill: Bill): string {
    return `${bill.student_name} · ${bill.charges.length} charge(s) · ${this.dateLabel(bill.charges[0].starts_at)} · ${this.money(bill.balance_minor, bill.currency)} outstanding`;
  }

  private begin(
    action: ReconciliationAction,
    id: string,
    version: number,
    billVersion: number | null = null,
  ): void {
    this.error.set(null);
    this.notice.set(null);
    this.draft.set({
      action,
      id,
      version,
      billVersion,
      note: '',
      month: this.selectedMonth(),
      targetId: '',
    });
  }

  private clearDraft(): void {
    this.targetSubscription?.unsubscribe();
    this.draft.set(null);
    this.targetRoster.set(null);
    this.targetLessons.set([]);
    this.targetBills.set([]);
    this.targetError.set(null);
  }

  private editedEntitlement(): Entitlement | undefined {
    return this.data()?.entitlements.find(
      (entitlement: Entitlement): boolean => entitlement.id === this.draft()?.id,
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

  private lessonMonth(value: string): string {
    const parts: Intl.DateTimeFormatPart[] = new Intl.DateTimeFormat('en-SG', {
      timeZone: this.data()?.business_timezone ?? 'Asia/Singapore',
      year: 'numeric',
      month: '2-digit',
    }).formatToParts(new Date(value));
    return `${parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'year')?.value}-${parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'month')?.value}`;
  }

  private currentMonth(): string {
    return this.lessonMonth(new Date().toISOString());
  }
}
