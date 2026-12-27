import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { ProfileFormComponent } from '../../shared/profile-form.component';
import { AuthService } from '../../core/auth.service';
import { fcfa } from '../../core/money';
import { Avis, Commande, Produit } from '../../core/models';
import { IconComponent } from '../../shared/icon.component';
import { commentaireVisible } from '../../core/offre';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-fourn-account-page',
  imports: [RouterLink, IconComponent, LabelPipe, ProfileFormComponent],
  template: `
    <main class="page-desk account-page">
      <div class="page-head">
        <p class="kicker">Cuisine ENSPY</p>
        <h1>Compte fournisseur</h1>
        <p class="muted">Cuisine Pichelle, stocks du jour et retours clients.</p>
      </div>
      <section class="card profile-head">
        <div class="avatar">{{ initials() }}</div>
        <div>
          <strong>{{ auth.profile()?.prenom }} {{ auth.profile()?.nom }}</strong>
          <p class="muted">{{ auth.profile()?.telephone }} · {{ auth.profile()?.email || 'sans e-mail' }}</p>
          <p class="tiny">{{ auth.profile()?.adresse }}</p>
        </div>
        <a routerLink="/changer-mot-de-passe" class="btn-ghost">Mot de passe</a>
      </section>
      <div class="grid-3 account-kpis">
        <article class="card kpi"><span class="kpi-label">Produits suivis</span><strong>{{ produits().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Publiés</span><strong>{{ publies() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Stock bas</span><strong>{{ bas().length }}</strong></article>
      </div>
      <div class="tiles" style="margin-top:16px">
        <a class="tile" routerLink="/fournisseur/produits"><app-icon name="package" /><strong>Mes produits</strong><span>Prix et stocks</span></a>
        <a class="tile" routerLink="/fournisseur/proposer"><app-icon name="plus" /><strong>Proposer</strong><span>Nouveau plat</span></a>
        <a class="tile" routerLink="/fournisseur/commandes"><app-icon name="list" /><strong>Commandes</strong><span>Préparation</span></a>
        <a class="tile" routerLink="/fournisseur/livraisons"><app-icon name="map" /><strong>Livraisons</strong><span>Suivi de vos courses</span></a>
        <a class="tile" routerLink="/fournisseur/avis"><app-icon name="star" /><strong>Avis</strong><span>Retours clients</span></a>
      </div>
      <div class="split-desk" style="margin-top:16px">
        <section class="card">
          <h2>Stock à surveiller</h2>
          @if (!bas().length) { <p class="muted">Aucun seuil critique.</p> }
          @for (p of bas(); track p.id_produit) {
            <div class="media-row" style="margin-top:10px">
              <img [src]="dishPhoto(p.nom)" [alt]="p.nom" />
              <div>
                <strong>{{ p.nom }}</strong>
                <p class="tiny">{{ p.stock_disponible }} restant(s) · seuil {{ p.stock_seuil_critique }}</p>
              </div>
            </div>
          }
          <h2 style="margin-top:18px">Carte</h2>
          @for (p of produits(); track p.id_produit) {
            <div class="between" style="padding:8px 0; border-bottom:1px solid var(--line)">
              <span>{{ p.nom }}</span>
              <span class="tiny">{{ fcfa(p.prix_fcfa) }} · {{ p.stock_disponible }}</span>
            </div>
          }
        </section>
        <div class="stack">
          <section class="card">
            <div class="between"><h2>Commandes</h2><a routerLink="/fournisseur/commandes" class="tiny">Préparer</a></div>
            @for (c of commandes().slice(0, 5); track c.id_commande) {
              <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
                <div>
                  <strong>{{ c.reference }}</strong>
                  <p class="tiny">{{ c.nom_destinataire || c.nom_visiteur }} · {{ c.statut_commande | label }}</p>
                </div>
                <span>{{ fcfa(c.montant_total) }}</span>
              </div>
            }
          </section>
          <section class="card">
            <h2>Derniers avis</h2>
            @for (a of avis().slice(0, 3); track a.id_avis) {
              <p style="margin:8px 0"><strong>{{ a.auteur }} · {{ a.note }}/5</strong>@if (commentaireVisible(a.commentaire)) {<br /><span class="tiny">{{ commentaireVisible(a.commentaire) }}</span>}</p>
            }
          </section>
        </div>
      </div>
      @if (auth.profile()) {
        <app-profile-form />
      }
    </main>
  `,
})
export class FournisseurAccountPage {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly produits = signal<Produit[]>([]);
  readonly commandes = signal<Commande[]>([]);
  readonly avis = signal<Avis[]>([]);
  readonly publies = signal(0);
  readonly bas = signal<Produit[]>([]);
  readonly fcfa = fcfa;
  readonly commentaireVisible = commentaireVisible;
  readonly dishPhoto = dishPhoto;

  constructor() {
    void this.load();
  }

  initials(): string {
    const p = this.auth.profile();
    return `${p?.prenom?.[0] || ''}${p?.nom?.[0] || ''}`.toUpperCase() || 'F';
  }

  private async load(): Promise<void> {
    let produits, commandes, avis;
    try {
      [produits, commandes, avis] = await Promise.all([this.api.produits(undefined, true), this.api.commandes(), this.api.avis()]);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger votre compte.'));
      return;
    }
    this.produits.set(produits.data);
    this.commandes.set(commandes.data);
    this.avis.set(avis);
    this.publies.set(produits.data.filter((p) => p.statut_publication === 'PUBLIE').length);
    this.bas.set(produits.data.filter((p) => p.stock_disponible <= p.stock_seuil_critique));
  }
}
