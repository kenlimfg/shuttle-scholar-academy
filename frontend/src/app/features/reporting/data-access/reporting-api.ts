import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { Expense, ExpenseUpdate, NewExpense, Report } from './reporting.models';

@Injectable({ providedIn: 'root' })
export class ReportingApi {
  private readonly http: HttpClient = inject(HttpClient);

  get(month: string): Observable<Report> {
    return this.http.get<Report>('/api/v1/reports', { params: { month } });
  }

  create(request: NewExpense): Observable<Expense> {
    return this.http.post<Expense>('/api/v1/expenses', request);
  }

  update(id: string, request: ExpenseUpdate): Observable<Expense> {
    return this.http.put<Expense>(`/api/v1/expenses/${encodeURIComponent(id)}`, request);
  }

  reverse(id: string, version: number): Observable<Expense> {
    return this.http.post<Expense>(`/api/v1/expenses/${encodeURIComponent(id)}/reverse`, {
      version,
    });
  }
}
