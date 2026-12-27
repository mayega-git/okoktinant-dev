import { Component, ElementRef, HostListener, ViewChild, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiFacade } from '../core/api.facade';
import { dishPhoto } from '../core/dish';
import { fcfa } from '../core/money';
import { IaSuggestion, Produit } from '../core/models';
import { familleOkok, normalise } from '../core/offre';
import { IconComponent } from './icon.component';

interface Suggestion {
  produit: Produit;
  motif: string;
}

interface Message {
  from: 'bot' | 'user';
  text: string;
  suggestions?: Suggestion[];
  empty?: boolean;
}

const PROMPTS = ['Sucré ou salé ?', 'Bâton ou manioc ?', 'Comment commander ?', 'Mardi ou jeudi ?'];

@Component({
  selector: 'app-assistant',
  imports: [FormsModule, RouterLink, IconComponent],
  template: `
    @if (open()) {
      <section id="assistant-panel" class="assistant-panel" role="dialog" aria-modal="true" aria-labelledby="assistant-title" #panel>
        <header class="assistant-head">
          <span class="assistant-badge"><app-icon name="sparkles" [size]="18" /></span>
          <div>
            <strong id="assistant-title">Aide OkokTinent</strong>
            <small>Je vous aide à choisir l’okok sucré ou salé, l’accompagnement et le créneau.</small>
          </div>
          <button type="button" class="assistant-close" aria-label="Fermer l’assistant" (click)="fermer()">
            <app-icon name="close" [size]="18" />
          </button>
        </header>

        <div class="assistant-thread" #thread>
          @for (m of messages(); track $index) {
            <div class="assistant-msg" [class.user]="m.from === 'user'">
              <p>{{ m.text }}</p>
              @if (m.suggestions?.length) {
                <div class="assistant-cards">
                  @for (s of m.suggestions; track s.produit.id_produit) {
                    <a class="assistant-card" [routerLink]="['/produits', s.produit.id_produit]" (click)="open.set(false)">
                      <img [src]="dishPhoto(s.produit.nom, s.produit.image_url)" [alt]="s.produit.nom" />
                      <span>
                        <strong>{{ s.produit.nom }}</strong>
                        <small>{{ fcfa(s.produit.prix_fcfa) }}{{ s.motif ? ' · ' + s.motif : '' }}</small>
                      </span>
                      <app-icon name="arrow" [size]="16" />
                    </a>
                  }
                </div>
              }
              @if (m.empty) {
                <a class="assistant-link" routerLink="/catalogue" (click)="open.set(false)">Voir la carte de l’okok</a>
              }
            </div>
          }
          @if (busy()) {
            <div class="assistant-msg"><p class="assistant-typing">Je regarde la carte de l’okok…</p></div>
          }
        </div>

        @if (messages().length < 2) {
          <div class="assistant-prompts">
            @for (p of prompts; track p) {
              <button type="button" (click)="ask(p)" [disabled]="busy()">{{ p }}</button>
            }
          </div>
        }

        <form class="assistant-form" (ngSubmit)="ask(draft)">
          <input
            name="q"
            [(ngModel)]="draft"
            maxlength="200"
            placeholder="Ex. okok sucré avec bâton, mardi"
            autocomplete="off"
            aria-label="Votre demande"
          />
          <button type="submit" class="assistant-send" aria-label="Envoyer" [disabled]="busy() || !draft.trim()">
            <app-icon name="send" [size]="18" />
          </button>
        </form>
      </section>
    }
    <button
      type="button"
      class="assistant-fab"
      #fab
      [class.on]="open()"
      [attr.aria-expanded]="open()"
      aria-controls="assistant-panel"
      (click)="toggle()"
    >
      <app-icon [name]="open() ? 'close' : 'sparkles'" [size]="18" />
      <span>{{ open() ? 'Fermer' : 'Aide okok' }}</span>
    </button>
  `,
  styles: `
    :host { position: fixed; right: 20px; bottom: 20px; z-index: 60; display: grid; justify-items: end; gap: 12px; }
    .assistant-fab {
      display: inline-flex; align-items: center; gap: 8px;
      min-height: 44px; padding: 12px 18px; border: 0; border-radius: 999px;
      background: var(--green); color: var(--paper);
      font: 600 14px/1 var(--font); cursor: pointer;
      transition: background 0.2s ease, transform 0.2s ease;
    }
    .assistant-fab:hover { background: var(--green-2); transform: translateY(-2px); }
    .assistant-fab.on { background: var(--ink); }
    .assistant-panel {
      width: min(380px, calc(100vw - 32px));
      max-height: min(560px, calc(100dvh - 120px));
      display: grid; grid-template-rows: auto minmax(0, 1fr) auto auto;
      background: var(--surface); border: 1px solid var(--line); border-radius: 16px;
      overflow: hidden;
      animation: assistant-in 0.22s ease-out;
    }
    @keyframes assistant-in { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
    .assistant-head {
      display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; align-items: center;
      padding: 14px 16px; background: var(--green); color: var(--paper);
    }
    .assistant-head strong { display: block; font-size: 15px; }
    .assistant-head small { display: block; font-size: 12px; opacity: 0.8; line-height: 1.35; }
    .assistant-badge {
      width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center;
      background: var(--green-soft); color: var(--green);
    }
    .assistant-close {
      width: 32px; height: 32px; border: 0; border-radius: 50%; display: grid; place-items: center;
      background: transparent; color: var(--paper); cursor: pointer;
    }
    .assistant-close:hover { background: rgba(255, 255, 255, 0.14); }
    .assistant-thread { overflow-y: auto; padding: 16px; display: grid; gap: 12px; align-content: start; }
    .assistant-msg { display: grid; gap: 8px; justify-items: start; }
    .assistant-msg p {
      margin: 0; padding: 10px 14px; max-width: 88%;
      background: var(--paper); border-radius: 14px 14px 14px 4px; font-size: 14px;
    }
    .assistant-msg.user { justify-items: end; }
    .assistant-msg.user p { background: var(--green-soft); color: var(--green-2); border-radius: 14px 14px 4px 14px; }
    .assistant-typing { color: var(--muted); font-style: italic; }
    .assistant-cards { display: grid; gap: 8px; width: 100%; }
    .assistant-card {
      display: grid; grid-template-columns: 52px minmax(0, 1fr) auto; gap: 10px; align-items: center;
      padding: 8px 10px 8px 8px; border: 1px solid var(--line); border-radius: 12px;
      color: var(--ink); text-decoration: none; background: var(--surface);
      transition: border-color 0.2s ease, transform 0.2s ease;
    }
    .assistant-card:hover { border-color: var(--green); transform: translateX(2px); }
    .assistant-card img { width: 52px; height: 52px; object-fit: cover; border-radius: 8px; }
    .assistant-card strong { display: block; font-size: 14px; }
    .assistant-card small { display: block; font-size: 12px; color: var(--muted); line-height: 1.35; }
    .assistant-link { font-size: 13px; font-weight: 600; color: var(--green); }
    .assistant-prompts { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 16px 12px; }
    .assistant-prompts button {
      padding: 7px 12px; border: 1px solid var(--line); border-radius: 999px;
      background: var(--paper); color: var(--ink); font: 500 13px/1 var(--font); cursor: pointer;
    }
    .assistant-prompts button:hover { border-color: var(--green); color: var(--green); }
    .assistant-form {
      display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px;
      padding: 12px 16px 16px; border-top: 1px solid var(--line);
    }
    .assistant-form input {
      min-width: 0; min-height: 44px; padding: 11px 14px; border: 1px solid var(--line); border-radius: 999px;
      background: var(--paper); font: 400 14px/1.2 var(--font); color: var(--ink);
    }
    .assistant-form input:focus { outline: 2px solid var(--green-soft); border-color: var(--green); }
    .assistant-send {
      width: 44px; height: 44px; border: 0; border-radius: 50%; display: grid; place-items: center;
      background: var(--green); color: var(--paper); cursor: pointer;
    }
    .assistant-send:disabled { opacity: 0.45; cursor: default; }
    @media (max-width: 900px) {
      :host { right: 14px; bottom: calc(84px + env(safe-area-inset-bottom)); }
      .assistant-panel { max-height: calc(100dvh - 190px); }
    }
  `,
})
export class AssistantComponent {
  private readonly api = inject(ApiFacade);
  @ViewChild('thread') private thread?: ElementRef<HTMLElement>;
  @ViewChild('panel') private panel?: ElementRef<HTMLElement>;
  @ViewChild('fab') private fab?: ElementRef<HTMLButtonElement>;
  readonly open = signal(false);
  readonly busy = signal(false);
  readonly messages = signal<Message[]>([
    { from: 'bot', text: 'Bonjour. Je vous aide à commander l’okok du campus : sucré ou salé, bâton ou manioc, créneau du mardi ou du jeudi.' },
  ]);
  readonly prompts = PROMPTS;
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  draft = '';
  private catalogue?: Promise<Produit[]>;

