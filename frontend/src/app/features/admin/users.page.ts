import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { labelOf } from '../../core/labels';
import { UserProfile, UserRole } from '../../core/models';
import { PHONE_HINT, isValidPhone, normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-users-page',
  imports: [FormsModule, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Équipe</p>
        <h1>Utilisateurs</h1>
        <p class="muted">Clients, livreurs, cuisine et administration.</p>
      </div>
      <div class="grid-4" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Comptes</span><strong>{{ users().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Clients</span><strong>{{ count('CLIENT') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Livreurs</span><strong>{{ count('LIVREUR') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Actifs</span><strong>{{ actifs() }}</strong></article>
      </div>
      <div class="card stack" style="margin-bottom:16px">
        <div class="grid-3">
          <div class="field"><label for="q-users">Recherche</label><input id="q-users" [(ngModel)]="q" (ngModelChange)="scheduleLoad()" /></div>
          <div class="field">
            <label for="role-users">Rôle</label>
            <select id="role-users" [(ngModel)]="filtreRole" (ngModelChange)="load()">
              <option value="">Tous</option>
              <option value="CLIENT">Client</option>
              <option value="LIVREUR">Livreur</option>
              <option value="FOURNISSEUR">Fournisseur</option>
              <option value="ADMIN">Admin</option>
            </select>
          </div>
          <div class="field">
            <label for="statut-users">Statut</label>
            <select id="statut-users" [(ngModel)]="filtreStatut" (ngModelChange)="load()">
              <option value="">Tous</option>
              <option value="ACTIF">Actif</option>
              <option value="SUSPENDU">Suspendu</option>
              <option value="NON_ACTIVE">Non activé</option>
            </select>
          </div>
        </div>
      </div>
      <form class="card stack" (ngSubmit)="create()" novalidate>
        <h2>Créer un compte staff</h2>
        <div class="grid-3">
          <div class="field"><label for="staff-nom">Nom</label><input id="staff-nom" name="nom" [(ngModel)]="nom" required /></div>
          <div class="field"><label for="staff-tel">Téléphone</label><input id="staff-tel" name="tel" [(ngModel)]="telephone" required /></div>
          <div class="field">
            <label for="staff-role">Rôle</label>
            <select id="staff-role" name="role" [(ngModel)]="role">
              <option value="LIVREUR">Livreur</option>
              <option value="FOURNISSEUR">Fournisseur</option>
            </select>
          </div>
        </div>
        <p class="tiny">Les identifiants provisoires (valables 72 h) sont envoyés par SMS ou e-mail à la personne.</p>
        <button class="btn" type="submit" [disabled]="busy()">Créer le compte staff</button>
      </form>
      <div class="card" style="margin-top:16px">
        <table class="table">
          <thead><tr><th>Nom</th><th>Rôle</th><th>Téléphone</th><th>Adresse</th><th>Statut</th><th></th></tr></thead>
          <tbody>
            @for (u of users(); track u.id_utilisateur) {
              <tr>
                <td><strong>{{ u.prenom }} {{ u.nom }}</strong></td>
                <td>{{ u.role | label }}</td>
                <td>{{ u.telephone }}</td>
                <td>{{ u.adresse || '—' }}</td>
                <td><span class="chip">{{ u.statut_compte | label }}</span></td>
                <td>
                  @if (confirming() === u.id_utilisateur) {
                    <div class="row wrap">
                      <button class="btn-danger" type="button" [disabled]="busy()" (click)="statut(u, 'SUSPENDRE')">Confirmer</button>
                      <button class="btn-ghost btn" type="button" (click)="confirming.set(null)">Annuler</button>
                    </div>
                  } @else if (u.statut_compte === 'ACTIF') {
                    <button class="btn-danger" type="button" (click)="confirming.set(u.id_utilisateur)">Suspendre</button>
                  } @else if (u.statut_compte === 'SUSPENDU') {
                    <button class="btn-ghost btn" type="button" [disabled]="busy()" (click)="statut(u, 'REACTIVER')">Réactiver</button>
                  }
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    </main>
  `,
})
export class AdminUsersPage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly users = signal<UserProfile[]>([]);
  readonly busy = signal(false);
  readonly confirming = signal<string | null>(null);
  private loadFailed = false;
  private searchTimer?: ReturnType<typeof setTimeout>;
  nom = '';
  telephone = '';
  role: UserRole = 'LIVREUR';
  q = '';
  filtreRole = '';
  filtreStatut = '';

  count(role: UserRole): number {
    return this.users().filter((u) => u.role === role).length;
  }

  actifs(): number {
    return this.users().filter((u) => u.statut_compte === 'ACTIF').length;
  }

  constructor() {
    void this.load();
  }

  ngOnDestroy(): void {
    if (this.searchTimer) clearTimeout(this.searchTimer);
  }

  scheduleLoad(): void {
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => void this.load(), 300);
  }

  async load(): Promise<void> {
    try {
      this.users.set((await this.api.users(this.filtreRole || undefined, this.q || undefined, this.filtreStatut || undefined)).data);
      this.loadFailed = false;
    } catch (err) {
      // Rechargé à chaque frappe de la recherche : un seul message tant que l'erreur dure.
      if (!this.loadFailed) this.toast.error(detailOf(err, 'Impossible de charger les utilisateurs.'));
      this.loadFailed = true;
    }
  }

  async create(): Promise<void> {
    const nom = this.nom.trim();
    const telephone = normalizePhone(this.telephone);
    if (!nom) {
      this.toast.error('Indiquez le nom de la personne.');
      return;
    }
    if (!isValidPhone(telephone)) {
      this.toast.error(PHONE_HINT);
      return;
    }
    this.busy.set(true);
    try {
      await this.api.creerStaff({ nom, telephone, role: this.role, prenom: '' });
      this.toast.success(`Compte ${labelOf(this.role).toLowerCase()} créé pour ${nom}. Identifiants envoyés au ${telephone}.`);
      this.nom = '';
      this.telephone = '';
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'Le compte n’a pas pu être créé.'));
    } finally {
      this.busy.set(false);
    }
  }

  async statut(u: UserProfile, action: 'SUSPENDRE' | 'REACTIVER'): Promise<void> {
    const nom = `${u.prenom || ''} ${u.nom || ''}`.trim() || 'Le compte';
    this.busy.set(true);
    try {
      await this.api.statutCompte(u.id_utilisateur, action);
      this.toast.success(action === 'SUSPENDRE' ? `${nom} est suspendu : il ne peut plus se connecter.` : `${nom} est réactivé.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'Le statut du compte n’a pas pu être modifié.'));
    } finally {
      this.busy.set(false);
      this.confirming.set(null);
    }
  }
}
