import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-password-page',
  imports: [FormsModule],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Sécurité</p>
        <h1>Changer le mot de passe</h1>
        <p class="muted">Le nouveau mot de passe protège l’historique, les courses et le back-office.</p>
      </div>
      <div class="split-desk">
        <form class="panel stack" (ngSubmit)="submit()" novalidate>
          <div class="field"><label for="old">Ancien mot de passe</label><input id="old" name="old" type="password" [(ngModel)]="ancien" required autocomplete="current-password" /></div>
          <div class="field"><label for="new">Nouveau mot de passe</label><input id="new" name="new" type="password" [(ngModel)]="nouveau" required autocomplete="new-password" /></div>
          <button class="btn" type="submit" [disabled]="busy()">Enregistrer</button>
        </form>
        <section class="card">
          <h2>Conseils</h2>
          <p class="muted">8 caractères minimum. Choisissez un mot de passe que vous n’utilisez pas ailleurs.</p>
          <p class="tiny">Après enregistrement, vous revenez à votre espace.</p>
        </section>
      </div>
    </main>
  `,
})
export class PasswordPage {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly busy = signal(false);
  ancien = '';
  nouveau = '';

  async submit(): Promise<void> {
    if (!this.ancien || !this.nouveau) {
      this.toast.error('Remplissez l’ancien et le nouveau mot de passe.');
      return;
    }
    if (this.nouveau.length < 8) {
      this.toast.error('Le nouveau mot de passe doit contenir au moins 8 caractères.');
      return;
    }
    if (this.nouveau === this.ancien) {
      this.toast.error('Le nouveau mot de passe doit être différent de l’ancien.');
      return;
    }
    this.busy.set(true);
    try {
      await this.auth.changePassword(this.ancien, this.nouveau);
      this.toast.success('Mot de passe mis à jour.');
      await this.router.navigateByUrl(this.auth.homeForRole(this.auth.role()));
    } catch (err) {
      this.toast.error(detailOf(err));
    } finally {
      this.busy.set(false);
    }
  }
}
