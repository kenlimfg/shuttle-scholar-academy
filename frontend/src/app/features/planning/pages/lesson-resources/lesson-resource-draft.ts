import { RateUnit } from '../../../academy/data-access/catalog.models';
import {
  amountInput,
  optionalPositiveInteger,
  parseAmountMinor,
} from '../../../academy/ui/field-values';
import {
  AssignmentStatus,
  LessonResources,
  LessonResourcesInput,
  ResourceAssignment,
  ResourceAssignmentInput,
  ResourceCandidate,
  ResourceCapacity,
  ResourceCost,
  ResourceCosts,
  ResourceKind,
} from '../../data-access/lesson-resource.models';

export interface AssignmentDraft {
  readonly resource: ResourceAssignment;
  readonly status: AssignmentStatus;
  readonly overrideRate: boolean;
  readonly rate: string;
  readonly unit: RateUnit;
}

export class LessonResourceDraft {
  readonly courtCapacity: string;
  readonly coachCapacity: string;
  readonly assignments: readonly AssignmentDraft[];

  constructor(
    readonly saved: LessonResources,
    courtCapacity: string = saved.players_per_court_override?.toString() ?? '',
    coachCapacity: string = saved.players_per_coach_override?.toString() ?? '',
    assignments: readonly AssignmentDraft[] = saved.assignments.map(
      (resource: ResourceAssignment): AssignmentDraft => ({
        resource,
        status: resource.status,
        overrideRate: resource.rate_override !== null,
        rate: amountInput(
          resource.rate_override ? resource.rate_override.amount_minor : resource.rate_amount_minor,
        ),
        unit: resource.rate_override?.unit ?? resource.rate_unit,
      }),
    ),
  ) {
    this.courtCapacity = courtCapacity;
    this.coachCapacity = coachCapacity;
    this.assignments = assignments;
  }

  withCapacity(kind: ResourceKind, value: string): LessonResourceDraft {
    return new LessonResourceDraft(
      this.saved,
      kind === ResourceKind.Court ? value : this.courtCapacity,
      kind === ResourceKind.Coach ? value : this.coachCapacity,
      this.assignments,
    );
  }

  withAssignment(
    kind: ResourceKind,
    resourceId: string,
    changes: Partial<AssignmentDraft>,
  ): LessonResourceDraft {
    return this.withAssignments(
      this.assignments.map((assignment: AssignmentDraft): AssignmentDraft =>
        assignment.resource.kind === kind && assignment.resource.resource_id === resourceId
          ? { ...assignment, ...changes }
          : assignment,
      ),
    );
  }

  remove(kind: ResourceKind, resourceId: string): LessonResourceDraft {
    return this.withAssignments(
      this.assignments.filter(
        (assignment: AssignmentDraft): boolean =>
          assignment.resource.kind !== kind || assignment.resource.resource_id !== resourceId,
      ),
    );
  }

  propose(candidate: ResourceCandidate): LessonResourceDraft {
    const savedAssignment: ResourceAssignment | undefined = this.saved.assignments.find(
      (resource: ResourceAssignment): boolean =>
        resource.kind === candidate.kind && resource.resource_id === candidate.resource_id,
    );
    const resource: ResourceAssignment = savedAssignment ?? {
      ...candidate,
      status: AssignmentStatus.Proposed,
      rate_override: null,
      estimated_cost_minor: null,
      is_active: true,
      venue_matches: true,
    };
    return this.withAssignments([
      ...this.assignments,
      {
        resource,
        status: AssignmentStatus.Proposed,
        overrideRate: resource.rate_override !== null,
        rate: amountInput(
          resource.rate_override ? resource.rate_override.amount_minor : resource.rate_amount_minor,
        ),
        unit: resource.rate_override?.unit ?? resource.rate_unit,
      },
    ]);
  }

  candidates(kind: ResourceKind): readonly ResourceCandidate[] {
    const removedAssignments: ResourceCandidate[] = this.saved.assignments
      .filter(
        (resource: ResourceAssignment): boolean => resource.is_active && resource.venue_matches,
      )
      .map((resource: ResourceAssignment): ResourceCandidate => ({
        ...resource,
        venue_id: null,
        suggested: false,
      }));
    return [...this.saved.candidates, ...removedAssignments].filter(
      (candidate: ResourceCandidate): boolean =>
        candidate.kind === kind &&
        !this.assignments.some(
          (assignment: AssignmentDraft): boolean =>
            assignment.resource.kind === candidate.kind &&
            assignment.resource.resource_id === candidate.resource_id,
        ),
    );
  }

