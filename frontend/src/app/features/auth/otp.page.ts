import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { NgmMotionDirective, type Transition } from '@scripttype/ng-motion';
import { environment } from '../../../environments/environment';
import { AuthService, OTP_EMAIL_KEY, OTP_PHONE_KEY } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { LogoComponent } from '../../shared/logo.component';

@Component({
  selector: 'app-otp-page',
  imports: [FormsModule, RouterLink, LogoComponent, NgmMotionDirective],
  template: `
    <main class="auth-page otp">
      <section
        class="auth-visual"
        ngmMotion
        [initial]="{ opacity: 0, x: -18 }"
        [animate]="{ opacity: 1, x: 0 }"
        [transition]="ease"
      >
        <a routerLink="/"><app-logo subtitle="Activation du compte" [onDark]="true" /></a>
        <h1>Le code d’activation.</h1>
        @if (email) {
          <p class="lead">Saisissez le code envoyé par e-mail à {{ email }}. Pensez à vérifier les courriers indésirables.</p>
        } @else {
          <p class="lead">Saisissez le code reçu pour le {{ telephone }}.</p>
        }
      </section>
      <section
        class="auth-form-side"
        ngmMotion
        [initial]="{ opacity: 0, y: 16 }"
        [animate]="{ opacity: 1, y: 0 }"
        [transition]="ease"
      >
        <form (ngSubmit)="submit()" novalidate>
          <p class="kicker">Vérification</p>
          <h2>Code à 6 chiffres</h2>
          <div class="field">
            <label for="otp">Code OTP</label>
            <input id="otp" name="otp" [(ngModel)]="code" maxlength="6" inputmode="numeric" required />
          </div>
          @if (demo) { <p class="tiny">En démo, le code est 123456.</p> }
          <button class="btn" type="submit" [disabled]="busy()">Valider</button>
          <button class="btn-ghost" type="button" (click)="resend()" [disabled]="resending()">Renvoyer le code</button>
        </form>
      </section>
    </main>
  `,
})
export class OtpPage {
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly demo = environment.demoMode;
  readonly busy = signal(false);
  readonly resending = signal(false);
  readonly ease: Transition = { duration: 0.46, ease: [0.22, 1, 0.36, 1] };
  telephone = sessionStorage.getItem(OTP_PHONE_KEY) || this.route.snapshot.queryParamMap.get('telephone') || '';
  readonly email = sessionStorage.getItem(OTP_EMAIL_KEY) || '';
  code = '';

  async submit(): Promise<void> {
    const code = this.code.replace(/\s/g, '');
    if (!this.telephone) {
      this.toast.error('Numéro inconnu : recommencez l’inscription ou connectez-vous.');
      return;
    }
    if (!/^\d{4,10}$/.test(code)) {
      this.toast.error('Saisissez le code à 6 chiffres reçu par e-mail.');
      return;
    }
    this.busy.set(true);
    try {
      await this.auth.verifyOtp(this.telephone, code);
      sessionStorage.removeItem(OTP_EMAIL_KEY);
      sessionStorage.removeItem(OTP_PHONE_KEY);
      this.toast.success('Compte activé. Vous pouvez vous connecter.');
      await this.router.navigateByUrl('/connexion');
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.busy.set(false);
    }
  }

  async resend(): Promise<void> {
    if (!this.telephone) {
      this.toast.error('Numéro inconnu : recommencez l’inscription.');
      return;
    }
    this.resending.set(true);
    try {
      await this.auth.resendOtp(this.telephone);
      this.toast.success(this.email ? `Nouveau code envoyé à ${this.email}.` : 'Nouveau code envoyé.');
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.resending.set(false);
    }
  }
}
