import { describe, expect, it } from 'vitest';

import { BillingFrequency, FeeScope, RateUnit } from '../../../academy/data-access/catalog.models';
import {
  AttendanceParticipant,
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
} from '../../../attendance/data-access/attendance.models';
import {
  AssignmentStatus,
  ResourceAssignment,
  ResourceCost,
  ResourceKind,
} from '../../data-access/lesson-resource.models';
import { MonthlyPlanStatus } from '../../data-access/monthly-plan.models';
import { LessonResourceDraft } from './lesson-resource-draft';

function assignment(
  kind: ResourceKind,
  id: string,
  hourlyRate: number | null,
  status: AssignmentStatus = AssignmentStatus.Confirmed,
): ResourceAssignment {
  return {
    kind,
    resource_id: id,
    name: id,
    venue_name: null,
    status,
    rate_amount_minor: hourlyRate,
    rate_unit: RateUnit.Hour,
    rate_override: null,
    estimated_cost_minor: null,
    conflicts: [],
    is_active: true,
    venue_matches: true,
  };
}

function draft(
  count: number,
  extra: readonly ResourceAssignment[] = [],
  courtCapacity: number | null = 6,
  coachCapacity: number | null = 6,
): LessonResourceDraft {
  const costs: ResourceCost = { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 };
  return new LessonResourceDraft({
    lesson: {
      id: 'lesson',
      title: 'Adult group',
      starts_at: '2026-12-07T12:00:00Z',
      ends_at: '2026-12-07T14:00:00Z',
      venue_id: 'venue',
      venue_name: 'Venue',
      participant_count: count,
      plan_status: MonthlyPlanStatus.Confirmed,
      currency: 'SGD',
      business_timezone: 'Asia/Singapore',
    },
    version: 1,
    players_per_court: courtCapacity,
    players_per_coach: coachCapacity,
    players_per_court_override: null,
    players_per_coach_override: null,
    capacity: [],
    assignments: [
      ...['A', 'B', 'C'].map((id: string): ResourceAssignment => ({
        ...assignment(ResourceKind.Court, id, 2500),
        rate_override: { amount_minor: 4000, unit: RateUnit.Hour },
      })),
      assignment(ResourceKind.Coach, 'owner', null),
      assignment(ResourceKind.Coach, 'assistant A', 2500),
      assignment(ResourceKind.Coach, 'assistant B', 2500),
      ...extra,
    ],
    candidates: [],
    costs: { confirmed: costs, proposed: costs, total: costs },
    availability_note: '',
  });
}

function roster(trials: number): AttendanceParticipant[] {
  return Array.from({ length: 18 + trials }, (_, index: number): AttendanceParticipant => {
    const id: string = String(index);
    const trial: boolean = index >= 18;
    return {
      id,
      student_id: id,
      student_name: id,
      billing_frequency: BillingFrequency.AfterLesson,
      kind: trial ? ParticipationKind.Trial : ParticipationKind.Regular,
      participation_type_id: trial ? 'trial' : 'regular',
      participation_type_name: trial ? 'Trial' : 'Regular',
      attendance_status: AttendanceStatus.Unmarked,
      attendance_note: '',
      booking_status: BookingStatus.Booked,
      included: true,
      source_active: true,
      operational_added: trial,
      effective_included: true,
      fee_amount_minor: trial ? 5000 : 6500,
      fee_unit: RateUnit.Lesson,
      fee_scope: FeeScope.Student,
      fee_currency: 'SGD',
      fee_duration_minutes: 120,
      root_participant_id: id,
      previous_participant_id: null,
      moved_to_participant_id: null,
      moved_to_lesson_id: null,
    };
  });
}

