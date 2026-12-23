import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { detailOf } from '../../core/errors';
import { LivreurMe } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { ProfileFormComponent } from '../../shared/profile-form.component';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { fcfa } from '../../core/money';
import { Livraison } from '../../core/models';
import { IconComponent } from '../../shared/icon.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-livreur-account-page',
  imports: [RouterLink, IconComponent, LabelPipe, ProfileFormComponent],
  template: `
    <main class="page account-page">
      <div class="page-head">
        <p class="kicker">Coursier campus</p>
        <h1>Compte livreur</h1>
        <p class="muted">Identité, tournée du jour et courses déjà remises.</p>
      </div>
      <section class="card profile-head">
        <div class="avatar">{{ initials() }}</div>
        <div>
          <strong>{{ auth.profile()?.prenom }} {{ auth.profile()?.nom }}</strong>
          <p class="muted">{{ auth.profile()?.telephone }} · {{ auth.profile()?.adresse }}</p>
          <p class="tiny">{{ me()?.vehicule || 'Moto' }} · {{ me()?.plaque_immatriculation || '—' }} · {{ me()?.nom_zone || 'Campus' }}</p>
          <p class="tiny">Une course active à la fois · PIN de remise à 4 chiffres</p>
        </div>
        <button class="btn" type="button" (click)="logout()">Se déconnecter</button>
      </section>
      <div class="card between" style="margin-top:16px">
        <div>
          <strong>Disponibilité</strong>
          <p class="tiny">{{ me()?.disponibilite ? 'Vous recevez les courses ouvertes.' : 'Indisponible : aucune nouvelle course.' }}</p>
        </div>
        <button class="btn-ghost btn" type="button" (click)="toggleDispo()">{{ me()?.disponibilite ? 'Passer indisponible' : 'Passer disponible' }}</button>
      </div>
      <div class="grid-3 account-kpis">
        <article class="card kpi"><span class="tiny">Courses ouvertes</span><strong>{{ ouvertes().length }}</strong></article>
        <article class="card kpi"><span class="tiny">Livrées</span><strong>{{ hist().length }}</strong></article>
        <article class="card kpi"><span class="tiny">Gains courses</span><strong>{{ fcfa(gains()) }}</strong></article>
      </div>
      <div class="tiles" style="margin-top:16px">
        <a class="tile" routerLink="/livreur/courses"><app-icon name="bike" /><strong>Courses</strong><span>Prendre une livraison</span></a>
        <a class="tile" routerLink="/livreur/course"><app-icon name="map" /><strong>En cours</strong><span>Carte et remise</span></a>
        <a class="tile" routerLink="/livreur/historique"><app-icon name="list" /><strong>Historique</strong><span>Courses terminées</span></a>
        <a class="tile" routerLink="/changer-mot-de-passe"><app-icon name="user" /><strong>Mot de passe</strong><span>Sécurité</span></a>
      </div>
      <div class="split-desk" style="margin-top:16px">
        <section class="card">
          <div class="between"><h2>À prendre</h2><a routerLink="/livreur/courses" class="tiny">Tout voir</a></div>
          @if (!ouvertes().length) { <p class="muted">Aucune course ouverte.</p> }
          @for (c of ouvertes(); track c.id_livraison) {
            <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
              <div>
                <strong>{{ c.reference_commande }}</strong>
                <p class="tiny">{{ c.nom_zone || c.quartier }} · {{ c.adresse_livraison || c.adresse }}</p>
              </div>
              <span>{{ fcfa(c.frais_livraison) }}</span>
            </div>
          }
        </section>
        <section class="card">
          <div class="between"><h2>Dernières remises</h2><a routerLink="/livreur/historique" class="tiny">Historique</a></div>
          @if (!hist().length) { <p class="muted">Pas encore de course terminée.</p> }
          @for (c of hist(); track c.id_livraison) {
            <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
              <div>
                <strong>{{ c.reference_commande }}</strong>
                <p class="tiny">{{ c.nom_destinataire }} · {{ c.statut_livraison | label }}</p>
              </div>
              <span>{{ fcfa(c.frais_livraison) }}</span>
            </div>
          }
        </section>
      </div>
      @if (auth.profile()) {
        <app-profile-form />
      }
    </main>
  `,
})
export class LivreurAccountPage {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  readonly ouvertes = signal<Livraison[]>([]);
  readonly hist = signal<Livraison[]>([]);
  readonly me = signal<LivreurMe | null>(null);
  private readonly toast = inject(ToastService);
  readonly fcfa = fcfa;

  constructor() {
    void this.load();
  }

  initials(): string {
    const p = this.auth.profile();
    return `${p?.prenom?.[0] || ''}${p?.nom?.[0] || ''}`.toUpperCase() || 'L';
  }

  gains(): number {
    return this.hist().reduce((s: number, c: Livraison) => s + Number(c.frais_livraison), 0);
  }

  private async load(): Promise<void> {
    try {
      const [hist, me] = await Promise.all([this.api.historiqueCourses(), this.api.livreurMe()]);
      this.hist.set(hist);
      this.me.set(me);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger votre profil livreur.'));
    }
    try {
      this.ouvertes.set((await this.api.coursesDisponibles()).data);
    } catch {
      // Un livreur indisponible ne voit pas les courses ouvertes : la liste reste vide.
      this.ouvertes.set([]);
    }
  }

  async toggleDispo(): Promise<void> {
    const current = this.me()?.disponibilite ?? true;
    try {
      this.me.set(await this.api.setDisponibilite(!current));
      this.toast.success(!current ? 'Vous êtes disponible : les nouvelles courses vous sont proposées.' : 'Vous êtes indisponible : aucune nouvelle course ne vous sera proposée.');
      if (!current) await this.load();
    } catch (err) {
      this.toast.error(detailOf(err));
    }
  }

  async logout(): Promise<void> {
    await this.auth.logout();
    this.toast.show('Vous êtes déconnecté.');
    await this.router.navigateByUrl('/connexion');
  }
}
