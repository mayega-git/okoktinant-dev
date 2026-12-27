import { AfterViewInit, Component, ElementRef, HostListener, ViewChild, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import {
  NgmMotionDirective,
  type TargetAndTransition,
  type Transition,
  type Variants,
} from '@scripttype/ng-motion';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { indisponible, motifIndispo } from '../../core/creneau';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Produit, Promotion, Zone } from '../../core/models';
import { DishArtComponent } from '../../shared/dish-art.component';
import { IconComponent } from '../../shared/icon.component';
import { InViewDirective } from '../../shared/in-view.directive';
import { LogoComponent } from '../../shared/logo.component';
import { SectionWaveComponent } from '../../shared/section-wave.component';

@Component({
  selector: 'app-home-page',
  imports: [
    RouterLink,
    RouterLinkActive,
    DishArtComponent,
    LogoComponent,
    IconComponent,
    SectionWaveComponent,
    NgmMotionDirective,
    InViewDirective,
  ],
  template: `
    <div class="landing">
      <header
        class="landing-head"
        [class.solid]="headSolid()"
        ngmMotion
        [initial]="{ opacity: 0, y: -14 }"
        [animate]="{ opacity: 1, y: 0 }"
        [transition]="headIn"
      >
        <div class="landing-head-inner">
          <a routerLink="/" class="landing-brand"><app-logo subtitle="Okok du campus · ENSPY" /></a>
          <nav
            #navBar
            class="landing-nav"
            aria-label="Navigation principale"
            (mouseleave)="leaveNav()"
          >
            <span
              class="nav-pill"
              aria-hidden="true"
              [class.on]="pillReady()"
              [class.instant]="pillInstant()"
              [style.width.px]="pillW()"
              [style.transform]="'translateX(' + pillX() + 'px)'"
            ></span>
            <a
              data-nav="carte"
              routerLink="/catalogue"
              routerLinkActive="active"
              [class.pill-on]="navPill() === 'carte'"
              (mouseenter)="hoverNav('carte')"
              (focus)="hoverNav('carte')"
            >
              <span class="nav-label">La carte</span>
            </a>
            <a
              data-nav="maison"
              href="#maison"
              [class.active]="activeNav() === 'maison'"
              [class.pill-on]="navPill() === 'maison'"
              (click)="goNav('maison')"
              (mouseenter)="hoverNav('maison')"
              (focus)="hoverNav('maison')"
            >
              <span class="nav-label">La maison</span>
            </a>
            <a
              data-nav="service"
              href="#service"
              [class.active]="activeNav() === 'service'"
              [class.pill-on]="navPill() === 'service'"
              (click)="goNav('service')"
              (mouseenter)="hoverNav('service')"
              (focus)="hoverNav('service')"
            >
              <span class="nav-label">Le service</span>
            </a>
            <a
              data-nav="campus"
              href="#campus"
              [class.active]="activeNav() === 'campus'"
              [class.pill-on]="navPill() === 'campus'"
              (click)="goNav('campus')"
              (mouseenter)="hoverNav('campus')"
              (focus)="hoverNav('campus')"
            >
              <span class="nav-label">Campus</span>
            </a>
            <a
              data-nav="suivre"
              routerLink="/commandes"
              routerLinkActive="active"
              [class.pill-on]="navPill() === 'suivre'"
              (mouseenter)="hoverNav('suivre')"
              (focus)="hoverNav('suivre')"
            >
              <span class="nav-label">Suivre</span>
            </a>
          </nav>
          <div class="landing-head-actions">
            <a
              routerLink="/panier"
              class="icon-btn"
              aria-label="Panier"
              ngmMotion
              [whileHover]="hoverBtn"
              [whileTap]="tapPress"
              [transition]="spring"
            ><app-icon name="bag" /></a>
            @if (auth.isLoggedIn()) {
              <a
                [routerLink]="auth.accountForRole(auth.role())"
                class="btn-ghost"
                ngmMotion
                [whileHover]="hoverBtn"
                [whileTap]="tapPress"
                [transition]="spring"
              >Compte</a>
            } @else {
              <a
                routerLink="/connexion"
                class="btn-ghost"
                ngmMotion
                [whileHover]="hoverBtn"
                [whileTap]="tapPress"
                [transition]="spring"
              >Connexion</a>
            }
            <a
              routerLink="/catalogue"
              class="btn"
              ngmMotion
              [whileHover]="hoverBtn"
              [whileTap]="tapPress"
              [transition]="spring"
            >Commander l’okok</a>
          </div>
          <a
            routerLink="/catalogue"
            class="btn landing-head-mobile"
            ngmMotion
            [whileHover]="hoverBtn"
            [whileTap]="tapPress"
            [transition]="spring"
          >Commander l’okok</a>
        </div>
      </header>

      <main>
      <section class="hero">
        <div class="hero-dots" aria-hidden="true">
          <span></span><span></span><span></span><span></span><span></span><span></span>
        </div>
        <div class="hero-inner">
          <div
            class="hero-copy"
            ngmMotion
            [variants]="heroStagger"
            initial="hidden"
            animate="show"
          >
            <h1 ngmMotion [variants]="fadeUp">L’okok du campus, encore chaud.</h1>
            <p class="hero-lead" ngmMotion [variants]="fadeUp">Okok sucré ou okok salé, avec bâton ou manioc. Commandez sans compte, choisissez votre créneau, retirez à l’ENSPY ou faites-vous livrer.</p>
            <div class="actions" ngmMotion [variants]="fadeUp">
              <a
                routerLink="/catalogue"
                class="btn"
                ngmMotion
                [animate]="{ scale: 1 }"
                [whileHover]="hoverBtn"
                [whileTap]="tapPress"
                [transition]="spring"
              >Voir la carte</a>
              <a
                routerLink="/commandes"
                class="btn-ghost"
                ngmMotion
                [animate]="{ scale: 1 }"
                [whileHover]="hoverBtn"
                [whileTap]="tapPress"
                [transition]="spring"
              >Suivre une commande</a>
            </div>
          </div>
          <div
            class="hero-visual"
            ngmMotion
            [initial]="{ opacity: 0, scale: 0.94 }"
            [animate]="{ opacity: 1, scale: 1 }"
            [transition]="visualIn"
          >
            <span class="hero-disc" aria-hidden="true"></span>
            <div class="hero-circle">
              <img src="/photos/okok-manioc.jpg" alt="Okok servi avec bâtons de manioc" />
            </div>
            <div
              class="hero-stat stat-zones"
              ngmMotion
              [initial]="{ opacity: 0, scale: 0.7 }"
              [animate]="{ opacity: 1, scale: 1 }"
              [whileHover]="hoverStat"
              [transition]="statZonesIn"
            >
              <strong>3</strong>
              <span>zones</span>
            </div>
            <div
              class="hero-stat stat-midis"
              ngmMotion
              [initial]="{ opacity: 0, scale: 0.7 }"
              [animate]="{ opacity: 1, scale: 1 }"
              [whileHover]="hoverStat"
              [transition]="statMidisIn"
            >
              <strong>2</strong>
              <span>midis</span>
            </div>
            <div
              class="hero-bubble bubble-hours"
              ngmMotion
              [initial]="{ opacity: 0, y: 12 }"
              [animate]="{ opacity: 1, y: 0 }"
              [whileHover]="hoverBubble"
              [transition]="bubbleHoursIn"
            >
              <span class="bubble-ico"><app-icon name="clock" [size]="16" /></span>
              <div>
                <strong>Mardi & jeudi</strong>
                <span>12h–14h</span>
              </div>
            </div>
            <div
              class="hero-bubble bubble-menu"
              ngmMotion
              [initial]="{ opacity: 0, y: 12 }"
              [animate]="{ opacity: 1, y: 0 }"
              [whileHover]="hoverBubble"
              [transition]="bubbleMenuIn"
            >
              <span class="bubble-ico"><app-icon name="food" [size]="16" /></span>
              <div>
                <strong>2 menus</strong>
                <span>Sucré ou salé</span>
              </div>
            </div>
            <div
              class="hero-bubble bubble-place"
              ngmMotion
              [initial]="{ opacity: 0, y: 12 }"
              [animate]="{ opacity: 1, y: 0 }"
              [whileHover]="hoverBubble"
              [transition]="bubblePlaceIn"
            >
              <span class="bubble-ico"><app-icon name="map" [size]="16" /></span>
              <div>
                <strong>Retrait ENSPY</strong>
                <span>ou livraison</span>
              </div>
            </div>
          </div>
        </div>
        <app-section-wave fill="#d8e5d6" [withText]="true" />
      </section>

      <section class="band sage" id="carte">
        <div
          class="band-inner"
          ngmMotion
          appInView
          [initial]="hidden"
          [animate]="show('carte')"
          [transition]="easeOut"
          (appInView)="reveal('carte')"
        >
          <div class="section-head">
            <div>
              <p class="kicker">La carte</p>
              <h2>Ce que la cuisine sert ces midis-là.</h2>
            </div>
            <a routerLink="/catalogue" class="text-link">Toute la carte <app-icon name="arrow" [size]="16" /></a>
          </div>
          @if (loading()) {
            <div class="skeleton"></div>
          } @else if (error()) {
            <div class="empty">
              <p>{{ error() }}</p>
              <button class="btn" type="button" (click)="load()">Réessayer</button>
            </div>
          } @else if (!produits().length) {
            <div class="empty">Aucun okok n’est en carte pour le moment.</div>
          } @else {
            <div class="carte-bento" [attr.data-count]="carteProduits().length">
              @for (p of carteProduits(); track p.id_produit; let i = $index) {
                <a
                  class="carte-tile"
                  [class.lead]="i === 0"
                  [class.sold]="soldOut(p)"
                  [routerLink]="['/produits', p.id_produit]"
                  ngmMotion
                  [initial]="hidden"
                  [animate]="show('carte')"
                  [transition]="tileIn(i)"
                  [whileHover]="hoverTile"
                  [whileTap]="tapPress"
                >
                  <app-dish-art [kind]="p.nom" [label]="p.nom" [imageUrl]="p.image_url || ''" />
                  <div class="carte-tile-shade"></div>
                  <div class="carte-tile-copy">
                    <p class="tiny">Okok · {{ p.poids_net_g }} g · {{ soldOut(p) ? motifIndispo(p.statut_publication, p.stock_disponible) : p.stock_disponible + ' disponible(s)' }}</p>
                    <h3>{{ p.nom }}</h3>
                    @if (i === 0) {
                      <p class="carte-tile-note">{{ p.composition }}</p>
                    }
                    <div class="carte-tile-meta">
                      <strong>{{ fcfa(p.prix_fcfa) }}</strong>
                      @if (soldOut(p)) {
                        <span>{{ motifIndispo(p.statut_publication, p.stock_disponible) }}</span>
                      }
                    </div>
                  </div>
                </a>
              }
              <a
                class="carte-tile carte-more"
                routerLink="/catalogue"
                ngmMotion
                [initial]="hidden"
                [animate]="show('carte')"
                [transition]="tileIn(5)"
                [whileHover]="hoverTile"
                [whileTap]="tapPress"
              >
                <p class="kicker">Carte complète</p>
                <h3>Deux menus, deux midis.</h3>
                <p>Okok sucré ou okok salé. Bâton ou manioc, créneau, puis retrait ou livraison.</p>
                <span class="btn">Ouvrir la carte <app-icon name="arrow" [size]="16" /></span>
              </a>
            </div>
          }
        </div>
        <app-section-wave fill="#f7f4ec" />
      </section>

      <section class="band" id="maison">
        <div class="band-inner maison">
          <div
            class="photo-stack"
            ngmMotion
            appInView
            [initial]="fromLeft"
            [animate]="show('maison-photo')"
            [transition]="easeOut"
            (appInView)="reveal('maison-photo')"
          >
            <span class="photo-stack-back"></span>
            <span class="photo-stack-mid"></span>
            <div class="people-frame">
              <img src="/photos/okok-feuilles.jpg" alt="Feuilles de gnetum pour l’okok" />
            </div>
          </div>
          <div
            class="maison-copy"
            ngmMotion
            appInView
            [initial]="fromRight"
            [animate]="show('maison-copy')"
            [transition]="easeOut"
            (appInView)="reveal('maison-copy')"
          >
            <p class="kicker">La maison</p>
            <h2>Gnetum, noix de palme, manioc.</h2>
            <p class="muted">Les feuilles sont coupées puis cuisinées à Polytechnique. L’okok part avec son accompagnement, encore chaud, pour le créneau choisi.</p>
            <ul class="maison-list">
              <li><app-icon name="leaf" [size]="18" /> Feuilles de Gnetum africanum</li>
              <li><app-icon name="food" [size]="18" /> Accompagnement : bâton ou manioc</li>
              <li><app-icon name="flame" [size]="18" /> Remise contrôlée : température et scellé</li>
            </ul>
            <a
              routerLink="/catalogue"
              class="btn"
              ngmMotion
              [whileHover]="hoverBtn"
              [whileTap]="tapPress"
              [transition]="spring"
            >Choisir mon okok</a>
          </div>
        </div>
        <app-section-wave fill="#d8e5d6" />
      </section>

      <section class="band sage" id="table">
        <div class="band-inner eat-band">
          <div
            class="maison-copy"
            ngmMotion
            appInView
            [initial]="fromLeft"
            [animate]="show('table-copy')"
            [transition]="easeOut"
            (appInView)="reveal('table-copy')"
          >
            <p class="kicker">À table</p>
            <h2>On mange, et on sourit.</h2>
            <p class="muted">L’okok arrive chaud, avec son accompagnement. Le midi campus, c’est ça : une portion généreuse, encore fumante.</p>
            <a
              routerLink="/catalogue"
              class="btn"
              ngmMotion
              [whileHover]="hoverBtn"
              [whileTap]="tapPress"
              [transition]="spring"
            >Commander maintenant</a>
          </div>
          <div
            class="photo-stack"
            ngmMotion
            appInView
            [initial]="fromRight"
            [animate]="show('table-photo')"
            [transition]="easeOut"
            (appInView)="reveal('table-photo')"
          >
            <span class="photo-stack-back"></span>
            <span class="photo-stack-mid"></span>
            <div class="people-frame">
              <img src="/photos/okok-mixe.jpg" alt="Okok servi, prêt à être mangé" />
            </div>
          </div>
        </div>
        <app-section-wave fill="#f7f4ec" />
      </section>

      <section class="band paper" id="service">
        <div class="band-inner">
          <div
            ngmMotion
            appInView
            [initial]="hidden"
            [animate]="show('service')"
            [transition]="easeOut"
            (appInView)="reveal('service')"
          >
            <p class="kicker">Le service</p>
            <h2>Trois gestes, puis le créneau.</h2>
          </div>
          <div class="service-steps">
            <article
              ngmMotion
              [initial]="hidden"
              [animate]="show('service')"
              [transition]="tileIn(0)"
              [whileHover]="hoverCard"
            >
              <span>01</span>
              <app-icon name="food" [size]="22" />
              <strong>Choisir l’okok</strong>
              <p class="muted">Sucré ou salé, puis bâton ou manioc. Le total s’affiche avant le panier.</p>
            </article>
            <article
              ngmMotion
              [initial]="hidden"
              [animate]="show('service')"
              [transition]="tileIn(1)"
              [whileHover]="hoverCard"
            >
              <span>02</span>
              <app-icon name="clock" [size]="22" />
              <strong>Réserver le créneau</strong>
              <p class="muted">Mardi et jeudi, 12h–14h. Le panier visiteur fonctionne sans inscription.</p>
            </article>
            <article
              ngmMotion
              [initial]="hidden"
              [animate]="show('service')"
              [transition]="tileIn(2)"
              [whileHover]="hoverCard"
            >
              <span>03</span>
              <app-icon name="bike" [size]="22" />
              <strong>Payer puis suivre</strong>
              <p class="muted">MoMo, Orange Money ou espèces. Le suivi s’ouvre dès que la course est prête.</p>
            </article>
          </div>
        </div>
        <app-section-wave [fill]="promos().length ? '#e8dcc6' : '#00473c'" [ink]="promos().length ? '#00473c' : '#f4f3e7'" />
      </section>

      @if (promos().length) {
        <section class="band wheat">
          <div class="band-inner promo-band">
            <div
              ngmMotion
              appInView
              [initial]="fromLeft"
              [animate]="show('promo-copy')"
              [transition]="easeOut"
              (appInView)="reveal('promo-copy')"
            >
              <p class="kicker">Offre du moment</p>
              <h2>{{ promos()[0].nom }}</h2>
              <p class="muted">{{ promoLabel(promos()[0]) }} jusqu’au {{ promos()[0].date_fin.slice(0, 10) }}.</p>
              <a
                routerLink="/catalogue"
                class="btn"
                ngmMotion
                [whileHover]="hoverBtn"
                [whileTap]="tapPress"
                [transition]="spring"
              >Profiter de l’offre</a>
            </div>
            <div
              class="photo-stack"
              ngmMotion
              appInView
              [initial]="fromRight"
              [animate]="show('promo-photo')"
              [transition]="easeOut"
              (appInView)="reveal('promo-photo')"
            >
              <span class="photo-stack-back"></span>
              <span class="photo-stack-mid"></span>
              <img src="/photos/batons-manioc.jpg" alt="Bâtons de manioc, accompagnement de l’okok" />
            </div>
          </div>
          <app-section-wave fill="#00473c" ink="#f4f3e7" />
        </section>
      }

      <section class="band pine" id="campus">
        <div class="band-inner campus-band">
          <div
            ngmMotion
            appInView
            [initial]="fromLeft"
            [animate]="show('campus-copy')"
            [transition]="easeOut"
            (appInView)="reveal('campus-copy')"
          >
            <p class="kicker">Campus</p>
            <h2>{{ zoneTitre() }}</h2>
            <p>Livraison en zone ou retrait à Polytechnique. Une course, un créneau, un code PIN à la remise.</p>
            <a
              routerLink="/catalogue"
              class="btn-orange"
              ngmMotion
              [whileHover]="hoverBtn"
              [whileTap]="tapPress"
              [transition]="spring"
            >Commencer une commande</a>
          </div>
          <div
            class="photo-stack"
            ngmMotion
            appInView
            [initial]="fromRight"
            [animate]="show('campus-photo')"
            [transition]="easeOut"
            (appInView)="reveal('campus-photo')"
          >
            <span class="photo-stack-back"></span>
            <span class="photo-stack-mid"></span>
            <div class="people-frame campus-photo">
              <img src="/photos/gen/courier-okok.jpg" alt="Livreur campus avec sac isotherme" />
            </div>
          </div>
        </div>
        <app-section-wave fill="#00352d" ink="#f4f3e7" />
      </section>

      <footer class="site-footer">
        <div
          class="band-inner footer-grid"
          ngmMotion
          appInView
          [initial]="hidden"
          [animate]="show('footer')"
          [transition]="easeOut"
          (appInView)="reveal('footer')"
        >
          <div class="footer-brand">
            <app-logo subtitle="Boutique OkokTinent" [onDark]="true" />
            <p>Okok du campus, servi chaud à l’ENSPY. Commande visiteur ouverte, sans compte obligatoire.</p>
          </div>
          <div>
            <strong>Horaires</strong>
            <p>Mardi 12h–14h</p>
            <p>Jeudi 12h–14h</p>
            <p>Retrait à Polytechnique</p>
          </div>
          <div>
            <strong>Zones</strong>
            @for (z of zones(); track z.id_zone) {
              <p>{{ z.nom_zone }} · {{ z.tarif_fcfa }} FCFA</p>
            }
          </div>
          <div>
            <strong>Liens</strong>
            <a routerLink="/catalogue">La carte</a>
            <a routerLink="/panier">Panier</a>
            <a routerLink="/commandes">Suivre une commande</a>
            <a routerLink="/connexion">Connexion</a>
            <a routerLink="/confidentialite">Confidentialité</a>
          </div>
        </div>
        <div class="band-inner footer-base">
          <p>ENSPY · Yaoundé</p>
          <p class="credit">Photos des plats : Minette Lontsie et contributeurs Wikimedia Commons, CC BY-SA. Portrait du livreur : image générée pour OkokTinent.</p>
        </div>
      </footer>
      </main>
    </div>
  `,
})
export class HomePage implements AfterViewInit {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  @ViewChild('navBar') private navBar?: ElementRef<HTMLElement>;
  readonly loading = signal(true);
  readonly error = signal('');
  readonly produits = signal<Produit[]>([]);
  readonly promos = signal<Promotion[]>([]);
  readonly zones = signal<Zone[]>([]);
  readonly fcfa = fcfa;
  readonly motifIndispo = motifIndispo;
  readonly activeNav = signal('');
  readonly navHover = signal('');
  readonly headSolid = signal(false);
  readonly pillX = signal(0);
  readonly pillW = signal(0);
  readonly pillReady = signal(false);
  readonly pillInstant = signal(false);
  readonly seen = signal<Record<string, boolean>>({});

