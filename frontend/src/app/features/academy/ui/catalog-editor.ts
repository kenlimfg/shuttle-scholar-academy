import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, signal, WritableSignal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable, Subscription } from 'rxjs';

import { CatalogCollection } from '../data-access/catalog-api';
import {
  ActiveRecord,
  CatalogErrorCode,
  CatalogList,
  CatalogRecord,
} from '../data-access/catalog.models';

export enum ListStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

export class CatalogEditor<TRecord extends CatalogRecord, TInput extends ActiveRecord> {
  private listSubscription: Subscription | null = null;
  readonly records: WritableSignal<readonly TRecord[]> = signal([]);
  readonly current: WritableSignal<TRecord | null> = signal(null);
  readonly status: WritableSignal<ListStatus> = signal(ListStatus.Loading);
  readonly showInactive: WritableSignal<boolean> = signal(false);
  readonly open: WritableSignal<boolean> = signal(false);
  readonly saving: WritableSignal<boolean> = signal(false);
  readonly conflict: WritableSignal<boolean> = signal(false);
  readonly error: WritableSignal<string | null> = signal(null);
  readonly notice: WritableSignal<string | null> = signal(null);

  constructor(
    private readonly collection: CatalogCollection<TRecord, TInput>,
    private readonly destroyRef: DestroyRef,
    private readonly populateForm: (record: TRecord | null) => void,
    private readonly recordInput: (record: TRecord) => TInput,
  ) {}

  load(): void {
    this.listSubscription?.unsubscribe();
    this.status.set(ListStatus.Loading);
    this.listSubscription = this.collection
      .list(this.showInactive())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (listing: CatalogList<TRecord>): void => {
          this.records.set(listing.items);
          this.status.set(ListStatus.Ready);
        },
        error: (): void => this.status.set(ListStatus.Error),
      });
  }

  toggleInactive(): void {
    this.showInactive.update((include: boolean): boolean => !include);
    this.load();
  }

  startNew(): void {
    this.select(null);
  }

  edit(record: TRecord): void {
    this.select(record);
  }

  cancel(): void {
    this.open.set(false);
    this.current.set(null);
    this.error.set(null);
    this.conflict.set(false);
    this.populateForm(null);
  }

  save(input: TInput): void {
    if (this.saving() || this.conflict()) return;
    const current: TRecord | null = this.current();
    const request: Observable<TRecord> = current
      ? this.collection.update(current.id, input, current.version)
      : this.collection.create(input);
    this.submit(request);
  }

  toggleActive(record: TRecord): void {
    if (this.saving() || this.open()) return;
    this.current.set(record);
    const input: TInput = { ...this.recordInput(record), is_active: !record.is_active };
    this.submit(this.collection.update(record.id, input, record.version));
  }

  reloadLatest(): void {
    const current: TRecord | null = this.current();
    if (!current || this.saving()) return;
    this.saving.set(true);
    this.collection
      .get(current.id)
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (record: TRecord): void => {
          this.select(record);
          this.replaceRecord(record);
        },
        error: (error: unknown): void => this.error.set(this.errorMessage(error)),
      });
  }

  private select(record: TRecord | null): void {
    this.current.set(record);
    this.open.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.conflict.set(false);
    this.populateForm(record);
  }

  private submit(request: Observable<TRecord>): void {
    this.saving.set(true);
    this.error.set(null);
    this.notice.set(null);
    request
      .pipe(
        finalize((): void => this.saving.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (record: TRecord): void => {
          this.replaceRecord(record);
          this.cancel();
          this.notice.set(`Saved ${record.name}.`);
        },
        error: (error: unknown): void => {
          if (this.isStaleVersion(error) && this.current()) {
            if (!this.open()) {
              this.populateForm(this.current());
              this.open.set(true);
            }
            this.conflict.set(true);
            this.error.set(
              'This record was changed by someone else. Your edits are still here. Reload the latest version before saving.',
            );
          } else {
            this.error.set(this.errorMessage(error));
          }
        },
      });
  }

  private replaceRecord(record: TRecord): void {
    const otherRecords: readonly TRecord[] = this.records().filter(
      (item: TRecord): boolean => item.id !== record.id,
    );
    const visibleRecords: readonly TRecord[] =
      record.is_active || this.showInactive() ? [...otherRecords, record] : otherRecords;
    this.records.set(
      [...visibleRecords].sort((left: TRecord, right: TRecord): number =>
        left.name.localeCompare(right.name),
      ),
    );
  }

  private errorMessage(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body: unknown = error.error;
      if (
        typeof body === 'object' &&
        body !== null &&
        'detail' in body &&
        typeof body.detail === 'string'
      )
        return body.detail;
    }
    return 'Unable to save these details. Check the values and your connection, then try again.';
  }

  private isStaleVersion(error: unknown): boolean {
    if (!(error instanceof HttpErrorResponse) || error.status !== 409) return false;
    const body: unknown = error.error;
    return (
      typeof body === 'object' &&
      body !== null &&
      !Array.isArray(body) &&
      'code' in body &&
      body.code === CatalogErrorCode.StaleVersion
    );
  }
}
