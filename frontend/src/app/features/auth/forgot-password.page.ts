import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { NgmMotionDirective, type Transition } from '@scripttype/ng-motion';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';
import { LogoComponent } from '../../shared/logo.component';

/** Mot de passe oublie (R04) : 1) telephone ou e-mail, 2) code recu par e-mail et nouveau mot de passe. */
@Component({
  selector: 'app-forgot-password-page',
  imports: [FormsModule, RouterLink, LogoComponent, NgmMotionDirective],
  template: `
    <main class="auth-page">
      <section
        class="auth-visual"
        ngmMotion
        [initial]="{ opacity: 0, x: -18 }"
        [animate]="{ opacity: 1, x: 0 }"
        [transition]="ease"
      >
        <a routerLink="/"><app-logo subtitle="Mot de passe oublié" [onDark]="true" /></a>
        <h1>Un nouveau mot de passe.</h1>
        <p class="lead">Un code à 6 chiffres est envoyé à l’adresse e-mail du compte. Il est valable 15 minutes.</p>
      </section>
      <section
        class="auth-form-side"
        ngmMotion
        [initial]="{ opacity: 0, y: 16 }"
        [animate]="{ opacity: 1, y: 0 }"
        [transition]="ease"
      >
        @if (etape() === 1) {
          <form (ngSubmit)="demander()" novalidate>
            <p class="kicker">Étape 1 sur 2</p>
            <h2>Votre compte</h2>
            <div class="field">
              <label for="ident">Téléphone ou adresse e-mail</label>
              <input id="ident" name="ident" [(ngModel)]="identifiant" placeholder="+2376… ou vous@exemple.com" autocomplete="username" required />
            </div>
            <button class="btn" type="submit" [disabled]="busy()">Recevoir un code</button>
            <div class="auth-links"><a routerLink="/connexion">Retour à la connexion</a></div>
          </form>
        } @else {
          <form (ngSubmit)="confirmer()" novalidate>
            <p class="kicker">Étape 2 sur 2</p>
            <h2>Code et nouveau mot de passe</h2>
            <p class="tiny">Si un compte correspond, le code vient d’être envoyé par e-mail. Pensez aux courriers indésirables.</p>
            <div class="field">
              <label for="code">Code reçu</label>
              <input id="code" name="code" [(ngModel)]="code" maxlength="6" inputmode="numeric" autocomplete="one-time-code" required />
            </div>
            <div class="field">
              <label for="mdp">Nouveau mot de passe</label>
              <input id="mdp" name="mdp" type="password" [(ngModel)]="motDePasse" autocomplete="new-password" required />
              <p class="tiny">8 caractères au moins, pas un mot de passe courant, sans votre nom ni votre numéro.</p>
            </div>
            <button class="btn" type="submit" [disabled]="busy()">Enregistrer</button>
            <button class="btn-ghost" type="button" (click)="demander()" [disabled]="busy()">Renvoyer un code</button>
          </form>
        }
      </section>
    </main>
  `,
})
export class ForgotPasswordPage {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly ease: Transition = { duration: 0.46, ease: [0.22, 1, 0.36, 1] };
  readonly busy = signal(false);
  readonly etape = signal<1 | 2>(1);
  identifiant = '';
  code = '';
  motDePasse = '';

  private identifiantNormalise(): string {
    const brut = this.identifiant.trim();
    return brut.includes('@') ? brut : normalizePhone(brut);
  }

  async demander(): Promise<void> {
    if (!this.identifiant.trim()) {
      this.toast.error('Saisissez votre téléphone ou votre adresse e-mail.');
      return;
    }
    this.busy.set(true);
    try {
      await this.auth.requestPasswordReset(this.identifiantNormalise());
      this.etape.set(2);
      this.toast.show('Si un compte correspond, un code vient d’être envoyé par e-mail.');
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.busy.set(false);
    }
  }

  async confirmer(): Promise<void> {
    if (!/^\d{6}$/.test(this.code.trim())) {
      this.toast.error('Le code contient 6 chiffres.');
      return;
    }
    if (this.motDePasse.length < 8) {
      this.toast.error('Le mot de passe doit contenir au moins 8 caractères.');
      return;
    }
    this.busy.set(true);
    try {
      await this.auth.confirmPasswordReset(this.identifiantNormalise(), this.code.trim(), this.motDePasse);
      this.toast.success('Mot de passe modifié. Connectez-vous avec le nouveau.');
      await this.router.navigateByUrl('/connexion');
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.busy.set(false);
    }
  }
}
