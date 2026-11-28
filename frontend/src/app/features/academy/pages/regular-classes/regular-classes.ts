import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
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
  RecurringSlotInput,
  RecurringSlotRecord,
  VenueRecord,
  Weekday,
} from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import { optionalText } from '../../ui/field-values';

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
  readonly classTypes: CatalogList<ClassTypeRecord>;
  readonly venues: CatalogList<VenueRecord>;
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
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RegularClasses {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly classTypes: WritableSignal<readonly ClassTypeRecord[]> = signal([]);
  protected readonly venues: WritableSignal<readonly VenueRecord[]> = signal([]);
  protected readonly referencesReady: WritableSignal<boolean> = signal(false);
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
    this.editor.load();
    this.loadReferences();
  }

  protected loadReferences(): void {
    this.referencesReady.set(false);
    this.referencesError.set(false);
    forkJoin({ classTypes: this.api.classTypes.list(true), venues: this.api.venues.list(true) })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (references: SlotReferences): void => {
          this.classTypes.set(references.classTypes.items);
          this.venues.set(references.venues.items);
          this.referencesReady.set(true);
        },
        error: (): void => this.referencesError.set(true),
      });
  }

  protected weekdayLabel(day: Weekday): string {
    return (
      this.weekdays.find((option: WeekdayOption): boolean => option.value === day)?.label ?? ''
    );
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
