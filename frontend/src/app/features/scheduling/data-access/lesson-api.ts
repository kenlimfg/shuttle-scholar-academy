import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { DataMode } from '../../accounts/data-access/auth.models';
import { CalendarResponse, CreatedDatedLesson, DatedLessonRequest } from './calendar.models';

export interface Lesson {
  readonly id: string;
  readonly title: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly venue_name: string | null;
  readonly participant_count: number;
}

export interface LessonListResponse {
  readonly data_mode: DataMode;
  readonly business_timezone: string;
  readonly lessons: readonly Lesson[];
}

@Injectable({ providedIn: 'root' })
export class LessonApi {
  private readonly http: HttpClient = inject(HttpClient);

  getLessons(): Observable<LessonListResponse> {
    return this.http.get<LessonListResponse>('/api/v1/lessons');
  }

  getCalendar(month?: string): Observable<CalendarResponse> {
    return this.http.get<CalendarResponse>('/api/v1/calendar', {
      params: month ? { month } : {},
    });
  }

  addDatedLesson(request: DatedLessonRequest): Observable<CreatedDatedLesson> {
    const month: string = request.local_date.slice(0, 7);
    return this.http.post<CreatedDatedLesson>(`/api/v1/monthly-plans/${month}/lessons`, request);
  }
}
