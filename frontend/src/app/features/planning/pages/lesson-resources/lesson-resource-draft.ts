import { FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import {
  amountInput,
  optionalPositiveInteger,
  parseAmountMinor,
} from '../../../academy/ui/field-values';
import {
  AttendanceParticipant,
  AttendanceStatus,
  ParticipationKind,
} from '../../../attendance/data-access/attendance.models';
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

interface CapacityAction {
  readonly kind: ResourceKind;
  readonly toArrange: number;
  readonly toConfirm: number;
}

interface TrialCoverage {
  readonly feeMinor: number;
  readonly remainingCostMinor: number;
  readonly additionalTrials: number;
}

export interface CapacityAdvice {
  readonly targetPlayers: number | null;
  readonly placesToFill: number | null;
  readonly extraCostMinor: number | null;
  readonly usesComparableRates: boolean;
  readonly actions: readonly CapacityAction[];
  readonly trialCoverage: TrialCoverage | null;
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

  capacityAdvice(participants: readonly AttendanceParticipant[] | null): CapacityAdvice | null {
    const capacities: ResourceCapacity[] = [
      this.capacity(ResourceKind.Court),
      this.capacity(ResourceKind.Coach),
    ];
    const actions: CapacityAction[] = [];
    let extraCostMinor: number | null = 0;
    let usesComparableRates: boolean = false;
    for (const capacity of capacities) {
      if (capacity.shortfall === null) {
        extraCostMinor = null;
        continue;
      }
      if (capacity.shortfall === 0) continue;
      const proposals: readonly AssignmentDraft[] = this.assignments.filter(
        (row: AssignmentDraft): boolean =>
          row.resource.kind === capacity.kind &&
          row.status === AssignmentStatus.Proposed &&
          row.resource.is_active &&
          row.resource.venue_matches,
      );
      const toConfirm: number = Math.min(proposals.length, capacity.shortfall);
      const toArrange: number = capacity.shortfall - toConfirm;
      const action: CapacityAction = { kind: capacity.kind, toConfirm, toArrange };
      actions.push(action);
      if (toArrange > 0) usesComparableRates = true;
      if (extraCostMinor !== null) {
        const cost: number | null = this.shortfallCost(action, proposals);
        extraCostMinor = cost === null ? null : extraCostMinor + cost;
      }
    }
    if (!actions.length) return null;
    if (!Number.isSafeInteger(extraCostMinor)) extraCostMinor = null;
    const targetPlayers: number | null = this.lessonCapacity(capacities, true);
    const confirmedPlaces: number | null = this.lessonCapacity(capacities, false);
    return {
      actions,
      targetPlayers,
      placesToFill:
        targetPlayers === null ? null : targetPlayers - this.saved.lesson.participant_count,
      extraCostMinor,
      usesComparableRates: extraCostMinor !== null && usesComparableRates,
      trialCoverage: this.trialCoverage(participants, confirmedPlaces, extraCostMinor),
    };
  }

  private lessonCapacity(
    capacities: readonly ResourceCapacity[],
    afterExpansion: boolean,
  ): number | null {
    let places: number = Infinity;
    for (const capacity of capacities) {
      if (capacity.required === null || capacity.players_per_resource === null) return null;
      const units: number = afterExpansion
        ? Math.max(capacity.required, capacity.confirmed)
        : capacity.confirmed;
      places = Math.min(places, units * capacity.players_per_resource);
    }
    return Number.isSafeInteger(places) ? places : null;
  }

  private shortfallCost(
    action: CapacityAction,
    proposals: readonly AssignmentDraft[],
  ): number | null {
    try {
      const proposedCosts: (number | null)[] = proposals.map(
        (row: AssignmentDraft): number | null => this.assignmentCost(row),
      );
      // If more alternatives were proposed than needed, don't silently choose the cheapest or first.
      if (proposals.length > action.toConfirm && new Set(proposedCosts).size > 1) return null;
      let estimate: number = 0;
      for (const cost of proposedCosts.slice(0, action.toConfirm)) {
        if (cost === null) return null;
        estimate += cost;
      }
      if (!action.toArrange) return estimate;
      const comparableCosts: Set<number> = new Set();
      for (const row of this.assignments) {
        if (row.resource.kind !== action.kind || row.status !== AssignmentStatus.Confirmed)
          continue;
        const cost: number | null = this.assignmentCost(row);
        if (cost !== null) comparableCosts.add(cost);
      }
      if (comparableCosts.size !== 1) return null;
      const [cost] = comparableCosts;
      return estimate + action.toArrange * cost;
    } catch {
      // A rate being edited can be invalid; capacity guidance is still useful without a quote.
      return null;
    }
  }

  private trialCoverage(
    participants: readonly AttendanceParticipant[] | null,
    confirmedPlaces: number | null,
    extraCostMinor: number | null,
  ): TrialCoverage | null {
    if (participants === null || confirmedPlaces === null || extraCostMinor === null) return null;
    const booked: readonly AttendanceParticipant[] = participants.filter(
      (row: AttendanceParticipant): boolean => row.effective_included,
    );
    if (booked.length !== this.saved.lesson.participant_count) return null;
    const trials: readonly AttendanceParticipant[] = booked.filter(
      (row: AttendanceParticipant): boolean => row.kind === ParticipationKind.Trial,
    );
    // Only attribute the excess to trials when the other bookings exactly fill confirmed capacity.
    if (booked.length - trials.length !== confirmedPlaces || trials.length === 0) return null;
    const feeMinor: number | null = trials[0].fee_amount_minor;
    if (feeMinor === null || !Number.isSafeInteger(feeMinor) || feeMinor <= 0) return null;
    const sameFee: boolean = trials.every(
      (row: AttendanceParticipant): boolean =>
        row.attendance_status !== AttendanceStatus.Absent &&
        row.root_participant_id === row.id &&
        row.operational_added &&
        row.fee_scope === FeeScope.Student &&
        row.fee_unit === RateUnit.Lesson &&
        row.fee_currency === this.saved.lesson.currency &&
        row.fee_amount_minor === feeMinor,
    );
    if (!sameFee) return null;
    const fee: bigint = BigInt(feeMinor);
    const gap: bigint = BigInt(extraCostMinor) - fee * BigInt(trials.length);
    const remaining: bigint = gap > 0n ? gap : 0n;
    return {
      feeMinor,
      remainingCostMinor: Number(remaining),
      additionalTrials: Number((remaining + fee - 1n) / fee),
    };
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
