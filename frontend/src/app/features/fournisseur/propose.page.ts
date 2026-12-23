import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Menu, Produit } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { PhotoPickComponent } from '../../shared/photo-pick.component';

@Component({
  selector: 'app-propose-page',
  imports: [FormsModule, PhotoPickComponent],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Carte</p>
        <h1>Proposer un produit</h1>
        <p class="muted">Le plat rejoint la carte campus après publication.</p>
      </div>
      <div class="split-desk">
        <form class="card stack" (ngSubmit)="submit()">
          <div class="field">
            <label>Menu</label>
            <select name="menu" [(ngModel)]="idMenu">
              @for (m of menus(); track m.id_menu) {
                <option [value]="m.id_menu">{{ m.nom }}</option>
              }
            </select>
          </div>
          <div class="field"><label>Nom</label><input name="nom" [(ngModel)]="nom" required /></div>
          <div class="grid-2">
            <div class="field"><label>Prix FCFA</label><input name="prix" type="number" min="0" [(ngModel)]="prix" required /></div>
            <div class="field"><label>Poids net (g)</label><input name="poids" type="number" min="1" step="1" [(ngModel)]="poidsNetG" required /></div>
          </div>
          <div class="field"><label>Stock</label><input name="stock" type="number" min="0" [(ngModel)]="stock" /></div>
          <div class="field"><label>Composition</label><textarea name="comp" [(ngModel)]="composition"></textarea></div>
          <app-photo-pick label="Photo du plat" [value]="imageUrl" [fallback]="nom || 'okok'" (valueChange)="imageUrl = $event" />
          <button class="btn" type="submit" [disabled]="busy()">Publier</button>
        </form>
        <section class="card">
          <h2>Déjà en carte</h2>
          @if (!produits().length) {
            <p class="muted">Aucun plat pour le moment. Publiez le premier depuis ce formulaire.</p>
          }
          @for (p of produits(); track p.id_produit) {
            <div class="media-row" style="margin-top:10px">
              <img [src]="dishPhoto(p.nom, p.image_url)" [alt]="p.nom" />
              <div>
                <strong>{{ p.nom }}</strong>
                <p class="tiny">{{ fcfa(p.prix_fcfa) }} · stock {{ p.stock_disponible }}</p>
              </div>
            </div>
          }
        </section>
      </div>
    </main>
  `,
})
export class ProposePage {
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly busy = signal(false);
  readonly menus = signal<Menu[]>([]);
  readonly produits = signal<Produit[]>([]);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  idMenu = '';
  nom = '';
  prix = 1500;
  poidsNetG = 350;
  stock = 10;
  composition = 'Feuilles de gnetum, noix de palme.';
  imageUrl = '';

  constructor() {
    Promise.all([this.api.menus(), this.api.produits(undefined, true)])
      .then(([menus, produits]) => {
        this.menus.set(menus.data);
        this.produits.set(produits.data);
        this.idMenu = menus.data[0]?.id_menu || '';
      })
      .catch((err) => this.toast.error(detailOf(err, 'Impossible de charger les menus.')));
  }

  async submit(): Promise<void> {
    if (this.busy()) return;
    const poids = Math.round(Number(this.poidsNetG));
    const prix = Number(this.prix);
    const stock = Number(this.stock);
    if (!this.idMenu) {
      this.toast.error('Choisissez le menu auquel rattacher le plat.');
      return;
    }
    if (!this.nom.trim()) {
      this.toast.error('Indiquez le nom du plat.');
      return;
    }
    if (!Number.isFinite(prix) || prix <= 0) {
      this.toast.error('Indiquez un prix supérieur à 0 FCFA.');
      return;
    }
    if (!poids || poids < 1) {
      this.toast.error('Indiquez le poids net en grammes.');
      return;
    }
    if (!Number.isInteger(stock) || stock < 0) {
      this.toast.error('Le stock doit être un nombre entier positif ou nul.');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.sauverProduit({
        idMenu: this.idMenu,
        nom: this.nom.trim(),
        poids_net_g: poids,
        prix_fcfa: String(prix),
        stock_disponible: stock,
        composition: this.composition.trim(),
        imageUrl: this.imageUrl || undefined,
      });
      this.toast.success(
        stock > 0 ? `${this.nom.trim()} est en ligne sur la carte.` : `${this.nom.trim()} est enregistré, indisponible tant que le stock est à 0.`,
      );
      await this.router.navigateByUrl('/fournisseur/produits');
    } catch (err) {
      this.toast.error(detailOf(err, 'Le plat n’a pas pu être proposé.'));
    } finally {
      this.busy.set(false);
    }
  }
}
