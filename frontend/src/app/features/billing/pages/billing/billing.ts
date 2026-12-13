import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  HostListener,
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
import { finalize, Observable, Subscription } from 'rxjs';
import { ReconciliationApi } from '../../../reconciliation/data-access/reconciliation-api';
import { AvailableCarryover } from '../../../reconciliation/data-access/reconciliation.models';

import { BillingFrequency, FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import { amountInput, parseAmountMinor } from '../../../academy/ui/field-values';
import { BillingApi } from '../../data-access/billing-api';
import {
  Allocation,
  Bill,
  BillingBooking,
  BillingResponse,
  Charge,
  PaymentAttempt,
  PaymentKind,
  ReceiptRequest,
} from '../../data-access/billing.models';
import {
  InvalidPendingPaymentError,
  PendingPaymentStore,
} from '../../data-access/pending-payment-store';
import { BillDescription, describeBill, paymentAmount } from './bill-message';

enum BillingLoadStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface ReceiptDraft {
  readonly billId: string;
  readonly amount: string;
  readonly note: string;
  readonly customAllocations: boolean;
  readonly allocations: ReadonlyMap<string, string>;
}

interface BookingDraft {
  readonly participantId: string;
  readonly frequency: BillingFrequency;
  readonly fee: string;
}

interface CurrencyBalance {
  readonly currency: string;
  readonly amount: number;
}

interface BillGroup {
  readonly label: string;
  readonly bills: readonly Bill[];
}

interface AwaitingStudent {
  readonly id: string;
  readonly name: string;
}

interface PaymentMessage {
  readonly billId: string;
  readonly text: string;
}

function groupByStudentCurrency<T extends Pick<Bill, 'student_id' | 'currency'>>(
  records: readonly T[],
): ReadonlyMap<string, readonly T[]> {
  const accounts: Map<string, T[]> = new Map();
  for (const record of records) {
    const key: string = `${record.currency}:${record.student_id}`;
    const account: T[] | undefined = accounts.get(key);
    if (account) account.push(record);
    else accounts.set(key, [record]);
  }
  return accounts;
}

@Component({
  selector: 'app-billing',
  templateUrl: './billing.html',
  styleUrl: './billing.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Billing {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: BillingApi = inject(BillingApi);
  private readonly reconciliation: ReconciliationApi = inject(ReconciliationApi);
  private readonly payments: PendingPaymentStore = inject(PendingPaymentStore);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly entryLesson: LessonContext | null = inject(WorkspaceNavigation).lessonFor(
    WorkspaceView.Billing,
  );
  private readSubscription: Subscription | null = null;
  protected readonly loadStatus: typeof BillingLoadStatus = BillingLoadStatus;
  protected readonly frequency: typeof BillingFrequency = BillingFrequency;
  protected readonly paymentAmount: typeof paymentAmount = paymentAmount;
  protected readonly selectedMonth: WritableSignal<string> = signal(
    this.entryLesson?.month ?? inject(WorkspaceNavigation).calendarMonth() ?? this.currentMonth(),
  );
  protected readonly status: WritableSignal<BillingLoadStatus> = signal(BillingLoadStatus.Loading);
  protected readonly data: WritableSignal<BillingResponse | null> = signal(null);
  protected readonly preparationHint: Signal<string | null> = computed((): string | null => {
    const confirmed: readonly BillingBooking[] =
      this.data()?.bookings.filter(
        (booking: BillingBooking): boolean => booking.charge_id === null && !booking.awaiting_reply,
      ) ?? [];
    if (!confirmed.length) return null;
    const count: string =
      confirmed.length === 1
        ? '1 confirmed booking is'
        : `${confirmed.length} confirmed bookings are`;
    const action: string = confirmed.some(
      (booking: BillingBooking): boolean => booking.pricing_issue !== null,
    )
      ? 'Review the prices in Booking details before preparing bills.'
      : 'Choose Prepare bills to update the amounts.';
    return `${count} not yet billed. ${action}`;
  });
  protected readonly awaitingStudents: Signal<readonly AwaitingStudent[]> = computed(
    (): readonly AwaitingStudent[] => {
      const names: Map<string, AwaitingStudent> = new Map();
      for (const booking of this.data()?.bookings ?? []) {
        if (booking.awaiting_student_reply ?? booking.awaiting_reply)
          names.set(booking.student_id, { id: booking.student_id, name: booking.student_name });
      }
      return Array.from(names.values()).sort((a: AwaitingStudent, b: AwaitingStudent): number =>
        a.name.localeCompare(b.name),
      );
    },
  );
  protected readonly sharedFeesOnHold: Signal<boolean> = computed(
    (): boolean =>
      this.data()?.bookings.some(
        (booking: BillingBooking): boolean =>
          booking.awaiting_reply === true && booking.fee_scope === FeeScope.Lesson,
      ) ?? false,
  );
  private readonly carryoversByAccount: Signal<ReadonlyMap<string, readonly AvailableCarryover[]>> =
    computed((): ReadonlyMap<string, readonly AvailableCarryover[]> =>
      groupByStudentCurrency(this.data()?.carryovers ?? []),
    );
  private readonly reviewReasons: Signal<ReadonlyMap<string, string>> = computed(
    (): ReadonlyMap<string, string> => {
      const data: BillingResponse | null = this.data();
      const reasons: Map<string, string> = new Map();
      if (!data) return reasons;
      const unprepared: ReadonlyMap<string, readonly BillingBooking[]> = groupByStudentCurrency(
        data.bookings.filter(
          (booking: BillingBooking): boolean =>
            booking.charge_id === null && booking.billing_frequency === BillingFrequency.Monthly,
        ),
      );
      for (const bill of data.bills) {
        if (bill.billing_frequency !== BillingFrequency.Monthly) continue;
        const bookings: readonly BillingBooking[] =
          unprepared.get(`${bill.currency}:${bill.student_id}`) ?? [];
        const reason: string | null = this.preparationReason(bill, bookings);
        if (reason) reasons.set(bill.id, reason);
      }
      return reasons;
    },
  );
  protected readonly billGroups: Signal<readonly BillGroup[]> = computed(
    (): readonly BillGroup[] => {
      const due: Bill[] = [];
      const review: Bill[] = [];
      const paid: Bill[] = [];
      for (const bill of this.data()?.bills ?? []) {
        if (this.quoteBlockReason(bill)) review.push(bill);
        else if (bill.balance_minor > 0) due.push(bill);
        else paid.push(bill);
      }
      const groups: BillGroup[] = [{ label: 'To pay', bills: due }];
      if (review.length) groups.push({ label: 'Needs review', bills: review });
      if (paid.length) groups.push({ label: 'Paid', bills: paid });
      return groups;
    },
  );
  protected readonly canPrepare: Signal<boolean> = computed((): boolean => {
    const data: BillingResponse | null = this.data();
    if (!data) return false;
    return (
      data.bookings.some((booking: BillingBooking): boolean => !booking.awaiting_reply) ||
      data.bills.some((bill: Bill): boolean => this.hasDeductibleCarryover(bill))
    );
  });
  private readonly descriptions: Signal<ReadonlyMap<string, BillDescription>> = computed(
    (): ReadonlyMap<string, BillDescription> => {
      const response: BillingResponse | null = this.data();
      return new Map(
        response?.bills.map((bill: Bill): [string, BillDescription] => [
          bill.id,
          describeBill(bill, response.business_timezone),
        ]),
      );
    },
  );
  private latestCopy: PaymentMessage | null = null;
  protected readonly fallbackMessage: WritableSignal<PaymentMessage | null> = signal(null);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly showBookings: WritableSignal<boolean> = signal(false);
  protected readonly includeCourtCosts: WritableSignal<boolean> = signal(false);
  protected readonly advancedBills: WritableSignal<ReadonlySet<string>> = signal(new Set());
  protected readonly draft: WritableSignal<ReceiptDraft | null> = signal(null);
  protected readonly bookingDraft: WritableSignal<BookingDraft | null> = signal(null);
  protected readonly attempt: WritableSignal<PaymentAttempt | null> = signal(null);
  protected readonly storageError: WritableSignal<boolean> = signal(false);
  protected readonly invalidRecovery: WritableSignal<boolean> = signal(false);
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.saving() || this.status() === BillingLoadStatus.Loading,
  );
  protected readonly pending: Signal<boolean> = computed(
    (): boolean =>
      this.saving() ||
      this.draft() !== null ||
      this.bookingDraft() !== null ||
      this.attempt() !== null,
  );
  protected readonly canEdit: Signal<boolean> = computed(
    (): boolean => !this.busy() && !this.pending() && !this.stale() && !this.storageError(),
  );
  protected readonly balances: Signal<readonly CurrencyBalance[]> = computed(
    (): readonly CurrencyBalance[] => {
      const totals: Map<string, number> = new Map();
      this.data()?.bills.forEach((bill: Bill): void => {
        totals.set(bill.currency, (totals.get(bill.currency) ?? 0) + bill.balance_minor);
      });
      return Array.from(totals, ([currency, amount]: [string, number]): CurrencyBalance => ({
        currency,
        amount,
      }));
    },
  );

  constructor() {
    try {
      const attempt: PaymentAttempt | null = this.payments.read();
      if (attempt) {
        this.attempt.set(attempt);
        this.selectedMonth.set(attempt.month);
      }
    } catch (error: unknown) {
      this.storageError.set(true);
      this.invalidRecovery.set(error instanceof InvalidPendingPaymentError);
    }
    effect((): void => this.pendingChangesChange.emit(this.pending()));
    this.loadMonth();
  }

  @HostListener('window:beforeunload', ['$event'])
  protected protectPendingChanges(event: BeforeUnloadEvent): void {
    if (this.pending()) event.preventDefault();
  }

  protected changeMonth(event: Event): void {
    if (this.busy() || this.pending()) return;
    this.selectedMonth.set((event.target as HTMLInputElement).value);
    this.loadMonth();
  }

  protected loadMonth(): void {
    if (this.saving()) return;
    this.readSubscription?.unsubscribe();
    this.clearMessage();
    this.error.set(null);
    this.notice.set(null);
    this.data.set(null);
    this.stale.set(false);
    this.draft.set(null);
    this.bookingDraft.set(null);
    if (!/^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(this.selectedMonth())) {
      this.status.set(BillingLoadStatus.Error);
      this.error.set('Choose a valid month.');
      return;
    }
    this.status.set(BillingLoadStatus.Loading);
    this.readSubscription = this.api
      .get(this.selectedMonth())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: BillingResponse): void => {
          this.data.set(response);
          this.status.set(BillingLoadStatus.Ready);
        },
        error: (error: unknown): void => {
          this.status.set(BillingLoadStatus.Error);
          this.error.set(this.errorMessage(error, 'Unable to load billing. Please try again.'));
        },
      });
  }

  protected generate(): void {
    if (!this.canEdit() || !this.canPrepare()) return;
    this.mutate(
      this.api.generate(this.selectedMonth(), this.includeCourtCosts()),
      'Bills prepared. Eligible carried lessons have been deducted. No payment was recorded.',
    );
  }

  protected quoteBlockReason(bill: Bill): string | null {
    return this.reviewReasons().get(bill.id) ?? null;
  }

  private preparationReason(bill: Bill, unprepared: readonly BillingBooking[]): string | null {
    if (
      unprepared.some(
        (booking: BillingBooking): boolean =>
          (booking.awaiting_student_reply ?? booking.awaiting_reply) === true,
      )
    )
      return 'Waiting for date confirmations on this monthly bill.';
    if (unprepared.some((booking: BillingBooking): boolean => booking.awaiting_reply === true))
      return 'A confirmed shared lesson is waiting for other students to reply.';
    if (unprepared.some((booking: BillingBooking): boolean => booking.pricing_issue !== null))
      return 'Review the booking price, then prepare bills.';
    if (unprepared.length) return 'Prepare bills to include all confirmed bookings.';
    return this.hasDeductibleCarryover(bill) ? 'Prepare bills to deduct the carried lesson.' : null;
  }

  private hasDeductibleCarryover(bill: Bill): boolean {
    return (
      bill.billing_frequency === BillingFrequency.Monthly &&
      this.carryoversFor(bill).some(
        (credit: AvailableCarryover): boolean =>
          credit.apply_on_prepare === true && credit.amount_minor <= bill.balance_minor,
      )
    );
  }

  protected billSummary(bill: Bill): string {
    return this.descriptions().get(bill.id)?.summary ?? '';
  }

  protected canQuote(bill: Bill): boolean {
    return this.canEdit() && bill.balance_minor > 0 && this.quoteBlockReason(bill) === null;
  }

  protected async copyMessage(bill: Bill): Promise<void> {
    const text: string | undefined = this.descriptions().get(bill.id)?.message;
    if (!text || !this.canQuote(bill)) return;
    const message: PaymentMessage = { billId: bill.id, text };
    this.latestCopy = message;
    this.fallbackMessage.set(null);
    this.notice.set(null);
    try {
      await navigator.clipboard.writeText(text);
      if (this.latestCopy === message)
        this.notice.set(`Message for ${bill.student_name} copied. No payment recorded.`);
    } catch {
      if (this.latestCopy !== message) return;
      this.fallbackMessage.set(message);
      this.notice.set('Select and copy the message below. No payment recorded.');
    }
  }

  private clearMessage(): void {
    this.latestCopy = null;
    this.fallbackMessage.set(null);
  }

  protected carryoversFor(bill: Bill): readonly AvailableCarryover[] {
    return this.carryoversByAccount().get(`${bill.currency}:${bill.student_id}`) ?? [];
  }

  protected applyCarryover(bill: Bill, credit: AvailableCarryover): void {
    if (!this.canEdit() || bill.balance_minor < credit.amount_minor) return;
    this.clearMessage();
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.reconciliation
      .applyCredit(credit.id, {
        version: credit.version,
        target_bill_id: bill.id,
        bill_version: bill.version,
        note: 'Applied carried lesson to this bill.',
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (): void => {
          this.saving.set(false);
          this.loadMonth();
          this.notice.set('Carried lesson applied. No payment was recorded.');
        },
        error: (error: unknown): void => {
          this.saving.set(false);
          this.loadMonth();
          this.error.set(
            this.errorMessage(
              error,
              'The credit result could not be confirmed. Check the refreshed bill before trying again.',
            ),
          );
        },
      });
  }

  protected editBooking(booking: BillingBooking): void {
    if (!this.canEdit() || booking.charge_id !== null) return;
    this.bookingDraft.set({
      participantId: booking.participant_id,
      frequency: booking.billing_frequency,
      fee: '',
    });
    this.error.set(null);
    this.notice.set(null);
  }

  protected changeBookingFrequency(event: Event): void {
    const draft: BookingDraft | null = this.bookingDraft();
    const value: string = (event.target as HTMLSelectElement).value;
    if (!draft || this.busy()) return;
    if (value !== BillingFrequency.Monthly && value !== BillingFrequency.AfterLesson) return;
    this.bookingDraft.set({ ...draft, frequency: value });
  }

  protected changeBookingFee(event: Event): void {
    const draft: BookingDraft | null = this.bookingDraft();
    if (draft && !this.busy())
      this.bookingDraft.set({ ...draft, fee: (event.target as HTMLInputElement).value });
  }

  protected saveBooking(booking: BillingBooking): void {
    const draft: BookingDraft | null = this.bookingDraft();
    if (!draft || this.busy() || this.stale() || draft.participantId !== booking.participant_id)
      return;
    try {
      const fee: number | null = parseAmountMinor(draft.fee);
      this.mutate(
        this.api.updateBooking(booking.participant_id, {
          version: booking.version,
          billing_frequency: draft.frequency,
          fee_amount_minor: fee,
        }),
        'Billing preference and booking fee saved.',
      );
    } catch (error: unknown) {
      this.error.set(error instanceof Error ? error.message : 'Enter a valid amount.');
    }
  }

  protected toggleAdvanced(billId: string): void {
    if (this.pending()) return;
    const expanded: Set<string> = new Set(this.advancedBills());
    if (expanded.has(billId)) expanded.delete(billId);
    else expanded.add(billId);
    this.advancedBills.set(expanded);
  }

  protected markPaid(bill: Bill): void {
    if (!this.canQuote(bill)) return;
    this.beginPayment({
      kind: PaymentKind.Settlement,
      billId: bill.id,
      month: this.selectedMonth(),
      request: { request_key: this.paymentKey(), version: bill.version },
    });
  }

  protected startReceipt(bill: Bill): void {
    if (!this.canEdit() || bill.balance_minor <= 0) return;
    this.draft.set({
      billId: bill.id,
      amount: '',
      note: '',
      customAllocations: false,
      allocations: new Map(),
    });
    this.error.set(null);
    this.notice.set(null);
  }

  protected changeReceiptAmount(event: Event): void {
    const draft: ReceiptDraft | null = this.editableReceipt();
    if (draft) this.draft.set({ ...draft, amount: (event.target as HTMLInputElement).value });
  }

  protected changeReceiptNote(event: Event): void {
    const draft: ReceiptDraft | null = this.editableReceipt();
    if (draft) this.draft.set({ ...draft, note: (event.target as HTMLTextAreaElement).value });
  }

  protected changeAllocationMode(event: Event): void {
    const draft: ReceiptDraft | null = this.editableReceipt();
    if (draft)
      this.draft.set({ ...draft, customAllocations: (event.target as HTMLInputElement).checked });
  }

  protected changeAllocation(charge: Charge, event: Event): void {
    const draft: ReceiptDraft | null = this.editableReceipt();
    if (!draft) return;
    const allocations: Map<string, string> = new Map(draft.allocations);
    allocations.set(charge.id, (event.target as HTMLInputElement).value);
    this.draft.set({ ...draft, allocations });
  }

  protected saveReceipt(bill: Bill): void {
    const draft: ReceiptDraft | null = this.editableReceipt();
    if (!draft || this.stale() || draft.billId !== bill.id) return;
    try {
      const amount: number | null = parseAmountMinor(draft.amount);
      if (amount === null || amount <= 0 || amount > bill.balance_minor)
        throw new Error('Enter an amount greater than zero and no more than the bill balance.');
      const allocations: Allocation[] = [];
      if (draft.customAllocations) {
        for (const charge of bill.charges) {
          const allocated: number = parseAmountMinor(draft.allocations.get(charge.id) ?? '') ?? 0;
          if (allocated > charge.balance_minor)
            throw new Error('An allocation cannot exceed its charge balance.');
          if (allocated > 0) allocations.push({ charge_id: charge.id, amount_minor: allocated });
        }
        const allocatedTotal: number = allocations.reduce(
          (total: number, allocation: Allocation): number => total + allocation.amount_minor,
          0,
        );
        if (allocatedTotal !== amount)
          throw new Error('Allocations must add up to the amount received.');
      }
      const request: ReceiptRequest = {
        request_key: this.paymentKey(),
        version: bill.version,
        amount_minor: amount,
        note: draft.note.trim(),
        ...(draft.customAllocations ? { allocations } : {}),
      };
      this.beginPayment({
        kind: PaymentKind.Receipt,
        billId: bill.id,
        month: this.selectedMonth(),
        request,
      });
    } catch (error: unknown) {
      this.error.set(error instanceof Error ? error.message : 'Check the payment amounts.');
    }
  }

  protected discardChanges(): void {
    if (this.busy() || this.attempt()) return;
    this.draft.set(null);
    this.bookingDraft.set(null);
    this.error.set(null);
  }

  protected retryPayment(): void {
    const attempt: PaymentAttempt | null = this.attempt();
    if (!attempt || this.busy() || this.storageError()) return;
    this.sendPayment(attempt);
  }

  protected clearInvalidRecovery(): void {
    if (!this.invalidRecovery() || this.busy()) return;
    try {
      this.payments.clearInvalid();
      this.storageError.set(false);
      this.invalidRecovery.set(false);
      this.notice.set(
        'Invalid recovery entry cleared. Review the saved receipts before recording a payment.',
      );
    } catch {
      this.error.set(
        'The recovery entry could not be cleared. Restore session storage and reload.',
      );
    }
  }

  protected money(amount: number, currency: string = this.data()?.currency ?? 'SGD'): string {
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

  protected billLabel(bill: Bill): string {
    return bill.billing_frequency === BillingFrequency.Monthly
      ? 'Monthly bill'
      : `After-lesson bill · ${this.dateLabel(bill.charges[0].starts_at)}`;
  }

  protected chargeLabel(bill: Bill, chargeId: string): string {
    const charge: Charge | undefined = bill.charges.find(
      (candidate: Charge): boolean => candidate.id === chargeId,
    );
    return charge ? `${charge.lesson_title} on ${this.dateLabel(charge.starts_at)}` : 'Charge';
  }

  protected feeLabel(booking: BillingBooking): string {
    if (booking.fee_amount_minor === null) return 'Fee not set';
    return `${this.money(booking.fee_amount_minor, booking.currency)} · ${booking.fee_scope === FeeScope.Student ? 'per student' : 'shared lesson fee'} · ${booking.fee_unit === RateUnit.Hour ? 'per hour' : 'per lesson'}`;
  }

  private editableReceipt(): ReceiptDraft | null {
    return this.busy() || this.attempt() ? null : this.draft();
  }

  private beginPayment(attempt: PaymentAttempt): void {
    try {
      this.payments.save(attempt);
    } catch {
      this.error.set(
        'This browser could not preserve the payment for a safe retry. Enable session storage, then try again. No payment was sent.',
      );
      return;
    }
    this.attempt.set(attempt);
    this.sendPayment(attempt);
  }

  private sendPayment(attempt: PaymentAttempt): void {
    this.clearMessage();
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    const request: Observable<Bill> =
      attempt.kind === PaymentKind.Settlement
        ? this.api.settle(attempt.billId, attempt.request)
        : this.api.receipt(attempt.billId, attempt.request);
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (bill: Bill): void => {
          this.data.update((response: BillingResponse | null): BillingResponse | null =>
            response
              ? {
                  ...response,
                  bills: response.bills.map((current: Bill): Bill =>
                    current.id === bill.id ? bill : current,
                  ),
                }
              : response,
          );
          this.draft.set(null);
          this.attempt.set(null);
          this.clearSavedPayment();
          this.notice.set('Payment recorded. Attendance is unchanged.');
        },
        error: (error: unknown): void => {
          if (error instanceof HttpErrorResponse && [400, 409, 422].includes(error.status)) {
            this.attempt.set(null);
            this.clearSavedPayment();
            this.stale.set(error.status === 409);
            this.error.set(
              this.errorMessage(
                error,
                'The payment was not accepted. Check the bill and try again.',
              ),
            );
          } else {
            this.error.set(
              'The payment result is not confirmed. Retry this payment to recover its result without recording it twice.',
            );
          }
        },
      });
  }

  private clearSavedPayment(): void {
    try {
      this.payments.clear();
    } catch {
      this.storageError.set(true);
    }
  }

  private mutate(request: Observable<BillingResponse>, notice: string): void {
    this.clearMessage();
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (response: BillingResponse): void => {
          this.data.set(response);
          this.bookingDraft.set(null);
          this.notice.set(notice);
        },
        error: (error: unknown): void => {
          this.stale.set(error instanceof HttpErrorResponse && error.status === 409);
          this.error.set(this.errorMessage(error, 'Unable to save the change. Please try again.'));
        },
      });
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

  private currentMonth(): string {
    const parts: Intl.DateTimeFormatPart[] = new Intl.DateTimeFormat('en-SG', {
      timeZone: 'Asia/Singapore',
      year: 'numeric',
      month: '2-digit',
    }).formatToParts(new Date());
    const year: string =
      parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'year')?.value ?? '';
    const month: string =
      parts.find((part: Intl.DateTimeFormatPart): boolean => part.type === 'month')?.value ?? '';
    return `${year}-${month}`;
  }

  private paymentKey(): string {
    const bytes: Uint8Array = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (value: number): string => value.toString(16).padStart(2, '0')).join(
      '',
    );
  }
}
