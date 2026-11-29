import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
  Bill,
  BillingResponse,
  BookingBillingRequest,
  ReceiptRequest,
  SettlementRequest,
} from './billing.models';

@Injectable({ providedIn: 'root' })
export class BillingApi {
  private readonly http: HttpClient = inject(HttpClient);

  get(month: string): Observable<BillingResponse> {
    return this.http.get<BillingResponse>('/api/v1/billing', { params: { month } });
  }

  generate(month: string, includeCourtCosts: boolean): Observable<BillingResponse> {
    return this.http.post<BillingResponse>(
      `/api/v1/billing/${encodeURIComponent(month)}/generate`,
      {
        include_court_costs: includeCourtCosts,
      },
    );
  }

  updateBooking(
    participantId: string,
    request: BookingBillingRequest,
  ): Observable<BillingResponse> {
    return this.http.put<BillingResponse>(
      `/api/v1/participants/${encodeURIComponent(participantId)}/billing`,
      request,
    );
  }

  settle(billId: string, request: SettlementRequest): Observable<Bill> {
    return this.http.post<Bill>(`/api/v1/bills/${encodeURIComponent(billId)}/settle`, request);
  }

  receipt(billId: string, request: ReceiptRequest): Observable<Bill> {
    return this.http.post<Bill>(`/api/v1/bills/${encodeURIComponent(billId)}/receipts`, request);
  }
}
