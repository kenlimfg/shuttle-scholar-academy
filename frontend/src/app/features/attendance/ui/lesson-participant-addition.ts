import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  input,
  InputSignal,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  untracked,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, forkJoin, Subscription } from 'rxjs';

import { CatalogApi } from '../../academy/data-access/catalog-api';
import {
  BillingFrequency,
  CatalogList,
  ParticipationTypeRecord,
  StudentInput,
  StudentRecord,
} from '../../academy/data-access/catalog.models';
import { parseAmountMinor } from '../../academy/ui/field-values';
import { UserRole } from '../../accounts/data-access/auth.models';
import { AuthService } from '../../accounts/data-access/auth.service';
import {
  MonthlyPlanStatus,
  PlanningErrorCode,
} from '../../planning/data-access/monthly-plan.models';
import { AttendanceApi } from '../data-access/attendance-api';
import {
  AttendanceParticipant,
  AttendanceRoster,
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
} from '../data-access/attendance.models';

interface AdditionLoad {
  readonly roster: AttendanceRoster;
  readonly students: CatalogList<StudentRecord>;
  readonly types: CatalogList<ParticipationTypeRecord>;
}

@Component({
  selector: 'app-lesson-participant-addition',
  templateUrl: './lesson-participant-addition.html',
  styleUrl: './lesson-participant-addition.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LessonParticipantAddition {
  readonly lessonId: InputSignal<string> = input.required<string>();
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  readonly savingChange: OutputEmitterRef<boolean> = output<boolean>();
  readonly rosterUpdated: OutputEmitterRef<AttendanceRoster> = output<AttendanceRoster>();
  private readonly api: AttendanceApi = inject(AttendanceApi);
  private readonly catalog: CatalogApi = inject(CatalogApi);
  private readonly auth: AuthService = inject(AuthService);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readSubscription: Subscription | null = null;
  protected readonly roster: WritableSignal<AttendanceRoster | null> = signal(null);
  protected readonly students: WritableSignal<readonly StudentRecord[]> = signal([]);
  protected readonly types: WritableSignal<readonly ParticipationTypeRecord[]> = signal([]);
  protected readonly studentId: WritableSignal<string> = signal('');
  protected readonly typeId: WritableSignal<string> = signal(ParticipationKind.AdHoc);
  protected readonly newStudent: WritableSignal<boolean> = signal(false);
  protected readonly name: WritableSignal<string> = signal('');
  protected readonly phone: WritableSignal<string> = signal('');
  protected readonly fee: WritableSignal<string> = signal('');
  protected readonly loading: WritableSignal<boolean> = signal(true);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly notice: WritableSignal<string | null> = signal(null);
  protected readonly createdStudentName: WritableSignal<string | null> = signal(null);
  protected readonly dirty: Signal<boolean> = computed(
    (): boolean =>
      this.studentId() !== '' ||
      this.name() !== '' ||
      this.phone() !== '' ||
      this.fee() !== '' ||
      this.typeId() !== ParticipationKind.AdHoc ||
      this.newStudent(),
  );
  protected readonly availableStudents: Signal<readonly StudentRecord[]> = computed(
    (): readonly StudentRecord[] => {
      const unavailable: Set<string> = new Set(
        this.roster()
          ?.participants.filter(
            (participant: AttendanceParticipant): boolean => !this.isUnusedExclusion(participant),
          )
          .map((participant: AttendanceParticipant): string => participant.student_id),
      );
      return this.students().filter(
        (student: StudentRecord): boolean => student.is_active && !unavailable.has(student.id),
      );
    },
  );
  protected readonly currentParticipants: Signal<readonly AttendanceParticipant[]> = computed(
    (): readonly AttendanceParticipant[] =>
      this.roster()?.participants.filter(
        (participant: AttendanceParticipant): boolean =>
          participant.effective_included && participant.booking_status === BookingStatus.Booked,
      ) ?? [],
  );
  protected readonly matchingStudents: Signal<readonly StudentRecord[]> = computed(
    (): readonly StudentRecord[] =>
      this.newStudent() && this.name().trim()
        ? this.students().filter(
            (student: StudentRecord): boolean =>
              student.name.trim().toLocaleLowerCase() === this.name().trim().toLocaleLowerCase(),
          )
        : [],
  );
  protected readonly validation: Signal<string | null> = computed((): string | null => {
    if (this.roster()?.lesson.plan_status !== MonthlyPlanStatus.Confirmed)
      return 'Confirm this month in Monthly Planning before adding students.';
    if (this.newStudent()) {
      if (!this.name().trim()) return 'Enter the new student’s name.';
    } else if (
      !this.availableStudents().some(
        (student: StudentRecord): boolean => student.id === this.studentId(),
      )
    )
      return 'Choose an active student who is not already booked for this lesson.';
    const type: ParticipationTypeRecord | undefined = this.selectedType();
    if (!type) return 'Choose a participation type.';
    try {
      const amount: number | null = parseAmountMinor(this.fee());
      if (type.kind === ParticipationKind.Trial && amount === null)
        return 'Enter an explicit trial fee. Zero is allowed.';
    } catch (error: unknown) {
      return error instanceof Error ? error.message : 'Check the fee.';
    }
    return null;
  });

  constructor() {
    effect((): void => {
      this.lessonId();
      untracked((): void => this.load());
    });
    effect((): void => this.pendingChangesChange.emit(this.dirty() || this.saving()));
    effect((): void => this.savingChange.emit(this.saving()));
  }

  protected load(): void {
    if (!this.owner() || this.saving()) return;
    this.readSubscription?.unsubscribe();
    this.loading.set(true);
    this.error.set(null);
    this.readSubscription = forkJoin({
      roster: this.api.get(this.lessonId()),
      students: this.catalog.students.list(false),
      types: this.catalog.participationTypes.list(false),
    })
      .pipe(
        finalize((): void => this.loading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (response: AdditionLoad): void => {
          const recoveringBooking: boolean = this.stale() && !this.newStudent();
          this.roster.set(response.roster);
          this.students.set(response.students.items);
          this.types.set(
            response.types.items.filter(
              (type: ParticipationTypeRecord): boolean =>
                type.is_active && type.kind !== ParticipationKind.Regular,
            ),
          );
          this.stale.set(false);
          if (recoveringBooking) {
            const booked: AttendanceParticipant | undefined = this.currentParticipants().find(
              (participant: AttendanceParticipant): boolean =>
                participant.student_id === this.studentId(),
            );
            if (booked) {
              this.completeAddition(
                response.roster,
                `The latest roster shows ${booked.student_name} is already booked. No further addition is needed.`,
              );
            }
          }
        },
        error: (error: unknown): void =>
          this.error.set(
            this.errorMessage(
              error,
              'Unable to load this lesson’s participants. Retry to continue.',
            ),
          ),
      });
  }

  protected setNewStudent(value: boolean): void {
    if (this.saving() || this.loading()) return;
    this.newStudent.set(value);
    this.error.set(null);
  }

  protected changeValue(target: WritableSignal<string>, event: Event): void {
    if (this.saving() || this.loading()) return;
    target.set((event.target as HTMLInputElement | HTMLSelectElement).value);
  }

  protected save(): void {
    if (!this.owner() || this.saving() || this.loading() || this.stale() || this.validation())
      return;
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    if (!this.newStudent()) {
      this.addParticipant();
      return;
    }
    const input: StudentInput = {
      name: this.name().trim(),
      phone: this.phone().trim() || null,
      email: null,
      guardian_name: null,
      guardian_phone: null,
      guardian_email: null,
      age_group: null,
      level: null,
      notes: '',
      billing_frequency: BillingFrequency.AfterLesson,
      recurring_slot_ids: [],
      is_active: true,
    };
    this.catalog.students
      .create(input)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (student: StudentRecord): void => {
          this.students.update((students: readonly StudentRecord[]): readonly StudentRecord[] => [
            ...students,
            student,
          ]);
          this.studentId.set(student.id);
          this.createdStudentName.set(student.name);
          this.newStudent.set(false);
          this.name.set('');
          this.phone.set('');
          this.addParticipant();
        },
        error: (error: unknown): void => {
          this.saving.set(false);
          const uncertain: boolean =
            error instanceof HttpErrorResponse && (error.status === 0 || error.status >= 500);
          if (uncertain) {
            this.stale.set(true);
            this.studentId.set('');
            this.newStudent.set(false);
            this.error.set(
              'The registration response was not received. Reload the student list and look for ' +
                this.name().trim() +
                ' before registering again. The lesson addition has not been attempted.',
            );
          } else
            this.error.set(
              this.errorMessage(
                error,
                'Unable to register this student. Your entry is kept. Check the details and try again.',
              ),
            );
        },
      });
  }

  private addParticipant(): void {
    const roster: AttendanceRoster | null = this.roster();
    const type: ParticipationTypeRecord | undefined = this.selectedType();
    if (
      !roster ||
      !type ||
      (type.kind !== ParticipationKind.AdHoc && type.kind !== ParticipationKind.Trial)
    ) {
      this.saving.set(false);
      return;
    }
    this.api
      .add(this.lessonId(), {
        version: roster.version,
        student_id: this.studentId(),
        kind: type.kind,
        participation_type_id: type.id,
        fee_amount_minor: parseAmountMinor(this.fee()),
      })
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (updated: AttendanceRoster): void => {
          this.roster.set(updated);
          this.completeAddition(
            updated,
            'Student added to this lesson only. Review court and coach capacity if needed. Billing and payments are unchanged.',
          );
        },
        error: (error: unknown): void => {
          const body: unknown = error instanceof HttpErrorResponse ? error.error : null;
          const changed: boolean =
            error instanceof HttpErrorResponse &&
            error.status === 409 &&
            typeof body === 'object' &&
            body !== null &&
            'code' in body &&
            body.code === PlanningErrorCode.StaleVersion;
          const uncertain: boolean =
            error instanceof HttpErrorResponse && (error.status === 0 || error.status >= 500);
          this.stale.set(changed || uncertain);
          this.error.set(
            changed
              ? 'This lesson changed elsewhere. Your entry is kept. Reload the latest roster, review it, then save again.'
              : this.errorMessage(
                  error,
                  'The lesson addition could not be confirmed. Your entry is kept. Reload the roster before retrying.',
                ),
          );
        },
      });
  }

  private completeAddition(roster: AttendanceRoster, notice: string): void {
    this.studentId.set('');
    this.typeId.set(ParticipationKind.AdHoc);
    this.fee.set('');
    this.name.set('');
    this.phone.set('');
    this.createdStudentName.set(null);
    this.notice.set(notice);
    this.rosterUpdated.emit(roster);
  }

  private selectedType(): ParticipationTypeRecord | undefined {
    return this.types().find((type: ParticipationTypeRecord): boolean => type.id === this.typeId());
  }

  private owner(): boolean {
    return this.auth.session()?.user.role === UserRole.Owner;
  }

  private errorMessage(error: unknown, fallback: string): string {
    const body: unknown = error instanceof HttpErrorResponse ? error.error : null;
    return typeof body === 'object' &&
      body !== null &&
      'detail' in body &&
      typeof body.detail === 'string'
      ? body.detail
      : fallback;
  }

  private isUnusedExclusion(participant: AttendanceParticipant): boolean {
    return (
      !participant.included &&
      participant.source_active &&
      !participant.operational_added &&
      participant.booking_status === BookingStatus.Booked &&
      participant.attendance_status === AttendanceStatus.Unmarked &&
      participant.attendance_note === '' &&
      participant.root_participant_id === participant.id &&
      participant.previous_participant_id === null &&
      participant.moved_to_participant_id === null
    );
  }
}
