"""Copie des images sur S3 et restauration quand le fichier manque sur le disque (S3 simule)."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from okok_common import media

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 32  # image factice : refusee depuis le reencodage (R13)


def _vraie_png() -> bytes:
    from io import BytesIO

    from PIL import Image

    sortie = BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(sortie, "PNG")
    return sortie.getvalue()


class FakeS3:
    def __init__(self, fail=False):
        self.objects, self.fail = {}, fail

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        if self.fail:
            raise RuntimeError("S3 indisponible")
        self.objects[(bucket, key)] = Path(path).read_bytes()

    def download_file(self, bucket, key, path):
        if (bucket, key) not in self.objects:
            raise RuntimeError("404")
        Path(path).write_bytes(self.objects[(bucket, key)])

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


class MediaS3Tests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for p in (override_settings(MEDIA_ROOT=self.dir.name), patch.dict(os.environ, {"MEDIA_S3_BUCKET": "b"})):
            p.enable() if hasattr(p, "enable") else p.start()
            self.addCleanup(p.disable if hasattr(p, "disable") else p.stop)
        self.s3 = FakeS3()
        p = patch.object(media, "_s3_client", return_value=self.s3)
        p.start()
        self.addCleanup(p.stop)

    def _store(self):
        return media.store_image(SimpleUploadedFile("a.png", _vraie_png()), url_prefix="/media/produits")

    def test_upload_is_copied_to_s3(self):
        name = self._store().rsplit("/", 1)[1]
        self.assertEqual(self.s3.objects[("b", f"media/produits/{name}")], Path(self.dir.name, name).read_bytes())

    def test_s3_failure_does_not_block_the_upload(self):
        self.s3.fail = True
        name = self._store().rsplit("/", 1)[1]
        self.assertTrue(Path(self.dir.name, name).exists())

    def test_missing_file_is_restored_and_served(self):
        url = self._store()
        local = Path(self.dir.name, url.rsplit("/", 1)[1])
        contenu = local.read_bytes()
        local.unlink()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), contenu)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(local.stat().st_mode & 0o777, 0o644)

    def test_unknown_image_is_404_and_leaves_nothing(self):
        self.assertEqual(self.client.get(f"/media/produits/{'0' * 32}.png").status_code, 404)
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_delete_removes_the_s3_copy(self):
        media.delete_image(self._store(), url_prefix="/media/produits")
        self.assertEqual(self.s3.objects, {})

    def test_backup_all_sends_existing_files(self):
        name = "1" * 32 + ".jpg"
        Path(self.dir.name, name).write_bytes(b"old")
        self.assertEqual(media.backup_all(url_prefix="/media/produits"), (1, 0))
        self.assertIn(("b", f"media/produits/{name}"), self.s3.objects)

    def test_disabled_without_bucket(self):
        with patch.dict(os.environ, {"MEDIA_S3_BUCKET": ""}):
            self._store()
            self.assertEqual(self.client.get(f"/media/produits/{'0' * 32}.png").status_code, 404)
        self.assertEqual(self.s3.objects, {})
