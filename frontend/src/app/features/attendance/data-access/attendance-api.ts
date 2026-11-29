import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ResourceLessonList } from '../../planning/data-access/lesson-resource.models';
import {
  AdditionInput,
  AttendanceInput,
  AttendanceRoster,
  MoveInput,
  MoveResult,
} from './attendance.models';

@Injectable({ providedIn: 'root' })
export class AttendanceApi {
  private readonly http: HttpClient = inject(HttpClient);

  list(month: string): Observable<ResourceLessonList> {
    return this.http.get<ResourceLessonList>('/api/v1/attendance-lessons', { params: { month } });
  }

  get(lessonId: string): Observable<AttendanceRoster> {
    return this.http.get<AttendanceRoster>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/attendance`,
    );
  }

  add(lessonId: string, input: AdditionInput): Observable<AttendanceRoster> {
    return this.http.post<AttendanceRoster>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/participants`,
      input,
    );
  }

  record(participantId: string, input: AttendanceInput): Observable<AttendanceRoster> {
    return this.http.put<AttendanceRoster>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/attendance`,
      input,
    );
  }

  move(participantId: string, input: MoveInput): Observable<MoveResult> {
    return this.http.post<MoveResult>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/move`,
      input,
    );
  }
}