  readonly easeOut: Transition = { duration: 0.5, ease: [0.22, 1, 0.36, 1] };
  readonly spring: Transition = { type: 'spring', stiffness: 420, damping: 28 };
  readonly headIn: Transition = { duration: 0.45, ease: [0.22, 1, 0.36, 1] };
  readonly visualIn: Transition = { duration: 0.62, delay: 0.12, ease: [0.22, 1, 0.36, 1] };
  readonly statZonesIn: Transition = { duration: 0.45, delay: 0.42, ease: [0.22, 1, 0.36, 1] };
  readonly statMidisIn: Transition = { duration: 0.45, delay: 0.5, ease: [0.22, 1, 0.36, 1] };
  readonly bubbleHoursIn: Transition = { duration: 0.45, delay: 0.28, ease: [0.22, 1, 0.36, 1] };
  readonly bubbleMenuIn: Transition = { duration: 0.45, delay: 0.36, ease: [0.22, 1, 0.36, 1] };
  readonly bubblePlaceIn: Transition = { duration: 0.45, delay: 0.44, ease: [0.22, 1, 0.36, 1] };
  readonly hidden: TargetAndTransition = { opacity: 0, y: 22 };
  readonly shown: TargetAndTransition = { opacity: 1, y: 0, x: 0 };
  readonly fromLeft: TargetAndTransition = { opacity: 0, x: -28 };
  readonly fromRight: TargetAndTransition = { opacity: 0, x: 28 };
  readonly hoverBtn: TargetAndTransition = { scale: 1.03 };
  readonly hoverLift: TargetAndTransition = { y: -4 };
  readonly hoverTile: TargetAndTransition = { y: -8, scale: 1.015 };
  readonly hoverCard: TargetAndTransition = { y: -8 };
  readonly hoverBubble: TargetAndTransition = { y: -7, scale: 1.03 };
  readonly hoverStat: TargetAndTransition = { scale: 1.08 };
  readonly tapPress: TargetAndTransition = { scale: 0.97 };
  readonly heroStagger: Variants = {
    hidden: {},
    show: { transition: { staggerChildren: 0.1, delayChildren: 0.06 } },
  };
  readonly fadeUp: Variants = {
    hidden: { opacity: 0, y: 18 },
    show: { opacity: 1, y: 0 },
  };

