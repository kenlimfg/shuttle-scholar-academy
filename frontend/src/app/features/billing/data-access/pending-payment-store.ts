import { inject, Injectable } from '@angular/core';

import { AuthService } from '../../accounts/data-access/auth.service';
import { PaymentAttempt, PaymentKind } from './billing.models';

export class InvalidPendingPaymentError extends Error {}

@Injectable({ providedIn: 'root' })
export class PendingPaymentStore {
  private readonly auth: AuthService = inject(AuthService);

  read(): PaymentAttempt | null {
    const key: string | null = this.key();
    const value: string | null = key ? sessionStorage.getItem(key) : null;
    if (!value) return null;
    let parsed: unknown;
    try {
      parsed = JSON.parse(value) as unknown;
    } catch {
      throw new InvalidPendingPaymentError('The saved payment recovery entry is unreadable.');
    }
    if (!this.isPaymentAttempt(parsed))
      throw new InvalidPendingPaymentError('The saved payment recovery entry is invalid.');
    return parsed;
  }

  save(attempt: PaymentAttempt): void {
    const key: string | null = this.key();
    if (key) sessionStorage.setItem(key, JSON.stringify(attempt));
  }

  clear(): void {
    const key: string | null = this.key();
    if (key) sessionStorage.removeItem(key);
  }

  clearInvalid(): void {
    try {
      this.read();
    } catch (error: unknown) {
      if (!(error instanceof InvalidPendingPaymentError)) throw error;
      this.clear();
    }
  }

  private isPaymentAttempt(value: unknown): value is PaymentAttempt {
    if (
      !this.isRecord(value) ||
      typeof value['month'] !== 'string' ||
      !/^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(value['month']) ||
      typeof value['billId'] !== 'string' ||
      !value['billId']
    )
      return false;
    const request: unknown = value['request'];
    if (
      !this.isRecord(request) ||
      typeof request['request_key'] !== 'string' ||
      !request['request_key'] ||
      request['request_key'].length > 100 ||
      !this.positiveInteger(request['version'])
    )
      return false;
    if (value['kind'] === PaymentKind.Settlement) return true;
    if (
      value['kind'] !== PaymentKind.Receipt ||
      !this.positiveInteger(request['amount_minor']) ||
      typeof request['note'] !== 'string'
    )
      return false;
    const allocations: unknown = request['allocations'];
    return (
      allocations === undefined ||
      (Array.isArray(allocations) &&
        allocations.every(
          (allocation: unknown): boolean =>
            this.isRecord(allocation) &&
            typeof allocation['charge_id'] === 'string' &&
            allocation['charge_id'].length > 0 &&
            this.positiveInteger(allocation['amount_minor']),
        ))
    );
  }

  private isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
  }

  private positiveInteger(value: unknown): boolean {
    return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
  }

  private key(): string | null {
    const user: { readonly business_id: string; readonly id: string } | undefined =
      this.auth.session()?.user;
    return user ? `shuttle-scholar.pending-payment.${user.business_id}.${user.id}` : null;
  }
}
