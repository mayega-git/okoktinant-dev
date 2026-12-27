import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { labelJour } from '../../core/creneau';
import { ProfileFormComponent } from '../../shared/profile-form.component';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { fcfa } from '../../core/money';
import { Commande, Creneau, NotificationItem, Zone } from '../../core/models';
import { IconComponent } from '../../shared/icon.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-account-page',
  imports: [RouterLink, FormsModule, IconComponent, LabelPipe, ProfileFormComponent],
  template: `
    <main class="page account-page">
      <div class="page-head">
        <p class="kicker">Espace personnel</p>
        <h1>Compte</h1>
        <p class="muted">Profil, commandes, créneau et notifications du campus.</p>
      </div>

      @if (error()) {
        <div class="empty">
          <p>{{ error() }}</p>
          <button class="btn" type="button" (click)="reload()">Réessayer</button>
        </div>
      }

      @if (!auth.isLoggedIn()) {
        <section class="card profile-head">
          <div class="avatar">?</div>
          <div>
            <strong>Visiteur campus</strong>
            <p class="muted">Commandez sans compte. Connectez-vous pour retrouver l’historique, les avis et les notifications.</p>
          </div>
          <div class="actions">
            <a routerLink="/connexion" class="btn">Se connecter</a>
            <a routerLink="/inscription" class="btn-ghost">Créer un compte</a>
          </div>
        </section>
        @if (!error()) {
        <div class="grid-3 account-kpis">
          <article class="card kpi"><span class="tiny">Prochain créneau</span><strong>{{ creneauLabel() }}</strong></article>
          <article class="card kpi"><span class="tiny">Places restantes</span><strong>{{ places() }}</strong></article>
          <article class="card kpi"><span class="tiny">Zones</span><strong>{{ zones().length }}</strong></article>
        </div>
        }
        <div class="tiles">
          <a class="tile" routerLink="/catalogue"><app-icon name="food" /><strong>Carte de l’okok</strong><span>Sucré ou salé</span></a>
          <a class="tile" routerLink="/panier"><app-icon name="bag" /><strong>Panier</strong><span>Finaliser sans compte</span></a>
          <a class="tile" routerLink="/commandes"><app-icon name="list" /><strong>Dernière commande</strong><span>Suivi de session</span></a>
          <a class="tile" routerLink="/"><app-icon name="house" /><strong>Accueil</strong><span>Créneaux mardi et jeudi</span></a>
        </div>
        @if (!error()) {
        <div class="split-desk">
          <section class="card">
            <h2>Zones de livraison</h2>
            @for (z of zones(); track z.id_zone) {
              <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
                <span>{{ z.nom_zone }}</span>
                <strong>{{ z.tarif_fcfa }} FCFA</strong>
              </div>
            }
          </section>
          <section class="card">
            <h2>Pourquoi un compte</h2>
            <p class="muted">Le compte n’est pas obligatoire. Il sert à retrouver vos commandes, vos adresses de livraison, et à laisser un avis après la remise.</p>
            <div class="actions" style="margin-top:12px">
              <a routerLink="/catalogue" class="btn">Voir le menu</a>
            </div>
          </section>
        </div>
        }
      } @else {
        <section class="card profile-head">
          <div class="avatar">{{ initials() }}</div>
          <div>
            <strong>{{ auth.profile()?.prenom }} {{ auth.profile()?.nom }}</strong>
            <p class="muted">{{ auth.profile()?.telephone }} · {{ auth.profile()?.email || 'sans e-mail' }}</p>
            <p class="tiny">{{ auth.profile()?.adresse }} · {{ auth.role() | label }}</p>
          </div>
          <button class="btn" type="button" (click)="logout()">Se déconnecter</button>
        </section>

        <div class="grid-3 account-kpis">
          <article class="card kpi"><span class="tiny">Commandes</span><strong>{{ commandes().length }}</strong></article>
          <article class="card kpi"><span class="tiny">En cours</span><strong>{{ enCours() }}</strong></article>
          <article class="card kpi"><span class="tiny">Notifications</span><strong>{{ nonLues() }}</strong></article>
        </div>

        <div class="tiles">
          <a class="tile" routerLink="/commandes"><app-icon name="list" /><strong>Mes commandes</strong><span>{{ commandes().length }} enregistrée(s)</span></a>
          <a class="tile" routerLink="/catalogue"><app-icon name="food" /><strong>Passer commande</strong><span>Menu campus</span></a>
          <a class="tile" routerLink="/panier"><app-icon name="bag" /><strong>Panier</strong><span>Reprendre la commande</span></a>
          <a class="tile" routerLink="/changer-mot-de-passe"><app-icon name="user" /><strong>Mot de passe</strong><span>Sécurité du compte</span></a>
        </div>

        <div class="split-desk">
          <section class="card">
            <div class="between">
              <h2>Commandes récentes</h2>
              <a routerLink="/commandes" class="tiny">Tout voir</a>
            </div>
            @if (!commandes().length) {
              <p class="muted">Aucune commande pour le moment. Le menu du mardi et du jeudi reste ouvert.</p>
            }
            @for (c of commandes().slice(0, 5); track c.id_commande) {
              <a class="order-line" [routerLink]="['/commandes', c.id_commande]">
                <img [src]="dishPhoto(c.lignes?.[0]?.nom_produit_snapshot || 'okok')" [alt]="c.reference" />
                <div>
                  <strong>{{ c.reference }}</strong>
                  <p class="tiny">{{ c.lignes?.[0]?.nom_produit_snapshot || (c.mode_remise | label) }} · {{ c.statut_commande | label }}</p>
                  <p class="tiny">{{ c.date_commande.slice(0, 16).replace('T', ' ') }}</p>
                </div>
                <span>{{ fcfa(c.montant_total) }}</span>
              </a>
            }
          </section>
          <div class="stack">
            <section class="card">
              <h2>Adresse et créneau</h2>
              <p>{{ auth.profile()?.adresse }}</p>
              <p class="tiny">Prochain service {{ creneauLabel() }} · {{ places() }} places</p>
              <p class="tiny">Membre depuis {{ auth.profile()?.date_inscription?.slice(0, 10) }}</p>
            </section>
            <section class="card">
              <h2>Notifications</h2>
              @if (!notifs().length) {
                <p class="muted">Rien de nouveau.</p>
              }
              @for (n of notifs(); track n.id_notification) {
                <button class="tile" type="button" (click)="read(n)" style="width:100%; margin-top:10px; min-height:auto">
                  <strong>{{ n.contenu_rendu }}</strong>
                  <span>{{ n.est_lue ? 'Lue' : 'Non lue' }} · {{ n.date_creation.slice(0, 16).replace('T', ' ') }}</span>
                </button>
              }
            </section>
          </div>
        </div>
      }
      @if (auth.profile()) {
        <app-profile-form />
        <section class="card stack" style="margin-top:16px">
          <h2>Mes données</h2>
          <p class="muted">
            Consentement donné le {{ auth.profile()?.date_consentement?.slice(0, 10) || '—' }}
            (version {{ auth.profile()?.version_politique || '—' }}).
            <a routerLink="/confidentialite">Politique de confidentialité</a>
          </p>
          <div class="actions">
            <button class="btn-ghost" type="button" [disabled]="busyDonnees()" (click)="exporter()">Exporter mes données</button>
          </div>
          @if (auth.role() === 'CLIENT') {
            <form class="stack" (ngSubmit)="supprimer()">
              <p class="tiny">Supprimer le compte est définitif. Impossible tant qu’une commande est en cours.</p>
              <div class="field">
                <label for="mdp-suppr">Mot de passe</label>
                <input id="mdp-suppr" name="mdpSuppr" type="password" [(ngModel)]="mdpSuppression" autocomplete="current-password" />
              </div>
              <button class="btn-ghost" type="submit" [disabled]="busyDonnees()">Supprimer mon compte</button>
            </form>
          }
        </section>
      }
    </main>
  `,
})
export class AccountPage {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly notifs = signal<NotificationItem[]>([]);
  readonly commandes = signal<Commande[]>([]);
  readonly zones = signal<Zone[]>([]);
  readonly creneaux = signal<Creneau[]>([]);
  readonly error = signal('');
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  readonly busyDonnees = signal(false);
  mdpSuppression = '';

