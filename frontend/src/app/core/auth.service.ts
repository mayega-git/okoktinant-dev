import { Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../environments/environment';
import { DemoApi } from '../demo/demo-api';
import { AuthTokens, TotpChallenge, UserProfile, UserRole } from './models';

const ACCESS = 'okok_access';
const REFRESH = 'okok_refresh';
const ROLE = 'okok_role';
const CHANGE_MDP = 'okok_doit_changer_mdp';
/** E-mail saisi à l'inscription, affiché sur la page OTP (sessionStorage, pas dans l'URL). */
export const OTP_EMAIL_KEY = 'okok_otp_email';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly demo = inject(DemoApi);

  readonly tokens = signal<AuthTokens | null>(this.readTokens());
  readonly profile = signal<UserProfile | null>(null);
  readonly role = computed(() => this.tokens()?.role ?? this.profile()?.role ?? null);
  readonly isLoggedIn = computed(() => !!this.tokens());

  constructor() {
    // authInterceptor injecte AuthService : la requête doit partir après la construction (sinon NG0200).
    if (this.tokens()) queueMicrotask(() => void this.loadProfile());
  }

  accessToken(): string | null {
    return this.tokens()?.accessToken ?? localStorage.getItem(ACCESS);
  }

  refreshToken(): string | null {
    return this.tokens()?.refreshToken ?? localStorage.getItem(REFRESH);
  }

  /** Renvoie les jetons, ou pour un administrateur le defi TOTP a completer avec loginTotp (R29). */
  async login(telephone: string, motDePasse: string): Promise<AuthTokens | TotpChallenge> {
    const reponse = environment.demoMode
      ? this.demo.login(telephone, motDePasse)
      : await firstValueFrom(
          this.http.post<AuthTokens | TotpChallenge>(`${environment.apiBase}/auth/login`, { telephone, motDePasse }),
        );
    if ('totpRequis' in reponse) return reponse;
    this.persist(reponse);
    await this.loadProfile();
    return reponse;
  }

  async loginTotp(jetonTotp: string, code: string): Promise<AuthTokens> {
    const tokens = await firstValueFrom(
      this.http.post<AuthTokens>(`${environment.apiBase}/auth/login/totp`, { jetonTotp, code }),
    );
    this.persist(tokens);
    await this.loadProfile();
    return tokens;
  }

  async loginDemoRole(role: UserRole | 'VISITEUR'): Promise<void> {
    if (role === 'VISITEUR') {
      this.logoutLocal();
      return;
    }
    const user = this.demo.profileByRole(role);
    await this.login(user.telephone, 'Demo1234!');
  }

  async register(payload: Record<string, unknown>): Promise<UserProfile> {
    if (environment.demoMode) {
      return this.demo.register(payload as never);
    }
    return firstValueFrom(this.http.post<UserProfile>(`${environment.apiBase}/auth/register`, payload));
  }

  async verifyOtp(telephone: string, codeOtp: string): Promise<UserProfile> {
    if (environment.demoMode) return this.demo.verifyOtp(telephone, codeOtp);
    return firstValueFrom(this.http.post<UserProfile>(`${environment.apiBase}/auth/verify-otp`, { telephone, codeOtp }));
  }

  async resendOtp(telephone: string): Promise<void> {
    if (environment.demoMode) return;
    await firstValueFrom(this.http.post(`${environment.apiBase}/auth/resend-otp`, { telephone }));
  }

  /** Mot de passe oublie (R04) : un code est envoye par e-mail ; la reponse ne dit pas si le compte existe. */
  async requestPasswordReset(identifiant: string): Promise<void> {
    if (environment.demoMode) return;
    await firstValueFrom(this.http.post(`${environment.apiBase}/auth/password-reset/request`, { identifiant }));
  }

  async confirmPasswordReset(identifiant: string, code: string, nouveauMotDePasse: string): Promise<void> {
    if (environment.demoMode) return;
    await firstValueFrom(
      this.http.post(`${environment.apiBase}/auth/password-reset/confirm`, { identifiant, code, nouveauMotDePasse }),
    );
  }

  async changePassword(ancienMotDePasse: string, nouveauMotDePasse: string): Promise<void> {
    if (environment.demoMode) {
      const profile = this.profile();
      if (profile) {
        profile.doit_changer_mdp = false;
        this.profile.set({ ...profile });
      }
      const tokens = this.tokens();
      if (tokens) this.persist({ ...tokens, doitChangerMdp: false });
      return;
    }
    await firstValueFrom(
      this.http.post(`${environment.apiBase}/auth/change-password`, {
        ancienMotDePasse,
        nouveauMotDePasse,
        confirmationMotDePasse: nouveauMotDePasse,
      }),
    );
    const tokens = this.tokens();
    if (tokens) this.persist({ ...tokens, doitChangerMdp: false });
    await this.loadProfile();
  }

  async refresh(): Promise<string | null> {
    const refreshToken = this.refreshToken();
    if (!refreshToken) return null;
    try {
      const tokens = environment.demoMode
        ? ({ ...(this.tokens() as AuthTokens), accessToken: this.tokens()?.accessToken || 'demo' } as AuthTokens)
        : await firstValueFrom(this.http.post<AuthTokens>(`${environment.apiBase}/auth/refresh`, { refreshToken }));
      this.persist(tokens);
      return tokens.accessToken;
    } catch {
      this.logoutLocal();
      return null;
    }
  }

  async logout(): Promise<void> {
    if (!environment.demoMode && this.accessToken()) {
      try {
        await firstValueFrom(this.http.post(`${environment.apiBase}/auth/logout`, { refreshToken: this.refreshToken() }));
      } catch {
        /* session locale quand même fermée */
      }
    }
    this.logoutLocal();
  }

  logoutLocal(): void {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
    localStorage.removeItem(ROLE);
    localStorage.removeItem(CHANGE_MDP);
    this.tokens.set(null);
    this.profile.set(null);
  }

  homeForRole(role: UserRole | null): string {
    if (role === 'LIVREUR') return '/livreur/courses';
    if (role === 'FOURNISSEUR') return '/fournisseur/produits';
    if (role === 'ADMIN' || role === 'SUPERVISEUR') return '/admin';
    return '/';
  }

  accountForRole(role: UserRole | null): string {
    if (role === 'LIVREUR') return '/livreur/compte';
    if (role === 'FOURNISSEUR') return '/fournisseur/compte';
    if (role === 'ADMIN' || role === 'SUPERVISEUR') return '/admin';
    return '/compte';
  }

  private persist(tokens: AuthTokens): void {
    localStorage.setItem(ACCESS, tokens.accessToken);
    localStorage.setItem(REFRESH, tokens.refreshToken);
    localStorage.setItem(ROLE, tokens.role);
    localStorage.setItem(CHANGE_MDP, tokens.doitChangerMdp ? '1' : '0');
    this.tokens.set(tokens);
  }

  private readTokens(): AuthTokens | null {
    const accessToken = localStorage.getItem(ACCESS);
    const refreshToken = localStorage.getItem(REFRESH);
    if (!accessToken || !refreshToken) return null;
    const storedRole = localStorage.getItem(ROLE);
    const role = (environment.demoMode ? accessToken.replace('demo-', '') : storedRole || 'CLIENT') as UserRole;
    return {
      accessToken,
      refreshToken,
      expiresIn: 900,
      role,
      doitChangerMdp: localStorage.getItem(CHANGE_MDP) === '1',
    };
  }

  reloadProfile(): Promise<void> {
    return this.loadProfile();
  }

  private async loadProfile(): Promise<void> {
    if (environment.demoMode) {
      this.profile.set(this.demo.profileByToken(this.accessToken()));
      return;
    }
    try {
      const profile = await firstValueFrom(this.http.get<UserProfile>(`${environment.apiBase}/users/me`));
      this.profile.set(profile);
    } catch {
      this.profile.set(null);
    }
  }
}