describe('Capacity advice', (): void => {
  it('distinguishes filling the expansion from covering its estimated cost as trials join', (): void => {
    for (const [trials, places, additionalTrials] of [
      [1, 5, 2],
      [2, 4, 1],
      [3, 3, 0],
      [6, 0, 0],
    ]) {
      expect(draft(18 + trials).capacityAdvice(roster(trials))).toEqual({
        targetPlayers: 24,
        placesToFill: places,
        extraCostMinor: 13000,
        usesComparableRates: true,
        actions: [
          { kind: ResourceKind.Court, toArrange: 1, toConfirm: 0 },
          { kind: ResourceKind.Coach, toArrange: 1, toConfirm: 0 },
        ],
        trialCoverage: {
          feeMinor: 5000,
          remainingCostMinor: Math.max(0, 13000 - trials * 5000),
          additionalTrials,
        },
      });
    }
    expect(draft(18).capacityAdvice(null)).toBeNull();
  });

  it('quotes only needed proposals, treats zero as known and stops once both kinds are confirmed', (): void => {
    const court: ResourceAssignment = assignment(
      ResourceKind.Court,
      'extra',
      0,
      AssignmentStatus.Proposed,
    );
    const coach: ResourceAssignment = assignment(
      ResourceKind.Coach,
      'extra',
      3000,
      AssignmentStatus.Proposed,
    );
    expect(draft(19, [court, coach]).capacityAdvice(roster(1))).toMatchObject({
      extraCostMinor: 6000,
      usesComparableRates: false,
      trialCoverage: { additionalTrials: 1 },
      actions: [
        { kind: ResourceKind.Court, toConfirm: 1, toArrange: 0 },
        { kind: ResourceKind.Coach, toConfirm: 1, toArrange: 0 },
      ],
    });
    expect(
      draft(19, [court, { ...coach, rate_amount_minor: 0 }]).capacityAdvice(roster(1)),
    ).toMatchObject({ extraCostMinor: 0, trialCoverage: { additionalTrials: 0 } });
    expect(
      draft(19, [
        court,
        { ...court, resource_id: 'ambiguous', rate_amount_minor: 8000 },
        coach,
      ]).capacityAdvice(null)?.extraCostMinor,
    ).toBeNull();
    expect(
      draft(19, [court, { ...coach, rate_amount_minor: null }]).capacityAdvice(null)
        ?.extraCostMinor,
    ).toBeNull();
    expect(
      draft(
        19,
        [court, coach].map((item: ResourceAssignment): ResourceAssignment => ({
          ...item,
          status: AssignmentStatus.Confirmed,
        })),
      ).capacityAdvice(roster(1)),
    ).toBeNull();
  });

  it('uses the tighter capacity and never invents a target, cost or trial fee', (): void => {
    expect(draft(19, [], 6, 10).capacityAdvice(roster(1))).toMatchObject({
      targetPlayers: 24,
      placesToFill: 5,
      extraCostMinor: 8000,
      actions: [{ kind: ResourceKind.Court, toArrange: 1, toConfirm: 0 }],
    });
    expect(draft(19, [], 6, null).capacityAdvice(roster(1))).toMatchObject({
      targetPlayers: null,
      placesToFill: null,
      extraCostMinor: null,
      trialCoverage: null,
    });
    expect(draft(19).capacityAdvice(roster(2))?.trialCoverage).toBeNull();
    for (const replacement of [
      { root_participant_id: 'original' },
      { fee_amount_minor: 0 },
      { fee_amount_minor: 4000 },
      { kind: ParticipationKind.AdHoc },
      { fee_scope: FeeScope.Lesson },
    ]) {
      const students: AttendanceParticipant[] = roster(2);
      students[19] = { ...students[19], ...replacement };
      expect(draft(20).capacityAdvice(students)?.trialCoverage).toBeNull();
    }
  });

  it('keeps the capacity recommendation without counting a potentially waived absent trial fee', (): void => {
    const students: AttendanceParticipant[] = roster(1);
    students[18] = { ...students[18], attendance_status: AttendanceStatus.Absent };
    expect(draft(19).capacityAdvice(students)).toMatchObject({
      placesToFill: 5,
      extraCostMinor: 13000,
      actions: [
        { kind: ResourceKind.Court, toArrange: 1, toConfirm: 0 },
        { kind: ResourceKind.Coach, toArrange: 1, toConfirm: 0 },
      ],
      trialCoverage: null,
    });
  });
});
