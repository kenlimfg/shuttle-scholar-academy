import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  DestroyRef,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { forkJoin } from 'rxjs';
import { CatalogApi } from '../../data-access/catalog-api';
import {
  CatalogList,
  ClassTypeRecord,
  CoachRecord,
  RecurringSlotInput,
  RecurringSlotRecord,
  StudentRecord,
  studentInput,
  VenueRecord,
  Weekday,
} from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import { optionalText } from '../../ui/field-values';
import { WorkspaceNavigation, WorkspaceView } from '../../../../workspace-navigation';

interface SlotControls {
  readonly name: FormControl<string>;
  readonly class_type_id: FormControl<string>;
  readonly venue_id: FormControl<string>;
  readonly weekday: FormControl<string>;
  readonly start_time: FormControl<string>;
  readonly duration_minutes: FormControl<number | null>;
  readonly notes: FormControl<string>;
}
interface SlotReferences {
  readonly coaches: CatalogList<CoachRecord>;
  readonly classTypes: CatalogList<ClassTypeRecord>;
  readonly venues: CatalogList<VenueRecord>;
  readonly students: CatalogList<StudentRecord>;
}
interface WeekdayOption {
  readonly value: Weekday;
  readonly label: string;
}

@Component({
  selector: 'app-regular-classes',
  imports: [ReactiveFormsModule],
  templateUrl: './regular-classes.html',
  styleUrl: '../../ui/catalog.css',
  styles: `
    .usual-students {
      margin: 0.75rem 0;
      border-block: 1px solid var(--border);
    }
    .usual-students summary {
      color: var(--green);
      cursor: pointer;
      padding: 0.75rem 0;
      font-weight: 650;
    }
    .usual-student {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin-block: 0.5rem;
    }
    .usual-students form {
      margin-block: 1rem;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RegularClasses {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  protected readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  protected readonly workspaceView: typeof WorkspaceView = WorkspaceView;
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly classTypes: WritableSignal<readonly ClassTypeRecord[]> = signal([]);
  protected readonly venues: WritableSignal<readonly VenueRecord[]> = signal([]);
  protected readonly coaches: WritableSignal<readonly CoachRecord[]> = signal([]);
  protected readonly usualCoachIds: WritableSignal<ReadonlySet<string>> = signal(new Set<string>());
  protected readonly students: WritableSignal<readonly StudentRecord[]> = signal([]);
  protected readonly membershipSaving: WritableSignal<boolean> = signal(false);
  protected readonly membershipMessage: WritableSignal<string> = signal('');
  protected readonly referencesReady: WritableSignal<boolean> = signal(false);
  protected readonly hasActiveType: Signal<boolean> = computed((): boolean =>
    this.classTypes().some((type: ClassTypeRecord): boolean => type.is_active),
  );
  protected readonly referencesError: WritableSignal<boolean> = signal(false);
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly weekdays: readonly WeekdayOption[] = [
    { value: Weekday.Monday, label: 'Monday' },
    { value: Weekday.Tuesday, label: 'Tuesday' },
    { value: Weekday.Wednesday, label: 'Wednesday' },
    { value: Weekday.Thursday, label: 'Thursday' },
    { value: Weekday.Friday, label: 'Friday' },
    { value: Weekday.Saturday, label: 'Saturday' },
    { value: Weekday.Sunday, label: 'Sunday' },
  ];
  protected readonly form: FormGroup<SlotControls> = new FormGroup<SlotControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    class_type_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    venue_id: new FormControl('', { nonNullable: true }),
    weekday: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    start_time: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/^([01]\d|2[0-3]):[0-5]\d$/)],
    }),
    duration_minutes: new FormControl<number | null>(null, {
      validators: [Validators.required, Validators.min(1), Validators.max(1440)],
    }),
    notes: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(2000)] }),
  });
  protected readonly editor: CatalogEditor<RecurringSlotRecord, RecurringSlotInput> =
    new CatalogEditor(
      this.api.slots,
      this.destroyRef,
      (record: RecurringSlotRecord | null): void => this.populateForm(record),
      (record: RecurringSlotRecord): RecurringSlotInput => this.recordInput(record),
    );

  constructor() {
    effect((): void =>
      this.pendingChangesChange.emit(
        this.membershipSaving() || this.editor.open() || this.editor.saving(),
      ),
    );
    this.editor.load();
    this.loadReferences();
  }

  protected loadReferences(): void {
    this.referencesReady.set(false);
    this.referencesError.set(false);
    forkJoin({
      classTypes: this.api.classTypes.list(true),
      venues: this.api.venues.list(true),
      students: this.api.students.list(false),
      coaches: this.api.coaches.list(true),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (references: SlotReferences): void => {
          this.classTypes.set(references.classTypes.items);
          this.venues.set(references.venues.items);
          this.students.set(references.students.items);
          this.coaches.set(references.coaches.items);
          this.referencesReady.set(true);
        },
        error: (): void => this.referencesError.set(true),
      });
  }

  protected usualStudents(slotId: string, enrolled: boolean): readonly StudentRecord[] {
    return this.students().filter(
      (student: StudentRecord): boolean => student.recurring_slot_ids.includes(slotId) === enrolled,
    );
  }

  protected changeMembership(slot: RecurringSlotRecord, studentId: string, add: boolean): void {
    const student: StudentRecord | undefined = this.students().find(
      (item: StudentRecord): boolean => item.id === studentId,
    );
    if (
      !student ||
      this.membershipSaving() ||
      !slot.is_active ||
      student.recurring_slot_ids.includes(slot.id) === add
    )
      return;
    const slots: readonly string[] = add
      ? [...student.recurring_slot_ids, slot.id]
      : student.recurring_slot_ids.filter((id: string): boolean => id !== slot.id);
    this.membershipSaving.set(true);
    this.membershipMessage.set('');
    this.api.students
      .update(student.id, { ...studentInput(student), recurring_slot_ids: slots }, student.version)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (updated: StudentRecord): void => {
          this.students.update((students: readonly StudentRecord[]): readonly StudentRecord[] =>
            students.map((item: StudentRecord): StudentRecord =>
              item.id === updated.id ? updated : item,
            ),
          );
          this.membershipSaving.set(false);
          this.membershipMessage.set(
            `${student.name} ${add ? 'added to' : 'removed from'} ${slot.name}. Existing lessons are unchanged.`,
          );
        },
        error: (): void => {
          this.membershipSaving.set(false);
          this.membershipMessage.set(
            'The change could not be saved. Check the refreshed class list and try again.',
          );
          this.loadReferences();
        },
      });
  }

  protected weekdayLabel(day: Weekday): string {
    return (
      this.weekdays.find((option: WeekdayOption): boolean => option.value === day)?.label ?? ''
    );
  }

  protected teachingCoachNames(slot: RecurringSlotRecord): string {
    return this.coaches()
      .filter((coach: CoachRecord): boolean => slot.usual_coach_ids?.includes(coach.id) ?? false)
      .map((coach: CoachRecord): string => coach.name)
      .join(', ');
  }

  protected toggleCoach(id: string, checked: boolean): void {
    const ids: Set<string> = new Set(this.usualCoachIds());
    if (checked) ids.add(id);
    else ids.delete(id);
    this.usualCoachIds.set(ids);
  }
  protected classTypeName(id: string): string {
    return (
      this.classTypes().find((type: ClassTypeRecord): boolean => type.id === id)?.name ??
      'Class type unavailable'
    );
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    const values: ReturnType<FormGroup<SlotControls>['getRawValue']> = this.form.getRawValue();
    const weekday: WeekdayOption | undefined = this.weekdays.find(
      (option: WeekdayOption): boolean => option.value === Number(values.weekday),
    );
    if (
      this.form.invalid ||
      weekday === undefined ||
      values.duration_minutes === null ||
      !Number.isInteger(values.duration_minutes)
    ) {
      this.formError.set(
        'Enter the class name, type, weekday, start time, and a whole-number duration from 1 to 1440 minutes.',
      );
      return;
    }
    this.editor.save({
      usual_coach_ids: [...this.usualCoachIds()],
      name: values.name,
      class_type_id: values.class_type_id,
      venue_id: optionalText(values.venue_id),
      weekday: weekday.value,
      start_time: values.start_time,
      duration_minutes: values.duration_minutes,
      notes: values.notes.trim(),
      is_active: this.editor.current()?.is_active ?? true,
    });
  }

  private populateForm(record: RecurringSlotRecord | null): void {
    this.formError.set(null);
    this.usualCoachIds.set(new Set(record?.usual_coach_ids));
    this.form.reset({
      name: record?.name ?? '',
      class_type_id: record?.class_type_id ?? '',
      venue_id: record?.venue_id ?? '',
      weekday: record?.weekday.toString() ?? '',
      start_time: record?.start_time ?? '',
      duration_minutes: record?.duration_minutes ?? null,
      notes: record?.notes ?? '',
    });
  }

  private recordInput(record: RecurringSlotRecord): RecurringSlotInput {
    return {
      name: record.name,
      class_type_id: record.class_type_id,
      venue_id: record.venue_id,
      weekday: record.weekday,
      start_time: record.start_time,
      duration_minutes: record.duration_minutes,
      notes: record.notes,
      is_active: record.is_active,
    };
  }
}
