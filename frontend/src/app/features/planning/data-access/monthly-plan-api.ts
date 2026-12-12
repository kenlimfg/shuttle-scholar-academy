import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ClosureRequest, MonthlyPlan, StudentSelection } from './monthly-plan.models';

@Injectable({ providedIn: 'root' })
export class MonthlyPlanApi {
  private readonly http: HttpClient = inject(HttpClient);

  get(month: string): Observable<MonthlyPlan> {
    return this.http.get<MonthlyPlan>(this.endpoint(month));
  }

  generate(month: string, version: number | null): Observable<MonthlyPlan> {
    return this.http.post<MonthlyPlan>(`${this.endpoint(month)}/generate`, { version });
  }

  saveSelections(
    month: string,
    version: number,
    selections: readonly StudentSelection[],
  ): Observable<MonthlyPlan> {
    return this.http.put<MonthlyPlan>(`${this.endpoint(month)}/selections`, {
      version,
      selections,
    });
  }

  updateClosures(month: string, request: ClosureRequest): Observable<MonthlyPlan> {
    return this.http.put<MonthlyPlan>(`${this.endpoint(month)}/closures`, request);
  }

  confirm(month: string, version: number): Observable<MonthlyPlan> {
    return this.http.post<MonthlyPlan>(`${this.endpoint(month)}/confirm`, { version });
  }

  reopen(month: string, version: number): Observable<MonthlyPlan> {
    return this.http.post<MonthlyPlan>(`${this.endpoint(month)}/reopen`, { version });
  }

  discardRevision(month: string, version: number): Observable<MonthlyPlan> {
    return this.http.post<MonthlyPlan>(`${this.endpoint(month)}/discard-revision`, { version });
  }

  saveCourts(
    month: string,
    lessonId: string,
    version: number,
    courtIds: readonly string[],
    newNumbers: readonly number[] = [],
  ): Observable<MonthlyPlan> {
    return this.http.put<MonthlyPlan>(
      `${this.endpoint(month)}/lessons/${encodeURIComponent(lessonId)}/courts`,
      { version, court_ids: courtIds, new_court_numbers: newNumbers },
    );
  }

  recordReply(
    month: string,
    version: number,
    slotId: string,
    studentId: string,
    confirmed: boolean,
    includeAll?: boolean,
    expectedLessonIds?: readonly string[],
  ): Observable<MonthlyPlan> {
    return this.http.put<MonthlyPlan>(`${this.endpoint(month)}/replies`, {
      version,
      recurring_slot_id: slotId,
      student_id: studentId,
      confirmed,
      include_all: includeAll,
      expected_lesson_ids: expectedLessonIds,
    });
  }

  private endpoint(month: string): string {
    return `/api/v1/monthly-plans/${encodeURIComponent(month)}`;
  }
}
