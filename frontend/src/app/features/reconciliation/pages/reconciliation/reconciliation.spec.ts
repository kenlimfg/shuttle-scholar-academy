import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { signal, WritableSignal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { AuthSession, DataMode, UserRole } from '../../../accounts/data-access/auth.models';
import { AuthService } from '../../../accounts/data-access/auth.service';
import { BillingFrequency } from '../../../academy/data-access/catalog.models';
import { AttendanceRoster } from '../../../attendance/data-access/attendance.models';
import { Bill } from '../../../billing/data-access/billing.models';
import { ResourceLesson } from '../../../planning/data-access/lesson-resource.models';
import { MonthlyPlanStatus } from '../../../planning/data-access/monthly-plan.models';
import {
  Entitlement,
  EntitlementStatus,
  ReconciliationCandidate,
  ReconciliationResponse,
} from '../../data-access/reconciliation.models';
import { Reconciliation } from './reconciliation';

function candidate(id: string, received: number): ReconciliationCandidate {
  return {
    participant_id: id,
    lesson_id: `lesson-${id}`,
    lesson_title: 'Adults group',
    starts_at: '2026-12-05T01:00:00Z',
    student_id: 'student-1',
    student_name: 'Ana',
    charge_id: `charge-${id}`,
    amount_minor: 6500,
    received_minor: received,
    bill_version: 5,
    currency: 'SGD',
    version: 3,
  };
}

function entitlement(): Entitlement {
  return {
    id: 'entitlement-1',
    participant_id: 'original',
    charge_id: 'charge-original',
    student_id: 'student-1',
    student_name: 'Ana',
    lesson_id: 'lesson-original',
    lesson_title: 'Adults group',
    starts_at: '2026-12-05T01:00:00Z',
    currency: 'SGD',
    amount_minor: 6500,
    waived_minor: 0,
    status: EntitlementStatus.Available,
    version: 2,
    replacement_participant_id: null,
    target_bill_id: null,
    events: [],
  };
}

function targetLesson(): ResourceLesson {
  return {
    id: 'target-lesson',
    title: 'January group',
    starts_at: '2027-01-05T01:00:00Z',
    ends_at: '2027-01-05T02:00:00Z',
    venue_id: null,
    venue_name: null,
    participant_count: 0,
    plan_status: MonthlyPlanStatus.Confirmed,
    currency: 'SGD',
    business_timezone: 'Asia/Singapore',
  };
}

function targetBill(id: string): Bill {
  return {
    id,
    student_id: 'student-1',
    student_name: 'Ana',
    month: '2027-01',
    billing_frequency: BillingFrequency.Monthly,
    currency: 'SGD',
    version: 4,
    total_minor: 13000,
    received_minor: 0,
    balance_minor: 13000,
    waived_minor: 0,
    credited_minor: 0,
    charges: [
      {
        id: 'target-charge',
        participant_id: 'target-participant',
        lesson_id: 'target-lesson',
        lesson_title: 'January group',
        starts_at: '2027-01-05T01:00:00Z',
        amount_minor: 13000,
        fee_amount_minor: 13000,
        court_amount_minor: 0,
        received_minor: 0,
        balance_minor: 13000,
        waived_minor: 0,
        credited_minor: 0,
      },
    ],
    receipts: [],
  };
}

describe('Reconciliation', (): void => {
  let fixture: ComponentFixture<Reconciliation>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let saved: ReconciliationResponse;
  let session: WritableSignal<AuthSession>;
  let pending: boolean;

  beforeEach((): void => {
    session = signal<AuthSession>({
      csrf_token: 'csrf',
      data_mode: DataMode.Sample,
      user: {
        id: 'owner',
        email: 'owner@example.com',
        display_name: 'Owner',
        business_id: 'academy',
        role: UserRole.Owner,
      },
    });
    TestBed.configureTestingModule({
      imports: [Reconciliation],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { session } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    saved = {
      month: '2026-12',
      business_timezone: 'Asia/Singapore',
      candidates: [candidate('paid', 6500), candidate('unpaid', 0), candidate('partial', 1000)],
      entitlements: [entitlement()],
    };
    pending = false;
    fixture = TestBed.createComponent(Reconciliation);
    element = fixture.nativeElement as HTMLElement;
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): void => {
      pending = value;
    });
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  function read(): TestRequest {
    return http.expectOne(
      (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/reconciliation',
    );
  }

  async function load(): Promise<void> {
    read().flush(saved);
    await fixture.whenStable();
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

  async function approvePaid(): Promise<void> {
    const card: HTMLElement = element.querySelector<HTMLElement>('[data-candidate-id="paid"]')!;
    button('Approve paid absence', card).click();
    await fixture.whenStable();
    await change('reconciliation-note', 'Owner approved this absence');
  }

  it('requires an explicit note and approval, blocks partly paid benefits, and protects drafts', async (): Promise<void> => {
    await load();
    const partial: HTMLElement = element.querySelector<HTMLElement>(
      '[data-candidate-id="partial"]',
    )!;
    expect(button('Approve paid absence', partial).disabled).toBe(true);
    const unpaid: HTMLElement = element.querySelector<HTMLElement>('[data-candidate-id="unpaid"]')!;
    button('Cancel unpaid lesson', unpaid).click();
    await fixture.whenStable();
    expect(document.activeElement).toBe(element.querySelector('form'));
    expect(button('Save decision').disabled).toBe(true);
    expect(pending).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#reconciliation-month')!.disabled).toBe(true);
    await change('reconciliation-note', 'Cancelled before payment');
    button('Save decision').click();
    const approval: TestRequest = http.expectOne('/api/v1/participants/unpaid/reconciliation');
    expect(approval.request.body as unknown).toEqual({
      version: 3,
      bill_version: 5,
      note: 'Cancelled before payment',
    });
    approval.flush({
      ...entitlement(),
      status: EntitlementStatus.CancelledUnpaid,
      amount_minor: 0,
      waived_minor: 6500,
    });
    saved = {
      ...saved,
      candidates: [],
      entitlements: [
        {
          ...entitlement(),
          status: EntitlementStatus.CancelledUnpaid,
          amount_minor: 0,
          waived_minor: 6500,
        },
      ],
    };
    await load();
    expect(pending).toBe(false);
    expect(element.textContent).toContain('Unpaid charge cancelled');
    expect(element.textContent).toContain('Cancelled charge SGD 65.00');
    expect(element.textContent).not.toContain('Use for makeup');
  });

  it('preserves an approval note after an uncertain failure and after a stale rejection', async (): Promise<void> => {
    await load();
    await approvePaid();
    button('Save decision').click();
    http.expectOne('/api/v1/participants/paid/reconciliation').error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(element.querySelector<HTMLTextAreaElement>('#reconciliation-note')!.value).toBe(
      'Owner approved this absence',
    );
    expect(button('Save decision').disabled).toBe(false);
    button('Save decision').click();
    http
      .expectOne('/api/v1/participants/paid/reconciliation')
      .flush(
        { detail: 'Changed elsewhere.', code: 'stale_version' },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    expect(element.querySelector<HTMLTextAreaElement>('#reconciliation-note')!.value).toBe(
      'Owner approved this absence',
    );
    expect(button('Save decision').disabled).toBe(true);
    expect(pending).toBe(true);
    button('Discard and reload').click();
    await load();
    expect(pending).toBe(false);
    expect(element.querySelector<HTMLTextAreaElement>('#reconciliation-note')).toBeNull();
  });

  it('uses the saved destination roster version for a makeup', async (): Promise<void> => {
    await load();
    button('Use for makeup').click();
    http
      .expectOne(
        (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/attendance-lessons',
      )
      .flush({ items: [] });
    await fixture.whenStable();
    await change('reconciliation-target-month', '2027-01', 'change');
    http
      .expectOne(
        (request: HttpRequest<unknown>): boolean => request.url === '/api/v1/attendance-lessons',
      )
      .flush({ items: [targetLesson()] });
    await fixture.whenStable();
    await change('reconciliation-target', 'target-lesson', 'change');
    const roster: AttendanceRoster = {
      lesson: targetLesson(),
      version: 7,
      participants: [],
      history: [],
    };
    http.expectOne('/api/v1/lessons/target-lesson/attendance').flush(roster);
    await fixture.whenStable();
    await change('reconciliation-note', 'Makeup agreed');
    button('Save decision').click();
    const request: TestRequest = http.expectOne('/api/v1/reconciliation/entitlement-1/makeup');
    expect(request.request.body as unknown).toEqual({
      version: 2,
      note: 'Makeup agreed',
      target_lesson_id: 'target-lesson',
      target_version: 7,
    });
    request.flush({ ...entitlement(), status: EntitlementStatus.Makeup });
    saved = { ...saved, entitlements: [{ ...entitlement(), status: EntitlementStatus.Makeup }] };
    await load();
    expect(element.textContent).toContain('Used for a makeup');
    expect(element.textContent).not.toContain('Apply later credit');
  });

  it('offers only a later bill with the same student, currency and enough balance', async (): Promise<void> => {
    await load();
    button('Apply later credit').click();
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/billing')
      .flush({ bills: [] });
    await fixture.whenStable();
    await change('reconciliation-target-month', '2027-01', 'change');
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/billing')
      .flush({
        bills: [
          targetBill('eligible'),
          { ...targetBill('other-student'), student_id: 'student-2' },
          { ...targetBill('other-currency'), currency: 'USD' },
          { ...targetBill('earlier'), month: '2026-12' },
          { ...targetBill('too-small'), balance_minor: 6400 },
        ],
      });
    await fixture.whenStable();
    const options: string[] = Array.from(
      element.querySelectorAll<HTMLOptionElement>('#reconciliation-target option'),
    ).map((option: HTMLOptionElement): string => option.value);
    expect(options).toEqual(['', 'eligible']);
    await change('reconciliation-target', 'eligible', 'change');
    await change('reconciliation-note', 'Apply carried credit');
    button('Save decision').click();
    const request: TestRequest = http.expectOne(
      '/api/v1/reconciliation/entitlement-1/apply-credit',
    );
    expect(request.request.body as unknown).toEqual({
      version: 2,
      note: 'Apply carried credit',
      target_bill_id: 'eligible',
      bill_version: 4,
    });
    request.flush({ ...entitlement(), status: EntitlementStatus.CreditApplied });
    await load();
  });

  it('requires a recorded reason for reversal and retains rejected reversal entries', async (): Promise<void> => {
    await load();
    button('Reverse decision').click();
    await fixture.whenStable();
    await change('reconciliation-note', 'Original absence was corrected');
    button('Save decision').click();
    const request: TestRequest = http.expectOne('/api/v1/reconciliation/entitlement-1/reverse');
    expect(request.request.body as unknown).toEqual({
      version: 2,
      note: 'Original absence was corrected',
    });
    request.flush(
      { detail: 'The replacement has already been attended.' },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(element.textContent).toContain('The replacement has already been attended.');
    expect(element.querySelector<HTMLTextAreaElement>('#reconciliation-note')!.value).toBe(
      'Original absence was corrected',
    );
  });

  it('shows decisions to coaches without owner controls', async (): Promise<void> => {
    session.update((current: AuthSession): AuthSession => ({
      ...current,
      user: { ...current.user, role: UserRole.Coach },
    }));
    await load();
    expect(element.textContent).toContain('Only the owner can approve');
    expect(element.textContent).not.toContain('Approve paid absence');
    expect(element.textContent).not.toContain('Use for makeup');
    expect(element.textContent).not.toContain('Reverse decision');
  });
});
