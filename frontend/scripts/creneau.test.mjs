import assert from 'node:assert/strict';
import test from 'node:test';

const JOURS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'];

function labelJour(jour) {
  if (jour == null || jour < 0 || jour > 6) return '';
  return JOURS[jour];
}

function motifIndispo(statut, stock) {
  if (statut !== 'PUBLIE') return 'Indisponible';
  if (stock <= 0) return 'Épuisé';
  return '';
}

test('jour_semaine 1 est mardi, 3 est jeudi', () => {
  assert.equal(labelJour(1), 'Mardi');
  assert.equal(labelJour(3), 'Jeudi');
  assert.notEqual(labelJour(1), 'Lundi');
});

test('un plat non publié n’est pas annoncé épuisé', () => {
  assert.equal(motifIndispo('INDISPONIBLE', 64), 'Indisponible');
  assert.equal(motifIndispo('PUBLIE', 0), 'Épuisé');
  assert.equal(motifIndispo('PUBLIE', 4), '');
});
