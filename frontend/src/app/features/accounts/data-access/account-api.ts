import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { AccountListing, AccountUser, CreateAccountRequest } from './auth.models';

@Injectable({ providedIn: 'root' })
export class AccountApi {
  private readonly http: HttpClient = inject(HttpClient);

  listAccounts(): Observable<AccountListing> {
    return this.http.get<AccountListing>('/api/v1/auth/users');
  }

  createAccount(request: CreateAccountRequest): Observable<AccountUser> {
    return this.http.post<AccountUser>('/api/v1/auth/users', request);
  }
}
