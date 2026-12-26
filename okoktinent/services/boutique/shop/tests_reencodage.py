"""R13 : les images envoyees sont decodees puis reencodees, sans metadonnees ni contenu cache."""
import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, override_settings
from PIL import Image

from okok_common import media
from okok_common.exceptions import UnprocessableProblem
from shop.tests_media import PNG_ENDOMMAGEE


def _jpeg_avec_gps() -> bytes:
    img = Image.new("RGB", (40, 20), (10, 120, 200))
    exif = Image.Exif()
    exif[0x010F] = "Fabricant"  # Make
    exif[0x0112] = 6  # Orientation : rotation de 90 degres
    exif[0x8825] = {1: "N", 2: (4.0, 3.0, 0.0), 3: "E", 4: (9.0, 42.0, 0.0)}  # GPS (Douala)
    sortie = BytesIO()
    img.save(sortie, "JPEG", exif=exif, comment=b"commentaire prive")
    return sortie.getvalue()


class ReencodageTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        ctx = override_settings(MEDIA_ROOT=self.dir, MEDIA_S3_BUCKET="")
        ctx.enable()
        self.addCleanup(ctx.disable)

    def _stocker(self, nom, contenu):
        url = media.store_image(SimpleUploadedFile(nom, contenu), url_prefix="/media/produits")
        with default_storage.open(url.rsplit("/", 1)[1]) as f:
            return f.read()

    def test_exif_et_gps_retires_orientation_appliquee(self):
        original = _jpeg_avec_gps()
        self.assertTrue(Image.open(BytesIO(original)).getexif())
        stocke = self._stocker("photo.jpg", original)
        img = Image.open(BytesIO(stocke))
        self.assertEqual(img.format, "JPEG")
        self.assertFalse(img.getexif())
        self.assertNotIn(b"commentaire prive", stocke)
        self.assertNotIn(b"Fabricant", stocke)
        self.assertEqual(img.size, (20, 40))  # rotation appliquee avant de retirer l'EXIF

    def test_contenu_cache_apres_l_image_retire(self):
        sortie = BytesIO()
        Image.new("RGB", (8, 8)).save(sortie, "PNG")
        stocke = self._stocker("p.png", sortie.getvalue() + b"<?php system($_GET['c']); ?>")
        self.assertNotIn(b"<?php", stocke)
        self.assertEqual(Image.open(BytesIO(stocke)).format, "PNG")

    def test_grande_image_reduite(self):
        sortie = BytesIO()
        Image.new("RGB", (4000, 1000)).save(sortie, "WEBP")
        img = Image.open(BytesIO(self._stocker("w.webp", sortie.getvalue())))
        self.assertEqual((img.format, max(img.size)), ("WEBP", media.MAX_IMAGE_COTE))

    def test_refus(self):
        sortie = BytesIO()
        Image.new("RGB", (8, 8)).save(sortie, "GIF")
        fausse_png = b"\x89PNG\r\n\x1a\n" + sortie.getvalue()  # signature PNG, contenu GIF
        for contenu in (PNG_ENDOMMAGEE, fausse_png, b"\xff\xd8\xff" + b"0" * 64):
            with self.assertRaises(UnprocessableProblem):
                self._stocker("x.png", contenu)
        self.assertEqual(default_storage.listdir("")[1], [])

    def test_bombe_de_decompression_refusee(self):
        sortie = BytesIO()
        Image.new("1", (9000, 9000)).save(sortie, "PNG")  # 81 Mpx, quelques Ko seulement
        self.assertLess(len(sortie.getvalue()), media.MAX_IMAGE_BYTES)
        with self.assertRaises(UnprocessableProblem):
            self._stocker("b.png", sortie.getvalue())
