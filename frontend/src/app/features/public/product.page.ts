import { Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Avis, AvisSummary, Menu, Produit, Supplement, QUANTITE_MAX_PAR_ARTICLE } from '../../core/models';
import { indisponible, motifIndispo } from '../../core/creneau';
import { commentaireVisible, estAccompagnementAutorise, estSupplementAutorise } from '../../core/offre';
import { ToastService } from '../../core/toast.service';
import { DishArtComponent } from '../../shared/dish-art.component';
import { IconComponent } from '../../shared/icon.component';

@Component({
  selector: 'app-product-page',
  imports: [RouterLink, IconComponent, DishArtComponent],
  template: `
    <main class="page product-page">
      <a routerLink="/catalogue" class="row muted product-back"><app-icon name="back" /> Carte</a>
      @if (loading()) {
        <div class="skeleton" style="margin-top:16px"></div>
      } @else if (error()) {
        <div class="empty">
          <p>{{ error() }}</p>
          <button class="btn" type="button" (click)="load()">Réessayer</button>
        </div>
      } @else if (!produit()) {
        <div class="empty">Produit introuvable.</div>
      } @else {
        <article class="product-sheet">
          <div class="product-visual">
            <div class="dish-photo"><app-dish-art [kind]="produit()!.nom" [label]="produit()!.nom" [imageUrl]="produit()!.image_url || ''" /></div>
          </div>

          <div class="product-buy">
            <p class="kicker">Okok</p>
            <h1>{{ produit()!.nom }}</h1>
            <p class="muted product-lead">{{ menu()?.description || produit()!.composition }}</p>
            <div class="product-meta">
              <strong>{{ fcfa(produit()!.prix_fcfa) }}</strong>
              <span class="chip">{{ produit()!.poids_net_g }} g</span>
              <span class="chip" [class.warn]="soldOut()">
                {{ soldOut() ? motif() : produit()!.stock_disponible + ' disponible(s)' }}
              </span>
            </div>
            <p class="tiny">Allergènes : {{ produit()!.allergenes || 'non renseignés' }}@if (!soldOut()) { · quantité disponible {{ produit()!.stock_disponible }} }</p>
            @if (soldOut()) {
              <p class="chip warn">{{ motif() === 'Indisponible' ? 'Cet okok n’est pas proposé à la commande pour le moment. Il reste visible, sans ajout au panier.' : 'Cet okok est épuisé pour le moment. Il reste visible, sans ajout au panier.' }}</p>
            }

            @if (accompagnements().length) {
              <section class="choice-block">
                <h2>Accompagnement</h2>
                <p class="tiny">Bâton ou manioc, inclus avec l’okok. Choisissez-en un.</p>
                <div class="choice-list">
                  @for (a of accompagnements(); track a.id_accompagnement) {
                    <button
                      type="button"
                      class="choice"
                      [class.on]="accomp() === a.id_accompagnement"
                      (click)="accomp.set(a.id_accompagnement)"
                    >
                      <span>
                        <strong>{{ a.nom }}</strong>
                        <small>{{ a.poids_net_g }} g</small>
                      </span>
                      @if (accomp() === a.id_accompagnement) {
                        <app-icon name="check" [size]="18" />
                      }
                    </button>
                  }
                </div>
              </section>
            }

            @if (supplements().length) {
              <section class="choice-block">
                <h2>Suppléments</h2>
                <p class="tiny">Ajoutez seulement ce dont vous avez besoin. Le total se met à jour tout de suite.</p>
                <div class="choice-list">
                  @for (s of supplements(); track s.id_supplement) {
                    <div class="supp-row">
                      <div>
                        <strong>{{ s.nom }}</strong>
                        <small>{{ fcfa(s.prix_fcfa) }} · {{ s.unite }} · max {{ s.qte_max_par_plat }}</small>
                      </div>
                      <div class="qty">
                        <button type="button" [attr.aria-label]="'Retirer ' + s.nom" (click)="bumpSupp(s, -1)">
                          <app-icon name="minus" [size]="16" />
                        </button>
                        <strong>{{ suppQty()[s.id_supplement] || 0 }}</strong>
                        <button type="button" [attr.aria-label]="'Ajouter ' + s.nom" (click)="bumpSupp(s, 1)">
                          <app-icon name="plus" [size]="16" />
                        </button>
                      </div>
                    </div>
                  }
                </div>
              </section>
            }

            <div class="buy-bar">
              <div class="buy-sum">
                <div class="between">
                  <span>{{ produit()!.nom }} × {{ qty() }}</span>
                  <span>{{ fcfa(platTotal()) }}</span>
                </div>
                @for (line of extraLines(); track line.id) {
                  <div class="between tiny">
                    <span>{{ line.nom }} × {{ line.quantite }}</span>
                    <span>{{ fcfa(line.total) }}</span>
                  </div>
                }
                <div class="between buy-total">
                  <span>Total avant panier</span>
                  <strong>{{ fcfa(total()) }}</strong>
                </div>
              </div>
              <div class="actions">
                <div class="qty">
                  <button type="button" aria-label="Diminuer la quantité" (click)="bumpQty(-1)">
                    <app-icon name="minus" [size]="16" />
                  </button>
                  <strong>{{ qty() }}</strong>
                  <button type="button" aria-label="Augmenter la quantité" (click)="bumpQty(1)">
                    <app-icon name="plus" [size]="16" />
                  </button>
                </div>
                <button class="btn" type="button" [disabled]="!canAdd() || busy()" (click)="add()">Ajouter au panier</button>
              </div>
            </div>

            <section class="product-reviews">
              <h2>Avis</h2>
              @if (summary().nombre_avis) {
                <p class="tiny">{{ summary().moyenne }}/5 · {{ summary().nombre_avis }} avis</p>
              }
              @if (!avis().length) {
                <p class="muted">Aucun avis publié pour cet okok.</p>
              }
              @for (a of avis(); track a.id_avis) {
                <article class="panel">
                  <div class="between"><strong>{{ a.auteur_nom || a.auteur || 'Client' }}</strong><span class="stars">{{ a.note }}/5</span></div>
                  @if (commentaireVisible(a.commentaire)) {
                    <p>{{ commentaireVisible(a.commentaire) }}</p>
                  }
                </article>
              }
            </section>
          </div>
        </article>
      }
    </main>
  `,
})
export class ProductPage {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly produit = signal<Produit | null>(null);
  readonly menu = signal<Menu | null>(null);
  readonly avis = signal<Avis[]>([]);
  readonly summary = signal<AvisSummary>({ moyenne: null, nombre_avis: 0 });
  readonly qty = signal(1);
  readonly accomp = signal('');
  readonly suppQty = signal<Record<string, number>>({});
  readonly fcfa = fcfa;
  readonly commentaireVisible = commentaireVisible;