  constructor() {
    void this.load();
  }

  ngAfterViewInit(): void {
    this.syncNav();
  }

  @HostListener('window:scroll')
  syncNav(): void {
    this.headSolid.set(window.scrollY > 12);
    const ids = ['campus', 'service', 'maison'] as const;
    const mark = window.scrollY + 120;
    for (const id of ids) {
      const el = document.getElementById(id);
      if (el && el.offsetTop <= mark) {
        this.activeNav.set(id);
        this.syncPill();
        return;
      }
    }
    this.activeNav.set('');
    this.syncPill();
  }

  @HostListener('window:resize')
  syncPill(): void {
    const id = this.navPill();
    const nav = this.navBar?.nativeElement;
    if (!nav || !id) {
      this.pillReady.set(false);
      return;
    }
    const link = nav.querySelector<HTMLElement>(`[data-nav="${id}"]`);
    if (!link) {
      this.pillReady.set(false);
      return;
    }
    const firstShow = !this.pillReady();
    if (firstShow) this.pillInstant.set(true);
    this.pillX.set(link.offsetLeft);
    this.pillW.set(link.offsetWidth);
    this.pillReady.set(true);
    if (firstShow) {
      requestAnimationFrame(() => this.pillInstant.set(false));
    }
  }

  navPill(): string {
    return this.navHover() || this.activeNav();
  }