  input(): LessonResourcesInput {
    return {
      version: this.saved.version,
      players_per_court_override: optionalPositiveInteger(this.courtCapacity),
      players_per_coach_override: optionalPositiveInteger(this.coachCapacity),
      assignments: this.assignments.map((assignment: AssignmentDraft): ResourceAssignmentInput => ({
        kind: assignment.resource.kind,
        resource_id: assignment.resource.resource_id,
        status: assignment.status,
        rate_override: assignment.overrideRate
          ? { amount_minor: parseAmountMinor(assignment.rate), unit: assignment.unit }
          : null,
      })),
    };
  }

  hasChanges(): boolean {
    try {
      const savedInput: LessonResourcesInput = {
        version: this.saved.version,
        players_per_court_override: this.saved.players_per_court_override,
        players_per_coach_override: this.saved.players_per_coach_override,
        assignments: this.saved.assignments.map(
          (assignment: ResourceAssignment): ResourceAssignmentInput => ({
            kind: assignment.kind,
            resource_id: assignment.resource_id,
            status: assignment.status,
            rate_override: assignment.rate_override,
          }),
        ),
      };
      return JSON.stringify(this.input()) !== JSON.stringify(savedInput);
    } catch {
      return true;
    }
  }

  validationError(): string | null {
    try {
      this.input();
      this.costs();
      return null;
    } catch (error: unknown) {
      return error instanceof Error ? error.message : 'Check the capacities and rates.';
    }
  }

  capacity(kind: ResourceKind): ResourceCapacity {
    const override: string = kind === ResourceKind.Court ? this.courtCapacity : this.coachCapacity;
    const base: number | null =
      kind === ResourceKind.Court ? this.saved.players_per_court : this.saved.players_per_coach;
    let effective: number | null;
    try {
      effective = optionalPositiveInteger(override) ?? base;
    } catch {
      effective = null;
    }
    const required: number | null =
      effective === null ? null : Math.ceil(this.saved.lesson.participant_count / effective);
    const assignments: readonly AssignmentDraft[] = this.assignments.filter(
      (assignment: AssignmentDraft): boolean => assignment.resource.kind === kind,
    );
    const confirmed: number = assignments.filter(
      (assignment: AssignmentDraft): boolean => assignment.status === AssignmentStatus.Confirmed,
    ).length;
    const proposed: number = assignments.length - confirmed;
    return {
      kind,
      players_per_resource: effective,
      required,
      confirmed,
      proposed,
      shortfall: required === null ? null : Math.max(0, required - confirmed),
      planned_shortfall: required === null ? null : Math.max(0, required - confirmed - proposed),
    };
  }

  assignmentCost(assignment: AssignmentDraft): number | null {
    const rate: number | null = assignment.overrideRate
      ? parseAmountMinor(assignment.rate)
      : assignment.resource.rate_amount_minor;
    if (rate === null) return null;
    const duration: number =
      new Date(this.saved.lesson.ends_at).getTime() -
      new Date(this.saved.lesson.starts_at).getTime();
    // Integer arithmetic preserves cent rounding when the intermediate product exceeds Number's safe range.
    const hourlyCost: bigint = (BigInt(rate) * BigInt(duration) + 1_800_000n) / 3_600_000n;
    const cost: number = assignment.unit === RateUnit.Hour ? Number(hourlyCost) : rate;
    if (!Number.isSafeInteger(cost))
      throw new Error('This estimated cost is too large. Reduce the rate.');
    return cost;
  }

  costs(): ResourceCosts {
    return {
      confirmed: this.cost(
        this.assignments.filter(
          (assignment: AssignmentDraft): boolean =>
            assignment.status === AssignmentStatus.Confirmed,
        ),
      ),
      proposed: this.cost(
        this.assignments.filter(
          (assignment: AssignmentDraft): boolean => assignment.status === AssignmentStatus.Proposed,
        ),
      ),
      total: this.cost(this.assignments),
    };
  }

  private cost(assignments: readonly AssignmentDraft[]): ResourceCost {
    let known: number = 0;
    let unknown: number = 0;
    assignments.forEach((assignment: AssignmentDraft): void => {
      const cost: number | null = this.assignmentCost(assignment);
      if (cost === null) unknown += 1;
      else known += cost;
    });
    if (!Number.isSafeInteger(known))
      throw new Error('This estimated cost is too large. Reduce the rates.');
    return {
      known_amount_minor: known,
      unknown_count: unknown,
      total_amount_minor: unknown > 0 ? null : known,
    };
  }

  private withAssignments(assignments: readonly AssignmentDraft[]): LessonResourceDraft {
    return new LessonResourceDraft(this.saved, this.courtCapacity, this.coachCapacity, assignments);
  }
}