  toggle(): void {
    if (this.open()) this.fermer();
    else {
      this.open.set(true);
      queueMicrotask(() => this.panel?.nativeElement.querySelector<HTMLElement>('button, input, a')?.focus());
    }
  }

  fermer(): void {
    this.open.set(false);
    queueMicrotask(() => this.fab?.nativeElement.focus());
  }

  @HostListener('document:keydown', ['$event'])
  onKey(event: KeyboardEvent): void {
    if (!this.open()) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      this.fermer();
      return;
    }
    if (event.key !== 'Tab' || !this.panel) return;
    const nodes = [...this.panel.nativeElement.querySelectorAll<HTMLElement>('button, input, a, [tabindex]:not([tabindex="-1"])')].filter(
      (el) => !el.hasAttribute('disabled'),
    );
    if (!nodes.length) return;
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  async ask(text: string): Promise<void> {
    const preferences = text.trim().slice(0, 200);
    if (!preferences || this.busy()) return;
    this.draft = '';
    this.push({ from: 'user', text: preferences });
    this.busy.set(true);
    try {
      const produits = await this.loadCatalogue();
      const local = this.reponseLocale(preferences, produits);
      if (local) {
        this.push(local);
        return;
      }
      const reco = await this.api.iaRecommandations({ contexte: 'chat', preferences, langue: 'fr', limite: 3 });
      const suggestions = this.toSuggestions(reco.items, produits);
      if (suggestions.length) {
        this.push({
          from: 'bot',
          text: suggestions.length > 1 ? 'Voici les okok qui correspondent à votre demande :' : 'Voici l’okok qui correspond à votre demande :',
          suggestions,
        });
      } else {
        const disponibles = this.disponibles(produits);
        if (disponibles.length) {
          this.push({
            from: 'bot',
            text: 'Le service de suggestion n’a rien renvoyé pour cette demande. Voici l’okok encore disponible, pour que vous choisissiez vous-même :',
            suggestions: disponibles,
          });
        } else {
          this.push({ from: 'bot', text: 'Aucun okok n’est disponible pour le moment. La carte reste visible.', empty: true });
        }
      }
    } catch (err) {
      const offline = (err as { status?: number }).status === 0;
      this.push({
        from: 'bot',
        text: offline
          ? 'Pas de connexion Internet : je ne peux pas répondre. Réessayez une fois reconnecté.'
          : 'Je ne peux pas joindre le service de suggestion. La carte de l’okok reste disponible.',
        empty: true,
      });
    } finally {
      this.busy.set(false);
    }
  }

