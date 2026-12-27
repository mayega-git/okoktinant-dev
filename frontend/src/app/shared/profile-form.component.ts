import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiFacade } from '../core/api.facade';
import { AuthService, OTP_PHONE_KEY } from '../core/auth.service';
import { detailOf } from '../core/errors';
import { normalizePhone } from '../core/phone';
import { ToastService } from '../core/toast.service';

/** Modification de son propre profil (PATCH /users/me), pour tous les rôles. */
@Component({
  selector: 'app-profile-form',
  imports: [FormsModule],
  template: `
    @if (!open()) {
      <button class="btn-ghost" type="button" (click)="edit()">Modifier mes informations</button>
    } @else {
      <form class="card stack" (ngSubmit)="save()">
        <h2>Mes informations</h2>
        <div class="grid-2">
          <div class="field"><label>Prénom</label><input name="prenom" [(ngModel)]="prenom" maxlength="100" /></div>
          <div class="field"><label>Nom</label><input name="nom" [(ngModel)]="nom" maxlength="100" required /></div>
        </div>
        <div class="field"><label>Adresse</label><input name="adresse" [(ngModel)]="adresse" maxlength="255" /></div>
        <div class="field">
          <label>Téléphone</label><input name="telephone" [(ngModel)]="telephone" maxlength="20" required />
          <p class="tiny">Un nouveau numéro doit être confirmé par un code.</p>
        </div>
        <div class="row wrap">
          <button class="btn" type="submit" [disabled]="busy()">Enregistrer</button>
          <button class="btn-ghost" type="button" (click)="open.set(false)">Annuler</button>
        </div>
      </form>
    }
  `,
})
export class ProfileFormComponent {
  private readonly api = inject(ApiFacade);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly open = signal(false);
  readonly busy = signal(false);
  prenom = '';
  nom = '';
  adresse = '';
  telephone = '';

  edit(): void {
    const p = this.auth.profile();
    if (!p) return;
    this.prenom = p.prenom;
    this.nom = p.nom;
    this.adresse = p.adresse;
    this.telephone = p.telephone;
    this.open.set(true);
  }

  async save(): Promise<void> {
    if (!this.nom.trim()) {
      this.toast.error('Le nom est obligatoire.');
      return;
    }
    const actuel = this.auth.profile()?.telephone;
    const saisi = this.telephone.trim();
    // Un numéro inchangé n'est pas renvoyé : les anciens comptes sans +237 restent acceptés.
    const telephone = saisi && saisi !== actuel ? normalizePhone(saisi) : undefined;
    this.busy.set(true);
    try {
      const otpRequis = await this.api.majProfil({
        prenom: this.prenom.trim(),
        nom: this.nom.trim(),
        adresse: this.adresse.trim(),
        ...(telephone ? { telephone } : {}),
      });
      await this.auth.reloadProfile();
      this.open.set(false);
      if (otpRequis) {
        this.toast.show('Saisissez le code envoyé pour confirmer le nouveau numéro.');
        if (telephone) sessionStorage.setItem(OTP_PHONE_KEY, telephone);
        await this.router.navigateByUrl('/otp');
        return;
      }
      this.toast.success('Informations enregistrées.');
    } catch (err) {
      this.toast.error(detailOf(err, 'Les informations n’ont pas pu être enregistrées.'));
    } finally {
      this.busy.set(false);
    }
  }
}
