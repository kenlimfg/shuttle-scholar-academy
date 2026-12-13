import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, Mock, vi } from 'vitest';

import { BillingFrequency, FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import {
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
import { Billing } from './billing';
import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';
import { AvailableCarryover } from '../../../reconciliation/data-access/reconciliation.models';

class MemoryPaymentStore {
  attempt: PaymentAttempt | null = null;
  invalid: boolean = false;
  unavailable: boolean = false;

  read(): PaymentAttempt | null {
    if (this.invalid) throw new InvalidPendingPaymentError('Invalid');
    return this.attempt;
  }

  save(attempt: PaymentAttempt): void {
    if (this.unavailable) throw new Error('Unavailable');
    this.attempt = attempt;
  }

  clear(): void {
    this.attempt = null;
  }
  clearInvalid(): void {
    this.invalid = false;
  }
}

function charge(id: string): Charge {
  return {
    id,
    participant_id: `participant-${id}`,
    lesson_id: `lesson-${id}`,
    lesson_title: 'Adults group',
    starts_at: '2026-12-05T01:00:00Z',
    amount_minor: 6500,
    fee_amount_minor: 6500,
    court_amount_minor: 0,
    received_minor: 0,
    waived_minor: 0,
    credited_minor: 0,
    balance_minor: 6500,
  };
}

function response(): BillingResponse {
  const monthly: Bill = {
    id: 'bill-monthly',
    student_id: 'student-1',
    student_name: 'Ana',
    month: '2026-12',
    billing_frequency: BillingFrequency.Monthly,
    currency: 'SGD',
    version: 1,
    total_minor: 13000,
    received_minor: 0,
    waived_minor: 0,
    credited_minor: 0,
    balance_minor: 13000,
    charges: [charge('charge-1'), charge('charge-2')],
    receipts: [],
  };
  const afterLesson: Bill = {
    ...monthly,
    id: 'bill-lesson',
    billing_frequency: BillingFrequency.AfterLesson,
    total_minor: 6500,
    balance_minor: 6500,
    charges: [charge('charge-3')],
  };
  return {
    month: '2026-12',
    currency: 'SGD',
    business_timezone: 'Asia/Singapore',
    bills: [monthly, afterLesson],
    bookings: [
      {
        participant_id: 'participant-1',
        lesson_id: 'lesson-1',
        lesson_title: 'Adults group',
        starts_at: '2026-12-05T01:00:00Z',
        student_id: 'student-2',
        student_name: 'Bea',
        currency: 'SGD',
        billing_frequency: BillingFrequency.Monthly,
        version: 1,
        fee_amount_minor: 6500,
        fee_unit: RateUnit.Lesson,
        fee_scope: FeeScope.Student,
        fee_duration_minutes: 60,
        amount_minor: 6500,
        pricing_issue: null,
        charge_id: null,
      },
    ],
  };
}

describe('Billing', (): void => {
  let fixture: ComponentFixture<Billing>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let saved: BillingResponse;
  let store: MemoryPaymentStore;
  let pending: boolean;

  beforeEach((): void => {
    store = new MemoryPaymentStore();
    TestBed.configureTestingModule({
      imports: [Billing],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: PendingPaymentStore, useValue: store },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    saved = response();
    pending = false;
    createComponent();
  });

  afterEach((): void => {
    http.verify();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('displays available carryover without deducting it until the owner chooses the bill', async (): Promise<void> => {
    saved = {
      ...saved,
      carryovers: [
        {
          id: 'credit',
          version: 4,
          student_id: 'student-1',
          student_name: 'Ana',
          lesson_title: 'Adults group',
          source_month: '2026-11',
          starts_at: '2026-11-11T10:00:00Z',
          amount_minor: 6500,
          currency: 'SGD',
        },
      ],
    };
    await load();
    expect(element.textContent).toContain('This credit has not been deducted.');
    const card: HTMLElement = element.querySelector('[data-bill-id="bill-monthly"]')!;
    card.querySelector('summary')!.click();
    button('Apply credit to this bill', card).click();
    const write: TestRequest = http.expectOne('/api/v1/reconciliation/credit/apply-credit');
    expect(write.request.body).toMatchObject({
      version: 4,
      target_bill_id: 'bill-monthly',
      bill_version: 1,
    });
    write.flush({});
    read().flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.textContent).toContain('Carried lesson applied. No payment was recorded.');
    expect(element.querySelector('[data-bill-id]')).toBeNull();
    button('Retry').click();
    read().flush({ ...saved, carryovers: [] });
    await fixture.whenStable();
    expect(element.textContent).not.toContain('This credit has not been deducted.');
    expect(element.querySelector('[data-bill-id="bill-monthly"]')).not.toBeNull();
    expect(store.attempt).toBeNull();
  });

  function createComponent(): void {
    fixture = TestBed.createComponent(Billing);
    element = fixture.nativeElement as HTMLElement;
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): void => {
      pending = value;
    });
    fixture.detectChanges();
  }

  function read(): TestRequest {
    return http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/billing',
    );
  }

  async function load(): Promise<void> {
    const request: TestRequest = read();
    saved = { ...saved, month: request.request.params.get('month')! };
    request.flush(saved);
    await fixture.whenStable();
  }

  it('prioritizes payment recovery over a different calendar month', async (): Promise<void> => {
    await load();
    fixture.destroy();
    store.attempt = {
      kind: PaymentKind.Settlement,
      billId: 'bill-monthly',
      month: '2026-12',
      request: { request_key: 'pending-payment', version: 1 },
    };
    TestBed.inject(WorkspaceNavigation).navigate(WorkspaceView.Billing, {
      month: '2027-02',
      lessonId: 'lesson-2',
    });
    createComponent();
    const request: TestRequest = read();
    expect(request.request.params.get('month')).toBe('2026-12');
    request.flush(saved);
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#billing-month')?.value).toBe('2026-12');
    expect(element.textContent).toContain('A payment is awaiting confirmation');
    expect(pending).toBe(true);
  });

  function card(): HTMLElement {
    return element.querySelector<HTMLElement>('[data-bill-id="bill-monthly"]')!;
  }

  function button(name: string, parent: HTMLElement = element): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      parent.querySelectorAll<HTMLButtonElement>('button'),
    ).find((candidate: HTMLButtonElement): boolean => candidate.textContent?.trim() === name);
    expect(result, `Expected button: ${name}`).toBeDefined();
    return result!;
  }

  async function change(id: string, value: string, event: string = 'input'): Promise<void> {
    const input: HTMLInputElement = element.querySelector<HTMLInputElement>(`#${id}`)!;
    input.value = value;
    input.dispatchEvent(new Event(event));
    await fixture.whenStable();
  }

  async function openReceipt(): Promise<void> {
    button('Advanced', card()).click();
    await fixture.whenStable();
    button('Record partial payment', card()).click();
    await fixture.whenStable();
  }

  function receivedBill(amount: number, key: string = 'test-key'): Bill {
    const bill: Bill = saved.bills[0];
    return {
      ...bill,
      version: 2,
      received_minor: amount,
      balance_minor: bill.total_minor - amount,
      charges: bill.charges.map((row: Charge, index: number): Charge => ({
        ...row,
        received_minor: index === 0 ? Math.min(amount, 6500) : Math.max(amount - 6500, 0),
        balance_minor: index === 0 ? Math.max(6500 - amount, 0) : 6500 - Math.max(amount - 6500, 0),
      })),
      receipts: [
        {
          id: 'receipt-1',
          request_key: key,
          amount_minor: amount,
          note: 'Bank transfer',
          created_at: '2026-12-05T02:00:00Z',
          allocations: [
            { charge_id: 'charge-1', amount_minor: Math.min(amount, 6500) },
            ...(amount > 6500 ? [{ charge_id: 'charge-2', amount_minor: amount - 6500 }] : []),
          ],
        },
      ],
    };
  }

  it('shows monthly and after-lesson bills, with separate currency totals', async (): Promise<void> => {
    saved = { ...saved, bills: [saved.bills[0], { ...saved.bills[1], currency: 'USD' }] };
    await load();
    expect(element.textContent).toContain('To pay');
    expect(element.textContent).toContain('After-lesson bill');
    expect(element.textContent).toContain('Outstanding SGD 130.00');
    expect(element.textContent).toContain('Outstanding USD 65.00');
    expect(element.textContent).not.toContain('SGD 195.00');
  });

  it('generates with explicit court-cost opt in and prevents repeated clicks while saving', async (): Promise<void> => {
    await load();
    const costs: HTMLInputElement =
      element.querySelector<HTMLInputElement>('.billing-toolbar input')!;
    costs.click();
    await fixture.whenStable();
    button('Prepare bills').click();
    await fixture.whenStable();
    expect(button('Prepare bills').disabled).toBe(true);
    expect(pending).toBe(true);
    const request: TestRequest = http.expectOne(`/api/v1/billing/${saved.month}/generate`);
    expect(request.request.body as unknown).toEqual({ include_court_costs: true });
    request.flush(saved);
    await fixture.whenStable();
    expect(pending).toBe(false);
  });

  it('edits a booking preference and explicit fee while keeping drafts after a failed save', async (): Promise<void> => {
    await load();
    button('Booking details').click();
    await fixture.whenStable();
    button('Edit booking billing').click();
    await fixture.whenStable();
    await change('booking-frequency-participant-1', 'after_lesson', 'change');
    await change('booking-fee-participant-1', '40.50');
    expect(pending).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#billing-month')?.disabled).toBe(true);
    button('Save billing preference').click();
    const request: TestRequest = http.expectOne('/api/v1/participants/participant-1/billing');
    expect(request.request.body as unknown).toEqual({
      version: 1,
      billing_frequency: 'after_lesson',
      fee_amount_minor: 4050,
    });
    request.flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector<HTMLInputElement>('#booking-fee-participant-1')?.value).toBe(
      '40.50',
    );
    button('Discard changes').click();
    await fixture.whenStable();
    expect(pending).toBe(false);
  });

  it('settles only the selected bill using randomness available on a LAN HTTP origin', async (): Promise<void> => {
    await load();
    const randomUuid: ReturnType<typeof vi.spyOn> = vi
      .spyOn(crypto, 'randomUUID')
      .mockImplementation((): never => {
        throw new Error('Unavailable on HTTP');
      });
    const paid: HTMLButtonElement = element.querySelector<HTMLButtonElement>('#paid-bill-lesson')!;
    paid.click();
    await fixture.whenStable();
    expect(paid.disabled).toBe(true);
    const request: TestRequest = http.expectOne('/api/v1/bills/bill-lesson/settle');
    const body: { request_key: string; version: number } = request.request.body as {
      request_key: string;
      version: number;
    };
    expect(body.version).toBe(1);
    expect(body.request_key).toMatch(/^[0-9a-f]{32}$/);
    expect(randomUuid).not.toHaveBeenCalled();
    request.flush({ ...saved.bills[1], version: 2, received_minor: 6500, balance_minor: 0 });
    await fixture.whenStable();
    expect(element.querySelector('#paid-bill-lesson')).toBeNull();
    expect(element.querySelector('[data-bill-id="bill-lesson"]')?.textContent).toContain(
      'S$65 received',
    );
    expect(element.querySelector<HTMLButtonElement>('#paid-bill-monthly')?.disabled).toBe(false);
    http.expectNone((candidate: HttpRequest<unknown>): boolean => /attendance/.test(candidate.url));
    expect(store.attempt).toBeNull();
  });

  it('validates custom allocations then records a partial receipt with retained amounts', async (): Promise<void> => {
    await load();
    await openReceipt();
    await change('receipt-amount', '100');
    await change('receipt-note', 'Bank transfer');
    element.querySelector<HTMLInputElement>('.receipt-form input[type="checkbox"]')!.click();
    await fixture.whenStable();
    await change('allocation-charge-1', '65');
    await change('allocation-charge-2', '30');
    button('Save receipt').click();
    await fixture.whenStable();
    expect(element.textContent).toContain('Allocations must add up');
    http.expectNone('/api/v1/bills/bill-monthly/receipts');
    await change('allocation-charge-2', '35');
    button('Save receipt').click();
    const request: TestRequest = http.expectOne('/api/v1/bills/bill-monthly/receipts');
    const body: ReceiptRequest = request.request.body as ReceiptRequest;
    expect(body.amount_minor).toBe(10000);
    expect(body.note).toBe('Bank transfer');
    expect(body.allocations).toEqual([
      { charge_id: 'charge-1', amount_minor: 6500 },
      { charge_id: 'charge-2', amount_minor: 3500 },
    ]);
    request.flush(receivedBill(10000, body.request_key));
    await fixture.whenStable();
    expect(card().textContent).toContain('SGD 30.00');
    expect(card().textContent).toContain('SGD 35.00 allocated to');
    expect(pending).toBe(false);
  });

  it('keeps the exact partial receipt command through uncertain response, expired session and remount', async (): Promise<void> => {
    await load();
    await openReceipt();
    await change('receipt-amount', '40');
    button('Save receipt').click();
    const first: TestRequest = http.expectOne('/api/v1/bills/bill-monthly/receipts');
    const body: ReceiptRequest = first.request.body as ReceiptRequest;
    first.error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(pending).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#receipt-amount')?.disabled).toBe(false);
    expect(element.querySelector<HTMLFieldSetElement>('.receipt-form fieldset')?.disabled).toBe(
      true,
    );
    button('Retry payment').click();
    const expired: TestRequest = http.expectOne('/api/v1/bills/bill-monthly/receipts');
    expect(expired.request.body as unknown).toEqual(body);
    expired.flush({}, { status: 401, statusText: 'Unauthorized' });
    await fixture.whenStable();
    expect(store.attempt?.request).toEqual(body);
    fixture.destroy();
    createComponent();
    await load();
    button('Retry payment').click();
    const retry: TestRequest = http.expectOne('/api/v1/bills/bill-monthly/receipts');
    expect(retry.request.body as unknown).toEqual(body);
    retry.flush(receivedBill(4000, body.request_key));
    await fixture.whenStable();
    expect(store.attempt).toBeNull();
    expect(pending).toBe(false);
  });

  it('waits for the initial bill read before replaying a recovered payment', async (): Promise<void> => {
    await load();
    fixture.destroy();
    const request: ReceiptRequest = {
      request_key: 'recovered-partial-payment',
      version: 1,
      amount_minor: 4000,
      note: '',
    };
    store.attempt = {
      kind: PaymentKind.Receipt,
      billId: 'bill-monthly',
      month: saved.month,
      request,
    };
    createComponent();
    const initialRead: TestRequest = read();
    expect(button('Retry payment').disabled).toBe(true);
    button('Retry payment').dispatchEvent(new Event('click'));
    http.expectNone('/api/v1/bills/bill-monthly/receipts');
    expect(store.attempt?.request).toEqual(request);

    initialRead.flush(saved);
    await fixture.whenStable();
    expect(button('Retry payment').disabled).toBe(false);
    button('Retry payment').click();
    const retry: TestRequest = http.expectOne('/api/v1/bills/bill-monthly/receipts');
    expect(retry.request.body as unknown).toEqual(request);
    retry.flush(receivedBill(4000, request.request_key));
    await fixture.whenStable();
    expect(card().textContent).toContain('S$90 to pay');
    expect(card().textContent).toContain('S$40 received');
    expect(store.attempt).toBeNull();
    expect(pending).toBe(false);
  });

  it('retains the draft on a proven stale-version rejection and enables explicit reload', async (): Promise<void> => {
    await load();
    await openReceipt();
    await change('receipt-amount', '50');
    button('Save receipt').click();
    http
      .expectOne('/api/v1/bills/bill-monthly/receipts')
      .flush({ detail: 'Bill changed.' }, { status: 409, statusText: 'Conflict' });
    await fixture.whenStable();
    expect(store.attempt).toBeNull();
    expect(element.querySelector<HTMLInputElement>('#receipt-amount')?.value).toBe('50');
    expect(pending).toBe(true);
    button('Discard and reload').click();
    read().flush(saved);
    await fixture.whenStable();
    expect(pending).toBe(false);
  });

  it('prevents sending a payment when its recovery command cannot be saved', async (): Promise<void> => {
    await load();
    store.unavailable = true;
    element.querySelector<HTMLButtonElement>('#paid-bill-monthly')!.click();
    await fixture.whenStable();
    expect(element.textContent).toContain('No payment was sent.');
    http.expectNone('/api/v1/bills/bill-monthly/settle');
  });

  it('lets the owner inspect receipts and clear an invalid recovery entry', async (): Promise<void> => {
    await load();
    fixture.destroy();
    store.invalid = true;
    createComponent();
    await load();
    expect(element.querySelector<HTMLButtonElement>('#paid-bill-monthly')?.disabled).toBe(true);
    button('Advanced', card()).click();
    await fixture.whenStable();
    expect(card().textContent).toContain('No payments recorded.');
    button('Clear invalid recovery entry').click();
    await fixture.whenStable();
    expect(element.querySelector<HTMLButtonElement>('#paid-bill-monthly')?.disabled).toBe(false);
  });

  it('loads the selected month and shows its empty billing state', async (): Promise<void> => {
    const old: TestRequest = read();
    old.flush(saved);
    await fixture.whenStable();
    await change('billing-month', '2027-01', 'change');
    const next: TestRequest = read();
    next.flush({ ...saved, month: '2027-01', bills: [], bookings: [] });
    await fixture.whenStable();
    expect(element.textContent).toContain('No confirmed bookings to bill');
    expect(button('Prepare bills').disabled).toBe(true);
  });

  it('distinguishes cancelled and credited amounts from received payments', async (): Promise<void> => {
    const bill: Bill = saved.bills[0];
    saved = {
      ...saved,
      bills: [
        {
          ...bill,
          waived_minor: 6500,
          credited_minor: 6500,
          balance_minor: 0,
          charges: bill.charges.map((entry: Charge, index: number): Charge => ({
            ...entry,
            waived_minor: index === 0 ? 6500 : 0,
            credited_minor: index === 1 ? 6500 : 0,
            balance_minor: 0,
          })),
        },
      ],
    };
    await load();
    expect(card().textContent).toContain('Settled with adjustments');
    expect(card().querySelector('#paid-bill-monthly')).toBeNull();
    button('Advanced', card()).click();
    await fixture.whenStable();
    expect(card().textContent).toContain('Received SGD 0.00');
    expect(card().textContent).toContain('Cancelled SGD 65.00');
    expect(card().textContent).toContain('Credit applied SGD 65.00');
    expect(card().querySelector('[data-charge-id="charge-1"]')?.textContent).toContain(
      'Cancelled SGD 65.00',
    );
    expect(card().querySelector('[data-charge-id="charge-2"]')?.textContent).toContain(
      'Credit applied SGD 65.00',
    );
  });

  function carryover(): AvailableCarryover {
    return {
      id: 'december-lesson',
      version: 2,
      student_id: 'student-1',
      student_name: 'Ken',
      lesson_title: 'Tuesday adults',
      source_month: '2026-12',
      original_bill_month: '2026-12',
      starts_at: '2026-12-01T12:00:00Z',
      amount_minor: 6500,
      currency: 'SGD',
      apply_on_prepare: true,
    };
  }

  it.each([
    { billedMonth: '2026-12', paymentMonth: 'December' },
    { billedMonth: '2026-11', paymentMonth: 'November' },
  ])(
    'copies the net quote for a missed December lesson originally billed in $paymentMonth',
    async ({ billedMonth, paymentMonth }): Promise<void> => {
      const credit: AvailableCarryover = { ...carryover(), original_bill_month: billedMonth };
      const bill: Bill = {
        ...saved.bills[0],
        student_name: 'Ken',
        month: '2027-01',
        total_minor: 26000,
        credited_minor: 6500,
        balance_minor: 19500,
        applied_carryovers: [credit],
        charges: ['05', '12', '19', '26'].map((day: string): Charge => ({
          ...charge(day),
          starts_at: `2027-01-${day}T10:00:00Z`,
          credited_minor: day === '05' ? 6500 : 0,
          balance_minor: day === '05' ? 0 : 6500,
        })),
      };
      saved = { ...saved, bills: [bill] };
      const writeText: Mock<Clipboard['writeText']> = vi
        .fn<Clipboard['writeText']>()
        .mockResolvedValue();
      vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText } } }));
      await load();
      expect(card().textContent).toContain(
        `4 Tuesdays billed · 1 covered by ${paymentMonth}’s payment · 3 to pay`,
      );
      button('Copy message', card()).click();
      await fixture.whenStable();
      expect(writeText).toHaveBeenCalledWith(
        `Hi Ken, your January bill covers 4 Tuesdays. One is covered by your ${paymentMonth} payment, so the amount to transfer is S$195. Thanks!`,
      );
      expect(card().textContent).toContain('S$195 to pay');
      expect(store.attempt).toBeNull();
      expect(pending).toBe(false);
    },
  );

  it('falls back to a selectable per-bill message for partial, mixed-price, non-SGD bills without clipboard access', async (): Promise<void> => {
    const usd: Bill = {
      ...saved.bills[0],
      currency: 'USD',
      total_minor: 15500,
      received_minor: 2500,
      credited_minor: 6500,
      balance_minor: 6500,
      charges: [charge('one'), { ...charge('two'), amount_minor: 9000 }],
    };
    saved = { ...saved, bills: [usd, saved.bills[1]] };
    vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: undefined } }));
    await load();
    button('Copy message', card()).click();
    await fixture.whenStable();
    const message: HTMLTextAreaElement = card().querySelector('textarea[readonly]')!;
    expect(message.value).toContain('USD 65 credit');
    expect(message.value).toContain(
      'After your payment of USD 25, the remaining amount to transfer is USD 65.',
    );
    expect(message.value).not.toContain('already paid in');
    expect(element.querySelector('[data-bill-id="bill-lesson"] textarea')).toBeNull();
  });

  it('withholds an incomplete or undeducted monthly quote without blocking a separate after-lesson bill', async (): Promise<void> => {
    const credit: AvailableCarryover = carryover();
    saved = {
      ...saved,
      carryovers: [credit],
      bookings: [
        { ...saved.bookings[0], awaiting_reply: true },
        { ...saved.bookings[0], participant_id: 'second', awaiting_reply: true },
      ],
    };
    await load();
    expect(element.querySelectorAll('.awaiting-list li')).toHaveLength(1);
    expect(card().textContent).toContain('Prepare bills to deduct the carried lesson');
    expect(card().textContent).not.toContain('Copy message');
    expect(card().querySelector('#paid-bill-monthly')).toBeNull();
    const afterLesson: HTMLElement = element.querySelector('[data-bill-id="bill-lesson"]')!;
    expect(button('Copy message', afterLesson).disabled).toBe(false);
    const writeText: Mock<Clipboard['writeText']> = vi
      .fn<Clipboard['writeText']>()
      .mockResolvedValue();
    vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText } } }));
    button('Copy message', afterLesson).click();
    await fixture.whenStable();
    expect(writeText).toHaveBeenCalledWith(
      'Hi Ana, this bill is for Adults group on 5 Dec. The amount to transfer is S$65. Thanks!',
    );
    expect(button('Prepare bills').disabled).toBe(false);
    button('Prepare bills').click();
    http.expectOne(`/api/v1/billing/${saved.month}/generate`).flush({
      ...saved,
      carryovers: [{ ...credit, amount_minor: 20000 }],
      bookings: [
        {
          ...saved.bookings[0],
          student_id: 'student-1',
        },
      ],
    });
    await fixture.whenStable();
    expect(card().textContent).toContain('Waiting for date confirmations');
  });

  it('keeps a valid monthly quote when another currency awaits replies or available credits cannot reduce that bill', async (): Promise<void> => {
    const credit: AvailableCarryover = carryover();
    saved = {
      ...saved,
      carryovers: [
        { ...credit, id: 'alternative', apply_on_prepare: false },
        { ...credit, id: 'too-large', amount_minor: 14000 },
        { ...credit, id: 'other-currency', currency: 'USD' },
      ],
      bookings: [
        { ...saved.bookings[0], student_id: 'student-1', currency: 'USD', awaiting_reply: true },
      ],
    };
    await load();
    expect(button('Copy message', card()).disabled).toBe(false);
    expect(button('Mark paid', card()).disabled).toBe(false);
    expect(card().querySelector('.balance')?.textContent).toContain('S$130 to pay');
  });

  it('lists only missing replies while keeping confirmed shared-fee partners on hold', async (): Promise<void> => {
    const booking: BillingBooking = {
      ...saved.bookings[0],
      fee_scope: FeeScope.Lesson,
      awaiting_reply: true,
    };
    saved = {
      ...saved,
      bookings: [
        { ...booking, awaiting_student_reply: true },
        {
          ...booking,
          student_id: 'student-1',
          student_name: 'Ana',
          participant_id: 'partner',
          awaiting_student_reply: false,
        },
      ],
    };
    await load();
    const waiting: Element = element.querySelector('[aria-labelledby="awaiting-heading"]')!;
    expect(waiting.querySelector('ul')?.textContent?.trim()).toBe('Bea');
    expect(waiting.textContent).toContain('Shared lesson fees wait until everyone');
    expect(card().textContent).toContain('waiting for other students to reply');
    expect(card().textContent).not.toContain('Copy message');
    expect(button('Prepare bills').disabled).toBe(true);
  });

  it('does not call a fully credited bill settled while new confirmed dates are unbilled', async (): Promise<void> => {
    const bill: Bill = saved.bills[0];
    saved = {
      ...saved,
      bills: [{ ...bill, balance_minor: 0, credited_minor: bill.total_minor }],
      bookings: [
        { ...saved.bookings[0], student_id: bill.student_id, student_name: bill.student_name },
      ],
    };
    await load();
    expect(card().textContent).toContain('Prepare bills to include all confirmed bookings.');
    expect(card().textContent).not.toContain('Nothing to pay');
    expect(card().textContent).not.toContain('Settled with adjustments');
    expect(card().querySelector('.balance')).toBeNull();
    expect(card().querySelector('button.primary-button')).toBeNull();
  });

  it.each([
    { priceIssue: null, action: 'Choose Prepare bills to update the amounts.' },
    {
      priceIssue: 'Missing fee.',
      action: 'Review the prices in Booking details before preparing bills.',
    },
  ])(
    'flags new confirmed bookings alongside previously paid bills: $action',
    async ({ priceIssue, action }): Promise<void> => {
      const bill: Bill = saved.bills[0];
      saved = {
        ...saved,
        bills: [{ ...bill, balance_minor: 0, received_minor: bill.total_minor }],
        bookings: [
          { ...saved.bookings[0], pricing_issue: priceIssue },
          {
            ...saved.bookings[0],
            participant_id: 'another',
            student_id: 'student-3',
            awaiting_reply: true,
          },
        ],
      };
      await load();
      expect(element.textContent).toContain(`1 confirmed booking is not yet billed. ${action}`);
      expect(card().textContent).toContain('S$130 received');
      button('Reload bills').click();
      read().flush({
        ...saved,
        bookings: [{ ...saved.bookings[0], charge_id: 'new-charge' }, saved.bookings[1]],
      });
      await fixture.whenStable();
      expect(element.textContent).not.toContain('not yet billed.');
    },
  );
});