  private reponseLocale(texte: string, produits: Produit[]): Message | null {
    const q = normalise(texte);
    const stock = this.disponibles(produits);
    if (q.includes('comment commander') || q === 'commander') {
      return { from: 'bot', text: 'Ouvrez la carte, choisissez okok sucré ou okok salé, puis bâton ou manioc. Ajoutez au panier, prenez le créneau du mardi ou du jeudi, et payez par MoMo, Orange Money ou espèces. Un compte n’est pas obligatoire.', empty: true };
    }
    if (q.includes('mardi') || q.includes('jeudi') || q.includes('creneau') || q.includes('horaire')) {
      return { from: 'bot', text: 'L’okok est servi le mardi et le jeudi, de 12h à 14h. Vous retirez à l’ENSPY ou vous faites livrer dans une zone du campus.' };
    }
    if (q.includes('baton') || q.includes('manioc') || q.includes('accompagnement')) {
      return { from: 'bot', text: 'L’accompagnement est le bâton de manioc ou le manioc. Choisissez-en un sur la fiche de l’okok, avant d’ajouter au panier.' };
    }
    if (q.includes('sucre') || q.includes('sale') || q.includes('sucre ou sale')) {
      const sucre = stock.filter((s) => familleOkok(s.produit.nom) === 'sucre');
      const sale = stock.filter((s) => familleOkok(s.produit.nom) === 'sale');
      const choix = [...sucre, ...sale];
      if (!choix.length) {
        return { from: 'bot', text: 'L’okok sucré est plus doux. L’okok salé est servi sans sucre. Aucune portion n’est disponible pour le moment.', empty: true };
      }
      return {
        from: 'bot',
        text: 'L’okok sucré est plus doux. L’okok salé est servi sans sucre. Voici ce qui reste disponible :',
        suggestions: choix.slice(0, 3),
      };
    }
    return null;
  }

  private disponibles(produits: Produit[]): Suggestion[] {
    return produits
      .filter((p) => p.statut_publication === 'PUBLIE' && p.stock_disponible > 0)
      .slice(0, 3)
      .map((produit) => ({ produit, motif: `${produit.stock_disponible} disponible(s)` }));
  }

  private toSuggestions(items: IaSuggestion[], produits: Produit[]): Suggestion[] {
    const seen = new Set<string>();
    const out: Suggestion[] = [];
    for (const it of items) {
      if (it.type !== 'produit' || seen.has(it.idProduit)) continue;
      const produit = produits.find((p) => p.id_produit === it.idProduit);
      if (!produit) continue;
      seen.add(it.idProduit);
      out.push({ produit, motif: it.motif || '' });
    }
    return out;
  }

  private loadCatalogue(): Promise<Produit[]> {
    this.catalogue ??= this.api.produits().then(
      (page) => page.data,
      () => {
        this.catalogue = undefined;
        return [];
      },
    );
    return this.catalogue;
  }

  private push(m: Message): void {
    this.messages.update((list) => [...list, m]);
    setTimeout(() => {
      const el = this.thread?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }
}
