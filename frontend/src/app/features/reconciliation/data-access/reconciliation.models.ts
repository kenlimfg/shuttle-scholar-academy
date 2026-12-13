export enum EntitlementStatus {
  Available = 'available',
  Makeup = 'makeup',
  CreditApplied = 'credit_applied',
  CancelledUnpaid = 'cancelled_unpaid',
  Reversed = 'reversed',
}

export enum ReconciliationEventAction {
  ApprovedPaid = 'approved_paid',
  CancelledUnpaid = 'cancelled_unpaid',
  Makeup = 'makeup',
  CreditApplied = 'credit_applied',
  Reversed = 'reversed',
}

export interface ReconciliationCandidate {
  readonly participant_id: string;
  readonly lesson_id: string;
  readonly lesson_title: string;
  readonly starts_at: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly charge_id: string;
  readonly amount_minor: number;
  readonly received_minor: number;
  readonly bill_version: number;
  readonly currency: string;
  readonly version: number;
}

export interface ReconciliationEvent {
  readonly id: string;
  readonly action: ReconciliationEventAction;
  readonly note: string;
  readonly created_at: string;
}

export interface Entitlement {
  readonly id: string;
  readonly participant_id: string;
  readonly charge_id: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly lesson_id: string;
  readonly lesson_title: string;
  readonly starts_at: string;
  readonly currency: string;
  readonly amount_minor: number;
  readonly waived_minor: number;
  readonly status: EntitlementStatus;
  readonly version: number;
  readonly replacement_participant_id: string | null;
  readonly target_bill_id: string | null;
  readonly events: readonly ReconciliationEvent[];
}

export interface ReconciliationResponse {
  readonly month: string;
  readonly business_timezone: string;
  readonly candidates: readonly ReconciliationCandidate[];
  readonly entitlements: readonly Entitlement[];
}

export interface AvailableCarryover {
  readonly apply_on_prepare?: boolean;
  readonly id: string;
  readonly version: number;
  readonly student_id: string;
  readonly student_name: string;
  readonly lesson_title: string;
  readonly source_month: string;
  readonly original_bill_month?: string;
  readonly starts_at: string;
  readonly amount_minor: number;
  readonly currency: string;
}

export interface ReconciliationInput {
  readonly version: number;
  readonly note: string;
}

export interface ApprovalInput extends ReconciliationInput {
  readonly bill_version: number;
}

export interface MakeupInput extends ReconciliationInput {
  readonly target_lesson_id: string;
  readonly target_version: number;
}

export interface CreditInput extends ReconciliationInput {
  readonly target_bill_id: string;
  readonly bill_version: number;
}
