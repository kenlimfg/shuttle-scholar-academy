import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ResourceLessonList } from '../../planning/data-access/lesson-resource.models';
import {
  AdditionInput,
  AdvanceNoticeOptions,
  AttendanceMark,
  AttendanceInput,
  AttendanceRoster,
  MoveInput,
  MoveResult,
  WeeklyMoveOption,
  LessonChangeInput,
  LessonChangePreview,
  ChangedLesson,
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

  moveOptions(participantId: string, month: string): Observable<readonly WeeklyMoveOption[]> {
    return this.http.get<readonly WeeklyMoveOption[]>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/move-options`,
      { params: { month } },
    );
  }

  previewLessonChange(lessonId: string, input: LessonChangeInput): Observable<LessonChangePreview> {
    return this.http.post<LessonChangePreview>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/change-preview`,
      input,
    );
  }

  changeLesson(
    lessonId: string,
    input: LessonChangeInput,
    token: string,
  ): Observable<ChangedLesson> {
    return this.http.post<ChangedLesson>(`/api/v1/lessons/${encodeURIComponent(lessonId)}/change`, {
      ...input,
      token,
    });
  }

  markRoster(
    lessonId: string,
    version: number,
    marks: readonly AttendanceMark[],
  ): Observable<AttendanceRoster> {
    return this.http.put<AttendanceRoster>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/attendance-marks`,
      { version, marks },
    );
  }

  noticeOptions(participantId: string): Observable<AdvanceNoticeOptions> {
    return this.http.get<AdvanceNoticeOptions>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/advance-notice`,
    );
  }

  recordNotice(participantId: string, options: AdvanceNoticeOptions): Observable<AttendanceRoster> {
    return this.http.post<AttendanceRoster>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/advance-notice`,
      {
        version: options.version,
        bill_version: options.bill_version,
        carry_over: options.can_carry_over,
      },
    );
  }

  restorePlace(participantId: string, version: number): Observable<AttendanceRoster> {
    return this.http.post<AttendanceRoster>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/restore-place`,
      { version },
    );
  }
}
