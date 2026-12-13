import { BillingFrequency, FeeScope, RateUnit } from '../../academy/data-access/catalog.models';
import { AvailableCarryover } from '../../reconciliation/data-access/reconciliation.models';

export interface BillingBooking {
  readonly participant_id: string;
  readonly lesson_id: string;
  readonly lesson_title: string;
  readonly starts_at: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly currency: string;
  readonly billing_frequency: BillingFrequency;
  readonly version: number;
  readonly fee_amount_minor: number | null;
  readonly fee_unit: RateUnit;
  readonly fee_scope: FeeScope;
  readonly fee_duration_minutes: number;
  readonly amount_minor: number | null;
  readonly pricing_issue: string | null;
  readonly charge_id: string | null;
  readonly awaiting_reply?: boolean;
  readonly awaiting_student_reply?: boolean;
}

export interface Charge {
  readonly id: string;
  readonly participant_id: string;
  readonly lesson_id: string;
  readonly lesson_title: string;
  readonly starts_at: string;
  readonly amount_minor: number;
  readonly fee_amount_minor: number;
  readonly court_amount_minor: number;
  readonly received_minor: number;
  readonly waived_minor: number;
  readonly credited_minor: number;
  readonly balance_minor: number;
}

export interface Allocation {
  readonly charge_id: string;
  readonly amount_minor: number;
}

export interface Receipt {
  readonly id: string;
  readonly request_key: string;
  readonly amount_minor: number;
  readonly note: string;
  readonly created_at: string;
  readonly allocations: readonly Allocation[];
}

export interface Bill {
  readonly id: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly month: string;
  readonly billing_frequency: BillingFrequency;
  readonly currency: string;
  readonly version: number;
  readonly total_minor: number;
  readonly received_minor: number;
  readonly waived_minor: number;
  readonly credited_minor: number;
  readonly balance_minor: number;
  readonly charges: readonly Charge[];
  readonly receipts: readonly Receipt[];
  readonly applied_carryovers?: readonly AvailableCarryover[];
}

export interface BillingResponse {
  readonly month: string;
  readonly currency: string;
  readonly business_timezone: string;
  readonly bookings: readonly BillingBooking[];
  readonly bills: readonly Bill[];
  readonly carryovers?: readonly AvailableCarryover[];
}

export interface BookingBillingRequest {
  readonly version: number;
  readonly billing_frequency: BillingFrequency;
  readonly fee_amount_minor: number | null;
}

export interface SettlementRequest {
  readonly request_key: string;
  readonly version: number;
}

export interface ReceiptRequest extends SettlementRequest {
  readonly amount_minor: number;
  readonly note: string;
  readonly allocations?: readonly Allocation[];
}

export enum PaymentKind {
  Settlement = 'settlement',
  Receipt = 'receipt',
}

interface PaymentAttemptBase {
  readonly month: string;
  readonly billId: string;
}

export interface SettlementAttempt extends PaymentAttemptBase {
  readonly kind: PaymentKind.Settlement;
  readonly request: SettlementRequest;
}

export interface ReceiptAttempt extends PaymentAttemptBase {
  readonly kind: PaymentKind.Receipt;
  readonly request: ReceiptRequest;
}

export type PaymentAttempt = SettlementAttempt | ReceiptAttempt;
