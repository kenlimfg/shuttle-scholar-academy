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
import {
  ClassTypeInput,
  ClassTypeRecord,
  FeeScope,
  RateUnit,
} from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import {
  amountInput,
  displayAmount,
  optionalPositiveInteger,
  parseAmountMinor,
} from '../../ui/field-values';

interface ClassTypeControls {
  readonly name: FormControl<string>;
  readonly description: FormControl<string>;
  readonly fee: FormControl<string>;
  readonly fee_unit: FormControl<RateUnit>;
  readonly fee_scope: FormControl<FeeScope>;
  readonly players_per_court: FormControl<string>;
  readonly players_per_coach: FormControl<string>;
}

@Component({
  selector: 'app-class-types',
  imports: [ReactiveFormsModule],
  templateUrl: './class-types.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ClassTypes {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly rateUnit: typeof RateUnit = RateUnit;
  protected readonly feeScope: typeof FeeScope = FeeScope;
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<ClassTypeControls> = new FormGroup<ClassTypeControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    description: new FormControl('', {
      nonNullable: true,
      validators: [Validators.maxLength(2000)],
    }),
    fee: new FormControl('', { nonNullable: true }),
    fee_unit: new FormControl<RateUnit>(RateUnit.Lesson, { nonNullable: true }),
    fee_scope: new FormControl<FeeScope>(FeeScope.Student, { nonNullable: true }),
    players_per_court: new FormControl('', { nonNullable: true }),
    players_per_coach: new FormControl('', { nonNullable: true }),
  });
  protected readonly editor: CatalogEditor<ClassTypeRecord, ClassTypeInput> = new CatalogEditor(
    this.api.classTypes,
    this.destroyRef,
    (record: ClassTypeRecord | null): void => this.populateForm(record),
    (record: ClassTypeRecord): ClassTypeInput => this.recordInput(record),
  );

  constructor() {
    this.editor.load();
  }

  protected feeLabel(amount: number | null): string {
    return displayAmount(amount);
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    if (this.form.invalid) {
      this.formError.set('Enter a class type name and check the details.');
      return;
    }
    try {
      const values: ReturnType<FormGroup<ClassTypeControls>['getRawValue']> =
        this.form.getRawValue();
      const input: ClassTypeInput = {
        name: values.name,
        description: values.description.trim(),
        fee_amount_minor: parseAmountMinor(values.fee),
        fee_unit: values.fee_unit,
        fee_scope: values.fee_scope,
        players_per_court: optionalPositiveInteger(values.players_per_court),
        players_per_coach: optionalPositiveInteger(values.players_per_coach),
        is_active: this.editor.current()?.is_active ?? true,
      };
      this.editor.save(input);
    } catch (error: unknown) {
      this.formError.set(
        error instanceof Error ? error.message : 'Check the fee and capacity values.',
      );
    }
  }

  private populateForm(record: ClassTypeRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      description: record?.description ?? '',
      fee: amountInput(record?.fee_amount_minor ?? null),
      fee_unit: record?.fee_unit ?? RateUnit.Lesson,
      fee_scope: record?.fee_scope ?? FeeScope.Student,
      players_per_court: record?.players_per_court?.toString() ?? '',
      players_per_coach: record?.players_per_coach?.toString() ?? '',
    });
  }

  private recordInput(record: ClassTypeRecord): ClassTypeInput {
    return {
      name: record.name,
      description: record.description,
      fee_amount_minor: record.fee_amount_minor,
      fee_unit: record.fee_unit,
      fee_scope: record.fee_scope,
      players_per_court: record.players_per_court,
      players_per_coach: record.players_per_coach,
      is_active: record.is_active,
    };
  }
}