  hoverNav(id: string): void {
    this.navHover.set(id);
    this.syncPill();
  }

  leaveNav(): void {
    this.navHover.set('');
    this.syncPill();
  }

  goNav(id: string): void {
    this.activeNav.set(id);
    this.syncPill();
  }

  promoLabel(promo: Promotion): string {
    return `${promo.valeur} ${promo.type_reduction === 'POURCENTAGE' ? '%' : 'FCFA'}`;
  }

  carteProduits(): Produit[] {
    return this.produits().slice(0, 5);
  }

  soldOut(p: Produit): boolean {
    return indisponible(p.statut_publication, p.stock_disponible);
  }

  zoneTitre(): string {
    const noms = this.zones().map((z) => z.nom_zone).filter(Boolean);
    return noms.length ? `${noms.join(', ')}.` : 'Livraison sur le campus.';
  }

  reveal(id: string): void {
    this.seen.update((cur) => (cur[id] ? cur : { ...cur, [id]: true }));
  }

  show(id: string): TargetAndTransition {
    if (this.seen()[id]) return this.shown;
    if (id === 'maison-photo' || id === 'table-copy' || id === 'promo-copy' || id === 'campus-copy') {
      return this.fromLeft;
    }
    if (id === 'maison-copy' || id === 'table-photo' || id === 'promo-photo' || id === 'campus-photo') {
      return this.fromRight;
    }
    return this.hidden;
  }

  tileIn(index: number): Transition {
    return { duration: 0.46, delay: index * 0.06, ease: [0.22, 1, 0.36, 1] };
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const [produits, promos, zones] = await Promise.all([
        this.api.produits(),
        this.api.promotions(),
        this.api.zones(),
      ]);
      this.produits.set(produits.data);
      this.promos.set(promos.data.filter((p) => p.statut === 'ACTIVE'));
      this.zones.set(zones.data.filter((z) => z.active));
    } catch (err) {
      this.produits.set([]);
      this.promos.set([]);
      this.zones.set([]);
      this.error.set(detailOf(err, 'Impossible de charger la carte de l’okok.'));
    } finally {
      this.loading.set(false);
    }
  }
}
