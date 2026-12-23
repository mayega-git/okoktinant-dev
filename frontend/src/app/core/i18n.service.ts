import { Injectable, signal } from '@angular/core';
import { Lang } from './models';

const DICT: Record<Lang, Record<string, string>> = {
  fr: {
    brand: 'OkokTinent',
    tagline: 'Okok chaud, livré sur le campus',
    catalog: 'Catalogue',
    cart: 'Panier',
    orders: 'Commandes',
    account: 'Compte',
    login: 'Se connecter',
    register: 'Créer un compte',
    logout: 'Se déconnecter',
    add: 'Ajouter',
    checkout: 'Passer la commande',
    pay: 'Payer',
    track: 'Suivre',
    demo: 'Mode démo',
    empty: 'Rien à afficher pour le moment.',
    loading: 'Chargement…',
    unavailable: 'Indisponible',
    search: 'Rechercher un plat',
    homeLead: 'Feuilles conditionnées et okok cuisiné, préparés à Polytechnique et remis sur créneau.',
    seeMenu: 'Voir le menu',
    total: 'Total',
    delivery: 'Livraison',
    pickup: 'Retrait',
  },
  en: {
    brand: 'OkokTinent',
    tagline: 'Hot okok, delivered on campus',
    catalog: 'Catalog',
    cart: 'Cart',
    orders: 'Orders',
    account: 'Account',
    login: 'Sign in',
    register: 'Create account',
    logout: 'Sign out',
    add: 'Add',
    checkout: 'Place order',
    pay: 'Pay',
    track: 'Track',
    demo: 'Demo mode',
    empty: 'Nothing to show yet.',
    loading: 'Loading…',
    unavailable: 'Unavailable',
    search: 'Search a dish',
    homeLead: 'Packed leaves and cooked okok, prepared at Polytechnique and handed over on a slot.',
    seeMenu: 'See the menu',
    total: 'Total',
    delivery: 'Delivery',
    pickup: 'Pickup',
  },
};

@Injectable({ providedIn: 'root' })
export class I18nService {
  // Interface en français ; la traduction est laissée au navigateur.
  readonly lang = signal<Lang>('fr');

  constructor() {
    localStorage.removeItem('okok_lang');
  }

  t(key: string): string {
    return DICT[this.lang()][key] ?? DICT.fr[key] ?? key;
  }

  setLang(lang: Lang): void {
    this.lang.set(lang);
    localStorage.setItem('okok_lang', lang);
  }
}
