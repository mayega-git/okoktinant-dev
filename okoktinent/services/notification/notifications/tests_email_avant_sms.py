"""Un message prevu en SMS part par e-mail quand le compte du destinataire a une adresse."""
import uuid
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings

from notifications.models import Notification
from notifications.services import process_domain_event

_SMTP = {
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "EMAIL_HOST_USER": "expediteur@example.com",
    "EMAIL_HOST_PASSWORD": "x",
}


def _evt(id_user: str = "", canal: str = "SMS") -> dict:
    return {
        "id_evenement_source": f"cmd-paid:{uuid.uuid4()}",
        "code_evenement": "COMMANDE_CONFIRMEE",
        "id_utilisateur_ref": id_user,
        "canal": canal,
        "contact_destinataire": "+237690000111",
        "langue": "fr",
        "variables": {"reference": "OKK-1", "pin": "4821"},
    }


@override_settings(EMAIL_AVANT_SMS=True, AUTH_INTERNAL_URL="http://auth.test/internal", **_SMTP)
@patch.dict("os.environ", {"EMAIL_PROVIDER": "SMTP"})
class EmailAvantSmsTests(TestCase):
    def test_compte_avec_email_recoit_le_code_par_email(self):
        uid = str(uuid.uuid4())
        with patch("notifications.services.call_internal_service", return_value=(200, {"email": "client@example.com"})) as appel:
            notif = process_domain_event(_evt(uid))
        appel.assert_called_once()
        self.assertEqual(appel.call_args.args[0], f"http://auth.test/internal/users/{uid}")
        self.assertEqual(notif.canal, "EMAIL")
        self.assertEqual(notif.contact_destinataire, "client@example.com")
        self.assertEqual(notif.statut_envoi, Notification.StatutEnvoi.ENVOYEE)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["client@example.com"])
        self.assertIn("4821", mail.outbox[0].body)

    def test_compte_sans_email_garde_le_sms(self):
        with patch("notifications.services.call_internal_service", return_value=(200, {"email": ""})):
            notif = process_domain_event(_evt(str(uuid.uuid4())))
        self.assertEqual((notif.canal, notif.contact_destinataire), ("SMS", "+237690000111"))
        self.assertEqual(len(mail.outbox), 0)

    def test_email_invalide_garde_le_sms(self):
        with patch("notifications.services.call_internal_service", return_value=(200, {"email": "pas-une-adresse"})):
            notif = process_domain_event(_evt(str(uuid.uuid4())))
        self.assertEqual(notif.canal, "SMS")

    def test_visiteur_sans_compte_garde_le_sms_sans_appel_auth(self):
        with patch("notifications.services.call_internal_service") as appel:
            notif = process_domain_event(_evt(""))
        appel.assert_not_called()
        self.assertEqual(notif.canal, "SMS")

    def test_auth_injoignable_ou_compte_inconnu_garde_le_sms(self):
        for code in (503, 404):
            with patch("notifications.services.call_internal_service", return_value=(code, {})):
                notif = process_domain_event(_evt(str(uuid.uuid4())))
            self.assertEqual(notif.canal, "SMS")

    def test_canaux_autres_que_sms_inchanges(self):
        with patch("notifications.services.call_internal_service") as appel:
            notif = process_domain_event(_evt(str(uuid.uuid4()), canal="IN_APP"))
        appel.assert_not_called()
        self.assertEqual(notif.canal, "IN_APP")

    @override_settings(EMAIL_AVANT_SMS=False)
    def test_desactive_garde_le_sms(self):
        with patch("notifications.services.call_internal_service") as appel:
            notif = process_domain_event(_evt(str(uuid.uuid4())))
        appel.assert_not_called()
        self.assertEqual(notif.canal, "SMS")
