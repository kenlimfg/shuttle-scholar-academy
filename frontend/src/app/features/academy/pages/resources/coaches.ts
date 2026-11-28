import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
  WritableSignal,
} from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { CatalogApi } from '../../data-access/catalog-api';
import { CoachInput, CoachRecord, RateUnit } from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import { amountInput, displayAmount, optionalText, parseAmountMinor } from '../../ui/field-values';

interface CoachControls {
  readonly name: FormControl<string>;
  readonly phone: FormControl<string>;
  readonly email: FormControl<string>;
  readonly rate: FormControl<string>;
  readonly rate_unit: FormControl<RateUnit>;
  readonly notes: FormControl<string>;
}

@Component({
  selector: 'app-coaches',
  imports: [ReactiveFormsModule],
  templateUrl: './coaches.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Coaches {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly rateUnit: typeof RateUnit = RateUnit;
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<CoachControls> = new FormGroup<CoachControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    phone: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(50)] }),
    email: new FormControl('', {
      nonNullable: true,
      validators: [Validators.email, Validators.maxLength(254)],
    }),
    rate: new FormControl('', { nonNullable: true }),
    rate_unit: new FormControl<RateUnit>(RateUnit.Hour, { nonNullable: true }),
    notes: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(2000)] }),
  });
  protected readonly editor: CatalogEditor<CoachRecord, CoachInput> = new CatalogEditor(
    this.api.coaches,
    this.destroyRef,
    (record: CoachRecord | null): void => this.populateForm(record),
    (record: CoachRecord): CoachInput => this.recordInput(record),
  );

  constructor() {
    this.editor.load();
  }

  protected rateLabel(amount: number | null): string {
    return displayAmount(amount);
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    this.form.controls.email.setValue(this.form.controls.email.value.trim());
    if (this.form.invalid) {
      this.formError.set('Enter a coach name and check the contact details.');
      return;
    }
    try {
      const values: ReturnType<FormGroup<CoachControls>['getRawValue']> = this.form.getRawValue();
      this.editor.save({
        name: values.name,
        phone: optionalText(values.phone),
        email: optionalText(values.email),
        rate_amount_minor: parseAmountMinor(values.rate),
        rate_unit: values.rate_unit,
        notes: values.notes.trim(),
        is_active: this.editor.current()?.is_active ?? true,
      });
    } catch (error: unknown) {
      this.formError.set(error instanceof Error ? error.message : 'Check the rate.');
    }
  }

  private populateForm(record: CoachRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      phone: record?.phone ?? '',
      email: record?.email ?? '',
      rate: amountInput(record?.rate_amount_minor ?? null),
      rate_unit: record?.rate_unit ?? RateUnit.Hour,
      notes: record?.notes ?? '',
    });
  }

  private recordInput(record: CoachRecord): CoachInput {
    return {
      name: record.name,
      phone: record.phone,
      email: record.email,
      rate_amount_minor: record.rate_amount_minor,
      rate_unit: record.rate_unit,
      notes: record.notes,
      is_active: record.is_active,
    };
  }
}
