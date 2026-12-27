import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { NgmMotionDirective, type Transition } from '@scripttype/ng-motion';
import { AuthService, OTP_EMAIL_KEY, OTP_PHONE_KEY } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { PHONE_HINT, isValidPhone, normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';
import { IconComponent } from '../../shared/icon.component';
import { LogoComponent } from '../../shared/logo.component';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

@Component({
  selector: 'app-register-page',
  imports: [FormsModule, RouterLink, LogoComponent, IconComponent, NgmMotionDirective],
  template: `
    <main class="auth-page register">
      <section
        class="auth-visual"
        ngmMotion
        [initial]="{ opacity: 0, x: -18 }"
        [animate]="{ opacity: 1, x: 0 }"
        [transition]="ease"
      >
        <a routerLink="/"><app-logo subtitle="Nouveau compte client" [onDark]="true" /></a>
        <h1>Garder ses commandes.</h1>
        <p class="lead">Le compte n’est pas obligatoire pour commander. Il sert à retrouver l’historique et les avis.</p>
        <a routerLink="/catalogue" class="btn-ghost">Commander sans compte</a>
      </section>
      <section
        class="auth-form-side"
        ngmMotion
        [initial]="{ opacity: 0, y: 16 }"
        [animate]="{ opacity: 1, y: 0 }"
        [transition]="ease"
      >
        <form (ngSubmit)="submit()" novalidate>
          <p class="kicker">Inscription</p>
          <h2>Créer un compte</h2>
          <div class="grid-2">
            <div class="field"><label for="prenom">Prénom</label><input id="prenom" name="prenom" [(ngModel)]="prenom" autocomplete="given-name" required /></div>
            <div class="field"><label for="nom">Nom</label><input id="nom" name="nom" [(ngModel)]="nom" autocomplete="family-name" required /></div>
          </div>
          <div class="field"><label for="tel">Téléphone</label><input id="tel" name="tel" [(ngModel)]="telephone" autocomplete="tel" required /></div>
          <div class="field">
            <label for="email">E-mail</label>
            <input id="email" name="email" type="email" [(ngModel)]="email" autocomplete="email" placeholder="vous@exemple.com" required />
          </div>
          <div class="field">
            <label for="adresse">Adresse de livraison (facultatif)</label>
            <input id="adresse" name="adresse" [(ngModel)]="adresse" autocomplete="street-address" placeholder="Quartier, repère" />
          </div>
          <div class="field">
            <label for="mdp">Mot de passe</label>
            <div class="auth-pass">
              <input
                id="mdp"
                name="mdp"
                [type]="showPass() ? 'text' : 'password'"
                [(ngModel)]="motDePasse"
                autocomplete="new-password"
                required
              />
              <button
                class="icon-btn"
                type="button"
                [attr.aria-label]="showPass() ? 'Masquer le mot de passe' : 'Afficher le mot de passe'"
                (click)="showPass.set(!showPass())"
              >
                <app-icon [name]="showPass() ? 'eye-off' : 'eye'" [size]="18" />
              </button>
            </div>
          </div>
          <label class="row tiny" for="consentement">
            <input id="consentement" name="consentement" type="checkbox" [(ngModel)]="consentement" />
            <span>J’accepte que mes données soient traitées pour gérer mon compte et mes commandes, comme décrit dans la
              <a routerLink="/confidentialite" target="_blank">politique de confidentialité</a>.</span>
          </label>
          <button class="btn" type="submit" [disabled]="busy()">Recevoir le code OTP</button>
          <div class="auth-links">
            <a routerLink="/connexion">J’ai déjà un compte</a>
            <a routerLink="/catalogue">Continuer sans compte</a>
          </div>
        </form>
      </section>
    </main>
  `,
})
export class RegisterPage {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly busy = signal(false);
  readonly showPass = signal(false);
  readonly ease: Transition = { duration: 0.46, ease: [0.22, 1, 0.36, 1] };
  prenom = '';
  nom = '';
  telephone = '';
  email = '';
  adresse = '';
  motDePasse = '';
  consentement = false;

  async submit(): Promise<void> {
    const email = this.email.trim();
    const telephone = normalizePhone(this.telephone);
    if (!this.nom.trim()) {
      this.toast.error('Indiquez votre nom.');
      return;
    }
    if (!isValidPhone(telephone)) {
      this.toast.error(PHONE_HINT);
      return;
    }
    if (!EMAIL_RE.test(email)) {
      this.toast.error('Indiquez une adresse e-mail valide, par exemple vous@exemple.com.');
      return;
    }
    if (this.motDePasse.length < 8) {
      this.toast.error('Le mot de passe doit contenir au moins 8 caractères.');
      return;
    }
    if (!this.consentement) {
      this.toast.error('Cochez la case d’acceptation de la politique de confidentialité pour créer un compte.');
      return;
    }
    this.busy.set(true);
    try {
      this.telephone = telephone;
      await this.auth.register({
        prenom: this.prenom.trim(),
        nom: this.nom.trim(),
        telephone: this.telephone,
        email,
        adresse: this.adresse.trim(),
        motDePasse: this.motDePasse,
        acceptePolitique: true,
      });
      sessionStorage.setItem(OTP_EMAIL_KEY, email);
      // Reponse identique si le numero ou l'e-mail a deja un compte (le titulaire est alors prevenu par message).
      this.toast.success('Si ce numéro et cette adresse sont libres, un code d’activation vient de vous être envoyé par e-mail.');
      sessionStorage.setItem(OTP_PHONE_KEY, this.telephone);
      await this.router.navigateByUrl('/otp');
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.busy.set(false);
    }
  }
}