  constructor() {
    void this.reload();
  }

  async reload(): Promise<void> {
    this.error.set('');
    try {
      await this.loadCampus();
      if (this.auth.isLoggedIn()) await this.load();
    } catch (err) {
      this.error.set(detailOf(err, 'Impossible de charger votre compte.'));
    }
  }

  initials(): string {
    const p = this.auth.profile();
    return `${p?.prenom?.[0] || ''}${p?.nom?.[0] || ''}`.toUpperCase() || 'C';
  }

  enCours(): number {
    return this.commandes().filter((c) => !['LIVREE', 'ANNULEE'].includes(c.statut_commande)).length;
  }

  nonLues(): number {
    return this.notifs().filter((n) => !n.est_lue).length;
  }

  creneauLabel(): string {
    const c = this.creneaux()[0];
    if (!c) return '—';
    const jour = labelJour(c.jour_semaine, true) || 'Créneau';
    return `${jour} ${c.heure_debut.slice(0, 5)}`;
  }

  places(): number {
    return this.creneaux()[0]?.places_restantes ?? 0;
  }

  private async loadCampus(): Promise<void> {
    const [zones, creneaux] = await Promise.all([this.api.zones(), this.api.creneaux()]);
    this.zones.set(zones.data);
    this.creneaux.set(creneaux.data);
  }

  private async load(): Promise<void> {
    const [notifs, commandes] = await Promise.all([this.api.notifications(), this.api.commandes()]);
    this.notifs.set(notifs.data);
    this.commandes.set(commandes.data);
  }

  async read(n: NotificationItem): Promise<void> {
    if (n.est_lue) return;
    try {
      await this.api.lireNotification(n.id_notification);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'La notification n’a pas pu être marquée comme lue.'));
    }
  }

  async exporter(): Promise<void> {
    this.busyDonnees.set(true);
    try {
      const donnees = await this.api.exporterMesDonnees();
      const url = URL.createObjectURL(new Blob([JSON.stringify(donnees, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `okoktinent-mes-donnees-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      this.toast.error(detailOf(err, 'L’export n’a pas pu être préparé.'));
    } finally {
      this.busyDonnees.set(false);
    }
  }

  async supprimer(): Promise<void> {
    if (!this.mdpSuppression) {
      this.toast.error('Indiquez votre mot de passe pour confirmer la suppression.');
      return;
    }
    if (!confirm('Supprimer définitivement votre compte ?')) return;
    this.busyDonnees.set(true);
    try {
      await this.api.supprimerMonCompte(this.mdpSuppression);
      this.auth.logoutLocal();
      this.toast.success('Votre compte a été supprimé.');
      await this.router.navigateByUrl('/');
    } catch (err) {
      this.toast.error(detailOf(err, 'La suppression n’a pas pu être faite.'));
    } finally {
      this.mdpSuppression = '';
      this.busyDonnees.set(false);
    }
  }

  async logout(): Promise<void> {
    await this.auth.logout();
    this.toast.show('Vous êtes déconnecté.');
    await this.router.navigateByUrl('/');
  }
}
