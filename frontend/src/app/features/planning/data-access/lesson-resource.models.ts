import { RateUnit } from '../../academy/data-access/catalog.models';
import { MonthlyPlanStatus } from './monthly-plan.models';

export enum ResourceKind {
  Court = 'court',
  Coach = 'coach',
}

export enum AssignmentStatus {
  Proposed = 'proposed',
  Confirmed = 'confirmed',
}

export interface ResourceLesson {
  readonly id: string;
  readonly title: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly venue_id: string | null;
  readonly venue_name: string | null;
  readonly participant_count: number;
  readonly plan_status: MonthlyPlanStatus;
  readonly currency: string;
  readonly business_timezone: string;
}

export interface ResourceLessonList {
  readonly items: readonly ResourceLesson[];
}

export interface ResourceConflict {
  readonly lesson_id: string;
  readonly title: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly status: AssignmentStatus;
}

export interface ResourceRate {
  readonly amount_minor: number | null;
  readonly unit: RateUnit;
}

export interface ResourceAssignmentInput {
  readonly kind: ResourceKind;
  readonly resource_id: string;
  readonly status: AssignmentStatus;
  readonly rate_override: ResourceRate | null;
}

export interface ResourceAssignment extends ResourceAssignmentInput {
  readonly name: string;
  readonly venue_name: string | null;
  readonly rate_amount_minor: number | null;
  readonly rate_unit: RateUnit;
  readonly estimated_cost_minor: number | null;
  readonly conflicts: readonly ResourceConflict[];
  readonly is_active: boolean;
  readonly venue_matches: boolean;
}

export interface ResourceCandidate {
  readonly kind: ResourceKind;
  readonly resource_id: string;
  readonly name: string;
  readonly venue_id: string | null;
  readonly venue_name: string | null;
  readonly rate_amount_minor: number | null;
  readonly rate_unit: RateUnit;
  readonly conflicts: readonly ResourceConflict[];
  readonly suggested: boolean;
}

export interface ResourceCapacity {
  readonly kind: ResourceKind;
  readonly players_per_resource: number | null;
  readonly required: number | null;
  readonly confirmed: number;
  readonly proposed: number;
  readonly shortfall: number | null;
  readonly planned_shortfall: number | null;
}

export interface ResourceCost {
  readonly known_amount_minor: number;
  readonly unknown_count: number;
  readonly total_amount_minor: number | null;
}

export interface ResourceCosts {
  readonly confirmed: ResourceCost;
  readonly proposed: ResourceCost;
  readonly total: ResourceCost;
}

export interface LessonResources {
  readonly lesson: ResourceLesson;
  readonly version: number;
  readonly players_per_court: number | null;
  readonly players_per_coach: number | null;
  readonly players_per_court_override: number | null;
  readonly players_per_coach_override: number | null;
  readonly capacity: readonly ResourceCapacity[];
  readonly assignments: readonly ResourceAssignment[];
  readonly candidates: readonly ResourceCandidate[];
  readonly costs: ResourceCosts;
  readonly availability_note: string;
}

export interface LessonResourcesInput {
  readonly version: number;
  readonly players_per_court_override: number | null;
  readonly players_per_coach_override: number | null;
  readonly assignments: readonly ResourceAssignmentInput[];
}

export interface LessonResourceVersion {
  readonly lesson_id: string;
  readonly version: number;
}

export interface CourtCopyDate extends LessonResourceVersion {
  readonly local_date: string;
  readonly court_names: readonly string[];
}

export interface ConfirmedResourcesEditor {
  readonly resources: LessonResources;
  readonly other_dates: readonly CourtCopyDate[];
  readonly preferred_coach_ids: readonly string[];
}

export interface ConfirmedResourcesInput {
  readonly version: number;
  readonly kind: ResourceKind;
  readonly resource_ids: readonly string[];
  readonly new_court_numbers?: readonly number[];
  readonly other_dates: readonly LessonResourceVersion[];
}
