import { HttpRequest, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { CurrencyFigures, Expense, Report } from '../../data-access/reporting.models';
import { Reporting } from './reporting';

const figures: CurrencyFigures = {
  currency: 'SGD',
  attributable_income_minor: 26000,
  cash_received_minor: 6500,
  outstanding_fees_minor: 19500,
  unused_credits_minor: 6500,
  confirmed_resource_cost_minor: 4000,
  manual_lesson_cost_minor: 1000,
  general_expense_minor: 2000,
  estimated_profit_minor: 19000,
  proposed_resource_cost_minor: 5000,
  unknown_confirmed_cost_count: 0,
  unknown_proposed_cost_count: 1,
  unpriced_booking_count: 0,
};

const savedExpense: Expense = {
  id: 'expense-1',
  version: 1,
  month: '2026-12',
  lesson_id: null,
  description: 'Shuttlecocks',
  amount_minor: 2000,
  currency: 'SGD',
  is_reversed: false,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
};

function report(): Report {
  return {
    month: '2026-12',
    currency: 'SGD',
    business_timezone: 'Asia/Singapore',
    totals: [figures],
    days: [
      {
        date: '2026-12-05',
        figures: [{ ...figures, general_expense_minor: 0, estimated_profit_minor: 21000 }],
      },
    ],
    lessons: [
      {
        ...figures,
        lesson_id: 'lesson-1',
        title: 'Adults group',
        starts_at: '2026-12-05T01:00:00Z',
        local_date: '2026-12-05',
        participant_count: 4,
        estimated_profit_minor: 21000,
      },
    ],
    expenses: [savedExpense],
  };
}

describe('Reporting', (): void => {
  let fixture: ComponentFixture<Reporting>;
  let http: HttpTestingController;
  let element: HTMLElement;
  let pending: boolean;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [Reporting],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Reporting);
    element = fixture.nativeElement as HTMLElement;
    pending = false;
    fixture.componentInstance.pendingChangesChange.subscribe((value: boolean): void => {
      pending = value;
    });
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  async function load(value: Report = report()): Promise<void> {
    http
      .expectOne((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/reports')
      .flush(value);
    await fixture.whenStable();
  }

  function button(name: string): HTMLButtonElement {
    const result: HTMLButtonElement | undefined = Array.from(
      element.querySelectorAll<HTMLButtonElement>('button'),
    ).find((entry: HTMLButtonElement): boolean => entry.textContent?.trim() === name);
    expect(result, `Expected ${name}`).toBeDefined();
    return result!;
  }

  async function input(id: string, value: string): Promise<void> {
    const field: HTMLInputElement = element.querySelector<HTMLInputElement>(`#${id}`)!;
    field.value = value;
    field.dispatchEvent(new Event('input'));
    await fixture.whenStable();
  }

  async function createDraft(): Promise<void> {
    button('Add expense').click();
    await fixture.whenStable();
    await input('expense-description', 'Owner coaching time');
    await input('expense-amount', '25.50');
  }

  it('keeps income, receipts, balances, unused credit, and general expenses distinct', async (): Promise<void> => {
    await load();
    const summary: HTMLElement = element.querySelector<HTMLElement>(
      '[aria-label="SGD monthly figures"]',
    )!;
    expect(summary.textContent).toContain('Attributable lesson incomeSGD 260.00');
    expect(summary.textContent).toContain('Cash received this monthSGD 65.00');
    expect(summary.textContent).toContain("Outstanding fees on this month's billsSGD 195.00");
    expect(summary.textContent).toContain('Unused credits · all monthsSGD 65.00');
    expect(summary.textContent).toContain('Estimated monthly profitSGD 190.00');
    expect(element.querySelector('[data-lesson-id="lesson-1"]')?.textContent).toContain(
      'SGD 210.00',
    );
  });

  it('labels unknown prices as incomplete and preserves separate currencies', async (): Promise<void> => {
    await load({
      ...report(),
      totals: [
        { ...figures, unknown_confirmed_cost_count: 1, estimated_profit_minor: null },
        { ...figures, currency: 'USD', estimated_profit_minor: -1500 },
      ],
    });
    expect(element.querySelector('[aria-label="SGD monthly figures"]')?.textContent).toContain(
      'Estimated monthly profitIncomplete',
    );
    expect(element.querySelector('[aria-label="USD monthly figures"]')?.textContent).toContain(
      'USD -15.00',
    );
  });

  it('saves a general expense using integer cents and refreshes figures', async (): Promise<void> => {
    await load();
    await createDraft();
    expect(pending).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#report-month')?.disabled).toBe(true);
    button('Save expense').click();
    const save: TestRequest = http.expectOne('/api/v1/expenses');
    expect(save.request.body as unknown).toMatchObject({
      description: 'Owner coaching time',
      amount_minor: 2550,
      lesson_id: null,
      request_key: expect.stringMatching(/^[0-9a-f]{32}$/),
    });
    save.flush({ ...savedExpense, description: 'Owner coaching time', amount_minor: 2550 });
    await load();
    expect(pending).toBe(false);
    expect(element.querySelector('form')).toBeNull();
  });

  it('retries the identical create request after a lost response without allowing changes', async (): Promise<void> => {
    await load();
    await createDraft();
    button('Save expense').click();
    const first: TestRequest = http.expectOne('/api/v1/expenses');
    const body: unknown = first.request.body;
    first.error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(element.querySelector('fieldset')?.disabled).toBe(true);
    expect(pending).toBe(true);
    button('Retry same expense').click();
    const retry: TestRequest = http.expectOne('/api/v1/expenses');
    expect(retry.request.body as unknown).toEqual(body);
    retry.flush(savedExpense);
    await load();
    expect(pending).toBe(false);
  });

  it('retains a stale expense edit until explicit reload', async (): Promise<void> => {
    await load();
    button('Edit expense').click();
    await fixture.whenStable();
    await input('expense-description', 'Updated shuttlecocks');
    button('Save expense').click();
    const save: TestRequest = http.expectOne('/api/v1/expenses/expense-1');
    expect(save.request.method).toBe('PUT');
    expect(save.request.body as unknown).toEqual({
      version: 1,
      description: 'Updated shuttlecocks',
      amount_minor: 2000,
    });
    save.flush(
      { detail: 'Another operator saved first.', code: 'stale_version' },
      { status: 409, statusText: 'Conflict' },
    );
    await fixture.whenStable();
    expect(pending).toBe(true);
    expect(element.querySelector<HTMLInputElement>('#expense-description')?.value).toBe(
      'Updated shuttlecocks',
    );
    expect(button('Save expense').disabled).toBe(true);
    button('Discard and reload latest').click();
    await load({ ...report(), expenses: [{ ...savedExpense, version: 2 }] });
    expect(pending).toBe(false);
  });

  it('reverses an expense using its current version and retains its history', async (): Promise<void> => {
    await load();
    button('Reverse expense').click();
    const reverse: TestRequest = http.expectOne('/api/v1/expenses/expense-1/reverse');
    expect(reverse.request.body as unknown).toEqual({ version: 1 });
    reverse.flush({ ...savedExpense, version: 2, is_reversed: true });
    await load({ ...report(), expenses: [{ ...savedExpense, version: 2, is_reversed: true }] });
    expect(element.textContent).toContain('Reversed · retained for history');
    expect(element.querySelector('[data-expense-id="expense-1"] button')).toBeNull();
  });

  it('rejects invalid money without sending a write and permits discarding the draft', async (): Promise<void> => {
    await load();
    await createDraft();
    await input('expense-amount', '25.501');
    button('Save expense').click();
    await fixture.whenStable();
    http.expectNone('/api/v1/expenses');
    expect(element.querySelector('[role="alert"]')?.textContent).toContain('two decimal places');
    button('Discard expense changes').click();
    await fixture.whenStable();
    expect(pending).toBe(false);
  });

  it('restores the visible selected month when the month field is cleared', async (): Promise<void> => {
    await load();
    const month: HTMLInputElement = element.querySelector<HTMLInputElement>('#report-month')!;
    const selected: string = month.value;
    month.value = '';
    month.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(month.value).toBe(selected);
    http.expectNone((request: HttpRequest<unknown>): boolean => request.url === '/api/v1/reports');
    await createDraft();
    button('Save expense').click();
    const save: TestRequest = http.expectOne('/api/v1/expenses');
    expect(save.request.body as unknown).toMatchObject({ month: selected });
    save.flush(savedExpense);
    await load();
  });
});
