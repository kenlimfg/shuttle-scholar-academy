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

import { CatalogApi } from '../../data-access/catalog-api';
import {
  BillingFrequency,
  CatalogList,
  RecurringSlotRecord,
  StudentInput,
  StudentRecord,
} from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import { optionalText } from '../../ui/field-values';

interface StudentControls {
  readonly name: FormControl<string>;
  readonly phone: FormControl<string>;
  readonly email: FormControl<string>;
  readonly guardian_name: FormControl<string>;
  readonly guardian_phone: FormControl<string>;
  readonly guardian_email: FormControl<string>;
  readonly age_group: FormControl<string>;
  readonly level: FormControl<string>;
  readonly notes: FormControl<string>;
  readonly billing_frequency: FormControl<BillingFrequency>;
}

@Component({
  selector: 'app-students',
  imports: [ReactiveFormsModule],
  templateUrl: './students.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Students {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly billingFrequency: typeof BillingFrequency = BillingFrequency;
  protected readonly slots: WritableSignal<readonly RecurringSlotRecord[]> = signal([]);
  protected readonly referencesReady: WritableSignal<boolean> = signal(false);
  protected readonly referencesError: WritableSignal<boolean> = signal(false);
  protected readonly selectedSlots: WritableSignal<readonly string[]> = signal([]);
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<StudentControls> = new FormGroup<StudentControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    phone: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(50)] }),
    email: new FormControl('', {
      nonNullable: true,
      validators: [Validators.email, Validators.maxLength(254)],
    }),
    guardian_name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.maxLength(120)],
    }),
    guardian_phone: new FormControl('', {
      nonNullable: true,
      validators: [Validators.maxLength(50)],
    }),
    guardian_email: new FormControl('', {
      nonNullable: true,
      validators: [Validators.email, Validators.maxLength(254)],
    }),
    age_group: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(50)] }),
    level: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(80)] }),
    notes: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(2000)] }),
    billing_frequency: new FormControl<BillingFrequency>(BillingFrequency.Monthly, {
      nonNullable: true,
    }),
  });
  protected readonly editor: CatalogEditor<StudentRecord, StudentInput> = new CatalogEditor(
    this.api.students,
    this.destroyRef,
    (record: StudentRecord | null): void => this.populateForm(record),
    (record: StudentRecord): StudentInput => this.recordInput(record),
  );

  constructor() {
    this.editor.load();
    this.loadSlots();
  }

  protected loadSlots(): void {
    this.referencesReady.set(false);
    this.referencesError.set(false);
    this.api.slots
      .list(true)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (listing: CatalogList<RecurringSlotRecord>): void => {
          this.slots.set(listing.items);
          this.referencesReady.set(true);
        },
        error: (): void => this.referencesError.set(true),
      });
  }

  protected toggleSlot(id: string, event: Event): void {
    const checked: boolean = (event.target as HTMLInputElement).checked;
    this.selectedSlots.update((ids: readonly string[]): readonly string[] =>
      checked
        ? [...ids.filter((value: string): boolean => value !== id), id]
        : ids.filter((value: string): boolean => value !== id),
    );
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    this.form.controls.email.setValue(this.form.controls.email.value.trim());
    this.form.controls.guardian_email.setValue(this.form.controls.guardian_email.value.trim());
    if (this.form.invalid) {
      this.formError.set('Enter a student name and check the contact details.');
      return;
    }
    const values: ReturnType<FormGroup<StudentControls>['getRawValue']> = this.form.getRawValue();
    const input: StudentInput = {
      name: values.name,
      phone: optionalText(values.phone),
      email: optionalText(values.email),
      guardian_name: optionalText(values.guardian_name),
      guardian_phone: optionalText(values.guardian_phone),
      guardian_email: optionalText(values.guardian_email),
      age_group: optionalText(values.age_group),
      level: optionalText(values.level),
      notes: values.notes.trim(),
      billing_frequency: values.billing_frequency,
      recurring_slot_ids: this.selectedSlots(),
      is_active: this.editor.current()?.is_active ?? true,
    };
    this.editor.save(input);
  }

  private populateForm(record: StudentRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      phone: record?.phone ?? '',
      email: record?.email ?? '',
      guardian_name: record?.guardian_name ?? '',
      guardian_phone: record?.guardian_phone ?? '',
      guardian_email: record?.guardian_email ?? '',
      age_group: record?.age_group ?? '',
      level: record?.level ?? '',
      notes: record?.notes ?? '',
      billing_frequency: record?.billing_frequency ?? BillingFrequency.Monthly,
    });
    this.selectedSlots.set(record?.recurring_slot_ids ?? []);
  }

  private recordInput(record: StudentRecord): StudentInput {
    return {
      name: record.name,
      phone: record.phone,
      email: record.email,
      guardian_name: record.guardian_name,
      guardian_phone: record.guardian_phone,
      guardian_email: record.guardian_email,
      age_group: record.age_group,
      level: record.level,
      notes: record.notes,
      billing_frequency: record.billing_frequency,
      recurring_slot_ids: record.recurring_slot_ids,
      is_active: record.is_active,
    };
  }
}
