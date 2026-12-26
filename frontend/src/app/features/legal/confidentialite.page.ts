import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

/**
 * Information sur les donnees personnelles (R47).
 * BROUILLON a faire valider par la cellule Analyse. Toute modification du texte doit s'accompagner
 * d'une nouvelle valeur de POLITIQUE_CONFIDENTIALITE_VERSION (service auth) et de VERSION ci-dessous.
 */
export const VERSION_POLITIQUE = '2026-12-v1';

@Component({
  selector: 'app-confidentialite-page',
  imports: [RouterLink],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Données personnelles</p>
        <h1>Confidentialité</h1>
        <p class="muted">Version {{ version }}. Texte provisoire, en cours de validation.</p>
      </div>
      <div class="stack">
        <section class="card stack">
          <h2>Ce que nous collectons et pourquoi</h2>
          <p>
            <strong>Pour votre compte</strong> : nom, prénom, téléphone, e-mail, adresse (facultative), photo (facultative),
            mot de passe (gardé uniquement sous forme chiffrée irréversible). Ils servent à vous connecter et à vous envoyer
            vos codes de vérification.
          </p>
          <p>
            <strong>Pour une commande, avec ou sans compte</strong> : nom et téléphone du destinataire, adresse et repère de
            livraison, contenu de la commande, mode et statut du paiement. Ils servent à préparer, payer et livrer la commande.
          </p>
          <p>
            <strong>Pour la sécurité</strong> : un journal des connexions et actions sensibles (date, adresse IP), pour détecter
            les abus et les tentatives d'accès frauduleuses.
          </p>
          <p><strong>Vos avis</strong> sur les plats, si vous en publiez.</p>
        </section>
        <section class="card stack">
          <h2>Qui y a accès</h2>
          <p>
            L'équipe OkokTinent (administrateurs) ; le livreur de votre commande (nom, téléphone, adresse de livraison) ;
            le fournisseur des plats (contenu de la commande, sans votre téléphone).
          </p>
          <p>
            Prestataires techniques : l'hébergeur des serveurs, le service d'envoi des e-mails et SMS. Votre navigateur charge
            aussi les polices de caractères depuis Google Fonts et les fonds de carte depuis OpenStreetMap, qui reçoivent
            alors votre adresse IP.
          </p>
          <p>Vos données ne sont ni vendues ni utilisées pour de la publicité.</p>
        </section>
        <section class="card stack">
          <h2>Vos droits</h2>
          <p>Depuis la page <a routerLink="/compte">Mon compte</a>, vous pouvez :</p>
          <p>· consulter et <strong>exporter</strong> vos données (bouton « Exporter mes données ») ;</p>
          <p>· les <strong>corriger</strong> (modifier le profil) ;</p>
          <p>· <strong>supprimer</strong> votre compte, s'il n'a pas de commande en cours.</p>
          <p class="tiny">Durées de conservation et contact du responsable du traitement : à compléter lors de la validation de ce texte.</p>
        </section>
      </div>
    </main>
  `,
})
export class ConfidentialitePage {
  readonly version = VERSION_POLITIQUE;
}
