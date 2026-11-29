import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
  ApprovalInput,
  CreditInput,
  Entitlement,
  MakeupInput,
  ReconciliationInput,
  ReconciliationResponse,
} from './reconciliation.models';

@Injectable({ providedIn: 'root' })
export class ReconciliationApi {
  private readonly http: HttpClient = inject(HttpClient);

  get(month: string): Observable<ReconciliationResponse> {
    return this.http.get<ReconciliationResponse>('/api/v1/reconciliation', { params: { month } });
  }

  approve(participantId: string, input: ApprovalInput): Observable<Entitlement> {
    return this.http.post<Entitlement>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/reconciliation`,
      input,
    );
  }

  makeup(entitlementId: string, input: MakeupInput): Observable<Entitlement> {
    return this.http.post<Entitlement>(
      `/api/v1/reconciliation/${encodeURIComponent(entitlementId)}/makeup`,
      input,
    );
  }

  applyCredit(entitlementId: string, input: CreditInput): Observable<Entitlement> {
    return this.http.post<Entitlement>(
      `/api/v1/reconciliation/${encodeURIComponent(entitlementId)}/apply-credit`,
      input,
    );
  }

  reverse(entitlementId: string, input: ReconciliationInput): Observable<Entitlement> {
    return this.http.post<Entitlement>(
      `/api/v1/reconciliation/${encodeURIComponent(entitlementId)}/reverse`,
      input,
    );
  }
}
