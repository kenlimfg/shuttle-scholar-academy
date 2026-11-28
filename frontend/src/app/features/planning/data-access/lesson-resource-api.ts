import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
  LessonResources,
  LessonResourcesInput,
  ResourceLessonList,
} from './lesson-resource.models';

@Injectable({ providedIn: 'root' })
export class LessonResourceApi {
  private readonly http: HttpClient = inject(HttpClient);

  list(month: string): Observable<ResourceLessonList> {
    return this.http.get<ResourceLessonList>('/api/v1/lesson-resources', { params: { month } });
  }

  get(lessonId: string): Observable<LessonResources> {
    return this.http.get<LessonResources>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/resources`,
    );
  }

  save(lessonId: string, input: LessonResourcesInput): Observable<LessonResources> {
    return this.http.put<LessonResources>(
      `/api/v1/lessons/${encodeURIComponent(lessonId)}/resources`,
      input,
    );
  }
}
