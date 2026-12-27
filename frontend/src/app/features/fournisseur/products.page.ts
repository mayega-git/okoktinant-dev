import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Produit } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';
import { PhotoPickComponent } from '../../shared/photo-pick.component';

@Component({
  selector: 'app-fourn-products-page',
  imports: [FormsModule, RouterLink, LabelPipe, PhotoPickComponent],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <div class="between">
          <div>
            <p class="kicker">Cuisine</p>
            <h1>Mes produits</h1>
            <p class="muted">Prix, quantité d’okok disponible et publication.</p>
          </div>
          <a routerLink="/fournisseur/proposer" class="btn">Proposer</a>
        </div>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Références</span><strong>{{ produits().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Publiés</span><strong>{{ count('PUBLIE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Quantité basse</span><strong>{{ bas() }}</strong></article>
      </div>
      @if (!produits().length) {
        <div class="card empty">Aucun produit. <a routerLink="/fournisseur/proposer">Proposer un plat</a></div>
      }
      <div class="prod-grid">
        @for (p of produits(); track p.id_produit) {
          <article class="card">
            <div class="media-row">
              <img [src]="dishPhoto(p.nom, p.image_url)" [alt]="p.nom" />
              <div class="between" style="width:100%">
                <strong>{{ p.nom }}</strong>
                <span class="chip" [class.warn]="p.stock_disponible <= p.stock_seuil_critique">{{ p.statut_publication | label }}</span>
              </div>
            </div>
            <p class="tiny">{{ fcfa(p.prix_fcfa) }} · {{ p.stock_disponible }} disponible(s) · {{ p.poids_net_g }} g</p>
            <p class="tiny">{{ p.composition }}</p>
            <app-photo-pick label="Photo du plat" [value]="p.image_url || ''" [fallback]="p.nom" (valueChange)="p.image_url = $event" />
            <div class="grid-2">
              <div class="field"><label>Prix</label><input type="number" [(ngModel)]="p.prix_fcfa" /></div>
              <div class="field"><label>Quantité d’okok disponible</label><input type="number" min="0" [(ngModel)]="p.stock_disponible" /></div>
            </div>
            <div class="row wrap">
              @if (confirming() === p.id_produit) {
                <span class="tiny">Retirer {{ p.nom }} de la carte ?</span>
                <button class="btn-danger" type="button" (click)="remove(p)">Confirmer</button>
                <button class="btn-ghost" type="button" (click)="confirming.set(null)">Annuler</button>
              } @else {
                <button class="btn" type="button" (click)="save(p)">Enregistrer</button>
                <button class="btn-danger" type="button" (click)="confirming.set(p.id_produit)">Retirer</button>
              }
            </div>
          </article>
        }
      </div>
    </main>
  `,
})
export class FournisseurProductsPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly produits = signal<Produit[]>([]);
  readonly confirming = signal<string | null>(null);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;

  count(statut: string): number {
    return this.produits().filter((p) => p.statut_publication === statut).length;
  }

  bas(): number {
    return this.produits().filter((p) => p.stock_disponible <= p.stock_seuil_critique).length;
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.produits.set((await this.api.produits(undefined, true)).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger vos produits.'));
    }
  }

  async save(p: Produit): Promise<void> {
    const prix = Number(p.prix_fcfa);
    const stock = Number(p.stock_disponible);
    if (!Number.isFinite(prix) || prix <= 0) {
      this.toast.error(`${p.nom} : indiquez un prix supérieur à 0 FCFA.`);
      return;
    }
    if (!Number.isInteger(stock) || stock < 0) {
      this.toast.error(`${p.nom} : la quantité disponible doit être un nombre entier positif ou nul.`);
      return;
    }
    try {
      await this.api.sauverProduit({
        id_produit: p.id_produit,
        prix_fcfa: p.prix_fcfa,
        stock_disponible: Number(p.stock_disponible),
        version: p.version,
        nom: p.nom,
        imageUrl: p.image_url,
      }, p.id_produit);
      this.toast.success(`${p.nom} mis à jour.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, `${p.nom} n’a pas pu être enregistré.`));
      if ((err as { status?: number }).status === 409) await this.load();
    }
  }

  async remove(p: Produit): Promise<void> {
    this.confirming.set(null);
    try {
      await this.api.retirerProduit(p.id_produit);
      this.toast.success(`${p.nom} retiré de la carte.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, `${p.nom} n’a pas pu être retiré.`));
    }
  }
}
