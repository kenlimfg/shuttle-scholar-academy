import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { AccountUser, UserRole } from '../../data-access/auth.models';
import { TeamAccounts } from './team-accounts';

const owner: AccountUser = {
  id: 'owner-1',
  email: 'owner@example.test',
  display_name: 'Sample Owner',
  business_id: 'business-1',
  role: UserRole.Owner,
};
const coach: AccountUser = {
  id: 'coach-1',
  email: 'coach@example.test',
  display_name: 'Sample Coach',
  business_id: 'business-1',
  role: UserRole.Coach,
};

describe('Owner account management', (): void => {
  let fixture: ComponentFixture<TeamAccounts>;
  let element: HTMLElement;
  let http: HttpTestingController;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [TeamAccounts],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(TeamAccounts);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  async function showAccounts(): Promise<void> {
    http.expectOne('/api/v1/auth/users').flush({ users: [owner] });
    await fixture.whenStable();
  }

  function fillNewAccount(): void {
    const values: Readonly<Record<string, string>> = {
      '#account-name': coach.display_name,
      '#account-email': coach.email,
      '#account-password': 'test-only-password',
    };
    Object.entries(values).forEach(([selector, value]: [string, string]): void => {
      const input: HTMLInputElement | null = element.querySelector<HTMLInputElement>(selector);
      if (!input) throw new Error(`Missing input: ${selector}`);
      input.value = value;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    fixture.detectChanges();
    element
      .querySelector('form')
      ?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    fixture.detectChanges();
  }

  it('adds a coach using the selected role and clears the account password after success', async (): Promise<void> => {
    await showAccounts();
    expect(element.querySelector('li')?.textContent).toContain(owner.display_name);
    fillNewAccount();
    const request: TestRequest = http.expectOne('/api/v1/auth/users');
    expect(request.request.method).toBe('POST');
    const submittedBody: unknown = request.request.body;
    expect(submittedBody).toEqual({
      display_name: coach.display_name,
      email: coach.email,
      password: 'test-only-password',
      role: UserRole.Coach,
    });
    request.flush(coach, { status: 201, statusText: 'Created' });
    await fixture.whenStable();
    expect(element.querySelectorAll('li')).toHaveLength(2);
    expect(element.querySelector('[role="status"]')?.textContent).toContain(
      'Account created for Sample Coach.',
    );
    expect(element.querySelector<HTMLInputElement>('#account-password')?.value).toBe('');
  });

  it('shows a duplicate-account error without adding a false account to the list', async (): Promise<void> => {
    await showAccounts();
    fillNewAccount();
    http
      .expectOne('/api/v1/auth/users')
      .flush(
        { detail: 'An account with this email already exists.' },
        { status: 409, statusText: 'Conflict' },
      );
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain('already exists');
    expect(element.querySelectorAll('li')).toHaveLength(1);
    expect(element.querySelector('fieldset')?.disabled).toBe(false);
  });

  it('can retry loading the account list without showing the creation form prematurely', async (): Promise<void> => {
    http.expectOne('/api/v1/auth/users').flush(null, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector('form')).toBeNull();
    element.querySelector<HTMLButtonElement>('button')?.click();
    await showAccounts();
    expect(element.querySelector('form')).not.toBeNull();
    expect(element.querySelector('li')?.textContent).toContain(owner.display_name);
  });
});
