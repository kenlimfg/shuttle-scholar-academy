import { signal, WritableSignal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { AuthService } from '../../accounts/data-access/auth.service';
import { PaymentAttempt, PaymentKind } from './billing.models';
import { InvalidPendingPaymentError, PendingPaymentStore } from './pending-payment-store';

interface PaymentUserSession {
  readonly user: { readonly business_id: string; readonly id: string };
}

describe('Pending payment recovery', (): void => {
  let store: PendingPaymentStore;
  let session: WritableSignal<PaymentUserSession>;
  const key: string = 'shuttle-scholar.pending-payment.business-1.owner-1';
  const payment: PaymentAttempt = {
    kind: PaymentKind.Receipt,
    month: '2026-12',
    billId: 'bill-1',
    request: {
      request_key: 'retry-me',
      version: 2,
      amount_minor: 4000,
      note: 'Transfer',
      allocations: [{ charge_id: 'charge-1', amount_minor: 4000 }],
    },
  };

  beforeEach((): void => {
    session = signal({ user: { business_id: 'business-1', id: 'owner-1' } });
    TestBed.configureTestingModule({
      providers: [{ provide: AuthService, useValue: { session } }],
    });
    store = TestBed.inject(PendingPaymentStore);
  });

  afterEach((): void => {
    sessionStorage.removeItem(key);
    sessionStorage.removeItem('shuttle-scholar.pending-payment.business-1.owner-2');
  });

  it('preserves the exact command and isolates recovery by signed-in business and owner', (): void => {
    store.save(payment);
    expect(store.read()).toEqual(payment);
    session.set({ user: { business_id: 'business-1', id: 'owner-2' } });
    expect(store.read()).toBeNull();
    session.set({ user: { business_id: 'business-1', id: 'owner-1' } });
    expect(store.read()).toEqual(payment);
    store.clear();
    expect(store.read()).toBeNull();
  });

  it.each([
    '{',
    'null',
    '{}',
    '{"kind":"other","month":"2026-12","billId":"bill-1","request":{"request_key":"retry","version":1}}',
    JSON.stringify({ ...payment, request: { ...payment.request, amount_minor: '40' } }),
  ])('rejects malformed persisted commands: %s', (value: string): void => {
    sessionStorage.setItem(key, value);
    expect((): PaymentAttempt | null => store.read()).toThrow(InvalidPendingPaymentError);
    store.clearInvalid();
    expect(store.read()).toBeNull();
  });

  it('never clears a valid pending payment through invalid-entry recovery', (): void => {
    store.save(payment);
    store.clearInvalid();
    expect(store.read()).toEqual(payment);
  });
});
