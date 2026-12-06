import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
  CatalogList,
  ClassTypeInput,
  ClassTypeRecord,
  CoachInput,
  CoachRecord,
  CourtInput,
  CourtRecord,
  ParticipationTypeInput,
  ParticipationTypeRecord,
  RecurringSlotInput,
  RecurringSlotRecord,
  StudentInput,
  StudentRecord,
  VenueInput,
  VenueRecord,
} from './catalog.models';

export class CatalogCollection<TRecord, TInput> {
  constructor(
    private readonly http: HttpClient,
    private readonly endpoint: string,
  ) {}

  list(includeInactive: boolean): Observable<CatalogList<TRecord>> {
    return this.http.get<CatalogList<TRecord>>(this.endpoint, {
      params: { include_inactive: includeInactive },
    });
  }

  get(id: string): Observable<TRecord> {
    return this.http.get<TRecord>(`${this.endpoint}/${encodeURIComponent(id)}`);
  }

  create(input: TInput): Observable<TRecord> {
    return this.http.post<TRecord>(this.endpoint, input);
  }

  update(id: string, input: TInput, version: number): Observable<TRecord> {
    return this.http.put<TRecord>(`${this.endpoint}/${encodeURIComponent(id)}`, {
      ...input,
      version,
    });
  }
}

@Injectable({ providedIn: 'root' })
export class CatalogApi {
  private readonly http: HttpClient = inject(HttpClient);
  readonly participationTypes: CatalogCollection<ParticipationTypeRecord, ParticipationTypeInput> =
    new CatalogCollection(this.http, '/api/v1/participation-types');
  readonly students: CatalogCollection<StudentRecord, StudentInput> = new CatalogCollection(
    this.http,
    '/api/v1/students',
  );
  readonly classTypes: CatalogCollection<ClassTypeRecord, ClassTypeInput> = new CatalogCollection(
    this.http,
    '/api/v1/class-types',
  );
  readonly venues: CatalogCollection<VenueRecord, VenueInput> = new CatalogCollection(
    this.http,
    '/api/v1/venues',
  );
  readonly courts: CatalogCollection<CourtRecord, CourtInput> = new CatalogCollection(
    this.http,
    '/api/v1/courts',
  );
  readonly coaches: CatalogCollection<CoachRecord, CoachInput> = new CatalogCollection(
    this.http,
    '/api/v1/coaches',
  );
  readonly slots: CatalogCollection<RecurringSlotRecord, RecurringSlotInput> =
    new CatalogCollection(this.http, '/api/v1/recurring-slots');
}