  readonly platTotal = computed(() => Number(this.produit()?.prix_fcfa || 0) * this.qty());
  readonly extraLines = computed(() => {
    const qty = this.suppQty();
    return this.supplements()
      .map((s) => {
        const quantite = qty[s.id_supplement] || 0;
        return { id: s.id_supplement, nom: s.nom, quantite, total: Number(s.prix_fcfa) * quantite };
      })
      .filter((line) => line.quantite > 0);
  });
  readonly total = computed(() => this.platTotal() + this.extraLines().reduce((sum, line) => sum + line.total, 0));
  readonly canAdd = computed(() => {
    const produit = this.produit();
    return !!produit && !this.soldOut() && this.qty() <= produit.stock_disponible;
  });

  soldOut(): boolean {
    const produit = this.produit();
    return !produit || indisponible(produit.statut_publication, produit.stock_disponible);
  }

  motif(): string {
    const produit = this.produit();
    return produit ? motifIndispo(produit.statut_publication, produit.stock_disponible) : 'Indisponible';
  }

  accompagnements() {
    return (this.produit()?.accompagnements || this.menu()?.accompagnements || []).filter((a) => estAccompagnementAutorise(a.nom));
  }

  supplements() {
    return (this.produit()?.supplements || this.menu()?.supplements || []).filter((s) => estSupplementAutorise(s.nom));
  }

  constructor() {
    void this.load();
  }

  bumpQty(delta: number): void {
    const stock = this.produit()?.stock_disponible ?? 1;
    if (delta > 0 && this.qty() >= stock) {
      this.toast.show(stock > 1 ? `Il ne reste que ${stock} portions de cet okok.` : 'Il ne reste qu’une portion de cet okok.');
      return;
    }
    this.qty.set(Math.max(1, Math.min(stock, QUANTITE_MAX_PAR_ARTICLE, this.qty() + delta)));
  }

  bumpSupp(supplement: Supplement, delta: number): void {
    const current = this.suppQty()[supplement.id_supplement] || 0;
    if (delta > 0 && current >= supplement.qte_max_par_plat) {
      this.toast.show(`${supplement.nom} : ${supplement.qte_max_par_plat} maximum par portion.`);
      return;
    }
    const next = Math.max(0, Math.min(supplement.qte_max_par_plat, current + delta));
    this.suppQty.set({ ...this.suppQty(), [supplement.id_supplement]: next });
  }

  async load(): Promise<void> {
    const id = this.route.snapshot.paramMap.get('id') || '';
    this.loading.set(true);
    this.error.set('');
    try {
      const [produit, menus, avis] = await Promise.all([this.api.produit(id), this.api.menus(), this.api.avisProduit(id)]);
      this.produit.set(produit);
      const menu = menus.data.find((m) => m.id_menu === produit.menu) ?? null;
      this.menu.set(menu);
      this.accomp.set(this.accompagnements()[0]?.id_accompagnement || '');
      this.suppQty.set(Object.fromEntries(this.supplements().map((s) => [s.id_supplement, 0])));
      this.avis.set(avis.data);
      this.summary.set(avis.summary);
    } catch (err) {
      this.produit.set(null);
      this.error.set(
        (err as { status?: number }).status === 404
          ? 'Cet okok est introuvable : il a peut-être été retiré de la carte.'
          : detailOf(err, 'Impossible de charger cet okok.'),
      );
    } finally {
      this.loading.set(false);
    }
  }

  async add(): Promise<void> {
    const produit = this.produit();
    if (!produit) return;
    if (!this.canAdd()) {
      this.toast.error(this.soldOut() ? (this.motif() === 'Indisponible' ? 'Cet okok n’est pas proposé à la commande pour le moment.' : 'Cet okok est épuisé pour le moment.') : `Quantité trop élevée : ${produit.stock_disponible} disponible(s).`);
      return;
    }
    this.busy.set(true);
    try {
      const supplements = Object.entries(this.suppQty())
        .filter(([, q]) => q > 0)
        .map(([id_supplement, quantite]) => ({ id_supplement, quantite }));
      await this.api.addPanier({
        idProduit: produit.id_produit,
        quantite: this.qty(),
        idAccomp: this.accomp() || undefined,
        supplements,
      });
      this.toast.success(`${produit.nom} ajouté au panier.`);
      await this.router.navigateByUrl('/panier');
    } catch (err) {
      this.toast.error(detailOf(err, 'L’okok n’a pas pu être ajouté au panier.'));
    } finally {
      this.busy.set(false);
    }
  }
}
