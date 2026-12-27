from django.urls import path
from okok_common.audit_views import vue_journal_audit

from .models import JournalAudit

from .views import (
    InternalPaiementByCommandeView,
    InternalPaiementRefundView,
    PaiementDetailView,
    PaiementEncaisserEspecesView,
    PaiementModeView,
    PaiementRembourserAdminView,
    PaiementsView,
    RemboursementsAdminView,
    RemboursementTraiterAdminView,
    WebhookMoMoView,
    WebhookOmView,
)

urlpatterns = [
    path("paiements/audit", vue_journal_audit(JournalAudit, tag="Paiements", service="paiement").as_view(), name="journal-audit"),
    path("paiements", PaiementsView.as_view(), name="paiements"),
    path("paiements/mode", PaiementModeView.as_view(), name="paiements-mode"),
    path("paiements/remboursements", RemboursementsAdminView.as_view(), name="remboursements-admin"),
    path("paiements/remboursements/<uuid:id_remboursement>/traiter", RemboursementTraiterAdminView.as_view(), name="remboursement-traiter"),
    path("paiements/<uuid:id_paiement>", PaiementDetailView.as_view(), name="paiement-detail"),
    path("paiements/<uuid:id_paiement>/encaisser-especes", PaiementEncaisserEspecesView.as_view(), name="paiement-especes"),
    path("paiements/<uuid:id_paiement>/rembourser", PaiementRembourserAdminView.as_view(), name="paiement-rembourser"),
    path("webhooks/momo", WebhookMoMoView.as_view(), name="webhook-momo"),
    path("webhooks/om", WebhookOmView.as_view(), name="webhook-om"),
]

internal_urlpatterns = [
    path("paiements/refund", InternalPaiementRefundView.as_view(), name="internal-paiements-refund"),
    path("paiements/by-commande/<uuid:id_commande>", InternalPaiementByCommandeView.as_view(), name="internal-paiements-by-cmd"),
]
