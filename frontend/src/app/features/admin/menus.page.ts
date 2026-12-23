import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { Accompagnement, Menu, Supplement } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';
import { PhotoPickComponent } from '../../shared/photo-pick.component';

@Component({
  selector: 'app-admin-menus-page',
  imports: [FormsModule, LabelPipe, PhotoPickComponent],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Carte</p>
        <h1>Menus</h1>
        <p class="muted">Familles de plats, accompagnements et suppléments du campus.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Menus</span><strong>{{ menus().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Plats</span><strong>{{ count('PLAT_CUISINE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Feuilles</span><strong>{{ count('FEUILLES_CONDITIONNEES') }}</strong></article>
      </div>
      <div class="split-desk">
        <form class="card stack" (ngSubmit)="create()">
          <h2>Nouveau menu</h2>
          <div class="grid-2">
            <div class="field"><label>Nom</label><input name="nom" [(ngModel)]="nom" required /></div>
            <div class="field">
              <label>Catégorie</label>
              <select name="cat" [(ngModel)]="categorie">
                <option value="PLAT_CUISINE">Plat cuisiné</option>
                <option value="FEUILLES_CONDITIONNEES">Feuilles</option>
              </select>
            </div>
          </div>
          <div class="field"><label>Description</label><input name="desc" [(ngModel)]="description" /></div>
          <app-photo-pick label="Photo du menu" [value]="imageUrl" [fallback]="nom || 'okok'" (valueChange)="imageUrl = $event" />
          <fieldset class="field">
            <legend>Accompagnements{{ categorie === 'PLAT_CUISINE' ? ' (au moins un)' : '' }}</legend>
            @for (a of accompagnements(); track a.id_accompagnement) {
              <label class="row"><input type="checkbox" [checked]="choixAccomp.has(a.id_accompagnement)" (change)="bascule(choixAccomp, a.id_accompagnement)" /> {{ a.nom }}</label>
            } @empty {
              <p class="tiny">Aucun accompagnement disponible.</p>
            }
          </fieldset>
          @if (supplements().length) {
            <fieldset class="field">
              <legend>Suppléments</legend>
              @for (s of supplements(); track s.id_supplement) {
                <label class="row"><input type="checkbox" [checked]="choixSupp.has(s.id_supplement)" (change)="bascule(choixSupp, s.id_supplement)" /> {{ s.nom }}</label>
              }
            </fieldset>
          }
          <button class="btn" type="submit" [disabled]="busy()">Créer le menu</button>
        </form>
        <div class="stack">
          @for (m of menus(); track m.id_menu) {
            <article class="card stack">
              <div class="media-row">
                <img [src]="dishPhoto(m.nom, m.image_url)" [alt]="m.nom" />
                <div>
                  <strong>{{ m.nom }}</strong>
                  <p class="tiny">{{ m.categorie | label }} · {{ m.statut | label }}</p>
                  <p class="tiny">{{ m.description }}</p>
                  <p class="tiny">{{ m.accompagnements.length }} accompagnement(s) · {{ m.supplements.length }} supplément(s)</p>
                </div>
              </div>
              <div class="grid-2">
                <div class="field"><label>Nom</label><input [(ngModel)]="m.nom" /></div>
                <div class="field">
                  <label>Statut</label>
                  <select [(ngModel)]="m.statut">
                    <option value="ACTIF">Actif</option>
                    <option value="INACTIF">Inactif</option>
                    <option value="RETIRE">Retiré</option>
                  </select>
                </div>
              </div>
              <div class="field"><label>Description</label><input [(ngModel)]="m.description" /></div>
              <app-photo-pick label="Photo du menu" [value]="m.image_url" [fallback]="m.nom" (valueChange)="m.image_url = $event" />
              <div class="row wrap">
                @if (confirming() === m.id_menu) {
                  <span class="tiny">Supprimer le menu {{ m.nom }} ?</span>
                  <button class="btn-danger" type="button" (click)="remove(m)">Confirmer</button>
                  <button class="btn-ghost" type="button" (click)="confirming.set(null)">Annuler</button>
                } @else {
                  <button class="btn" type="button" (click)="save(m)">Enregistrer</button>
                  <button class="btn-danger" type="button" (click)="confirming.set(m.id_menu)">Retirer</button>
                }
              </div>
            </article>
          }
        </div>
      </div>
    </main>
  `,
})
export class AdminMenusPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly menus = signal<Menu[]>([]);
  readonly busy = signal(false);
  readonly confirming = signal<string | null>(null);
  readonly dishPhoto = dishPhoto;
  nom = '';
  categorie = 'PLAT_CUISINE';
  description = '';
  imageUrl = '';
  readonly accompagnements = signal<Accompagnement[]>([]);
  readonly supplements = signal<Supplement[]>([]);
  readonly choixAccomp = new Set<string>();
  readonly choixSupp = new Set<string>();

  bascule(choix: Set<string>, id: string): void {
    if (!choix.delete(id)) choix.add(id);
  }

  count(cat: string): number {
    return this.menus().filter((m) => m.categorie === cat).length;
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.menus.set((await this.api.menus(true)).data);
      const options = await this.api.optionsMenus();
      this.accompagnements.set(options.accompagnements);
      this.supplements.set(options.supplements);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les menus.'));
    }
  }

  async create(): Promise<void> {
    const nom = this.nom.trim();
    if (!nom) {
      this.toast.error('Indiquez le nom du menu.');
      return;
    }
    if (this.categorie === 'PLAT_CUISINE' && !this.choixAccomp.size) {
      this.toast.error('Cochez au moins un accompagnement.');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.creerMenu({
        nom,
        categorie: this.categorie,
        description: this.description.trim(),
        imageUrl: this.imageUrl,
        accompagnements: [...this.choixAccomp],
        supplements: [...this.choixSupp],
      });
      this.toast.success(`Menu ${nom} créé.`);
      this.nom = '';
      this.description = '';
      this.imageUrl = '';
      this.choixAccomp.clear();
      this.choixSupp.clear();
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'Le menu n’a pas pu être créé.'));
    } finally {
      this.busy.set(false);
    }
  }

  async save(menu: Menu): Promise<void> {
    if (!menu.nom?.trim()) {
      this.toast.error('Le nom du menu ne peut pas être vide.');
      return;
    }
    try {
      await this.api.sauverMenu(menu.id_menu, {
        nom: menu.nom.trim(),
        description: menu.description,
        statut: menu.statut,
        imageUrl: menu.image_url,
      });
      this.toast.success(`Menu ${menu.nom.trim()} mis à jour.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, `Le menu ${menu.nom} n’a pas pu être enregistré.`));
    }
  }

  async remove(menu: Menu): Promise<void> {
    this.confirming.set(null);
    try {
      await this.api.retirerMenu(menu.id_menu);
      this.toast.success(`Menu ${menu.nom} supprimé.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, `Le menu ${menu.nom} n’a pas pu être supprimé.`));
    }
  }
}
