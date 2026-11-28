export enum DataMode {
  Sample = 'sample',
  Live = 'live',
}

export enum UserRole {
  Owner = 'owner',
  Coach = 'coach',
}

export enum AuthStatus {
  Loading = 'loading',
  SetupRequired = 'setupRequired',
  SignedOut = 'signedOut',
  SignedIn = 'signedIn',
  Unavailable = 'unavailable',
}

export interface AccountUser {
  readonly id: string;
  readonly email: string;
  readonly display_name: string;
  readonly business_id: string;
  readonly role: UserRole;
}

export interface AuthSession {
  readonly user: AccountUser;
  readonly csrf_token: string;
  readonly data_mode: DataMode;
}

export interface SetupStatusResponse {
  readonly setup_required: boolean;
  readonly data_mode: DataMode;
}

export interface SignInRequest {
  readonly email: string;
  readonly password: string;
}

export interface BootstrapRequest extends SignInRequest {
  readonly business_name: string;
  readonly display_name: string;
}

export interface CreateAccountRequest extends SignInRequest {
  readonly display_name: string;
  readonly role: UserRole;
}

export interface AccountListing {
  readonly users: readonly AccountUser[];
}

interface PendingAuthState {
  readonly status: AuthStatus.Loading | AuthStatus.Unavailable;
  readonly dataMode: DataMode | null;
}

interface SetupRequiredState {
  readonly status: AuthStatus.SetupRequired;
  readonly dataMode: DataMode;
}

interface SignedOutState {
  readonly status: AuthStatus.SignedOut;
  readonly dataMode: DataMode | null;
  readonly message: string | null;
}

interface SignedInState {
  readonly status: AuthStatus.SignedIn;
  readonly dataMode: DataMode;
  readonly session: AuthSession;
}

export type AuthState = PendingAuthState | SetupRequiredState | SignedOutState | SignedInState;
