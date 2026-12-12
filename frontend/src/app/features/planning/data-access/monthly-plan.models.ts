import { AvailableCarryover } from '../../reconciliation/data-access/reconciliation.models';
import { BillingFrequency, FeeScope, RateUnit } from '../../academy/data-access/catalog.models';

export enum MonthlyPlanStatus {
  Draft = 'draft',
  Confirmed = 'confirmed',
}

export enum PlanningErrorCode {
  StaleVersion = 'stale_version',
  Conflict = 'conflict',
}

export interface PlannedParticipant {
  readonly id: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly billing_frequency: BillingFrequency;
  readonly source_active: boolean;
  readonly included: boolean;
  readonly effective_included: boolean;
  readonly reply_confirmed: boolean;
  readonly is_regular_enrolment: boolean;
  readonly late_selection_editable?: boolean;
  readonly selection_editable?: boolean;
}

export interface PlannedLesson {
  readonly id: string;
  readonly title: string;
  readonly recurring_slot_id: string;
  readonly local_date: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly venue_name: string | null;
  readonly venue_id?: string | null;
  readonly class_type_name: string;
  readonly fee_amount_minor: number | null;
  readonly fee_unit: RateUnit;
  readonly fee_scope: FeeScope;
  readonly players_per_court: number | null;
  readonly players_per_coach: number | null;
  readonly source_active: boolean;
  readonly is_closed: boolean;
  readonly participant_count: number;
  readonly participants: readonly PlannedParticipant[];
  readonly closure_editable?: boolean;
  readonly court_ids?: readonly string[];
  readonly court_choices?: readonly {
    readonly id: string;
    readonly name: string;
    readonly is_active: boolean;
  }[];
}

export interface MonthlyPlan {
  readonly id: string;
  readonly month: string;
  readonly version: number;
  readonly status: MonthlyPlanStatus;
  readonly is_revision?: boolean;
  readonly business_timezone: string;
  readonly currency: string;
  readonly created_at: string;
  readonly updated_at: string;
  readonly lessons: readonly PlannedLesson[];
  readonly carried_lessons: readonly AvailableCarryover[];
}

export interface StudentSelection {
  readonly lesson_id: string;
  readonly student_id: string;
  readonly included: boolean;
}

export interface ClosureRequest {
  readonly version: number;
  readonly start_date: string;
  readonly end_date: string;
  readonly recurring_slot_id: string | null;
  readonly closed: boolean;
  readonly keep_assignments?: boolean;
}
