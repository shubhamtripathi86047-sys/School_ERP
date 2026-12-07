import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from erp.face_recognition import DETECTOR_FILE, LOCAL_CONFIG, RECOGNIZER_FILE


ASSETS = (
    ("face_detection_yunet", DETECTOR_FILE, 232589,
     "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    ("face_recognition_sface", RECOGNIZER_FILE, 38696353,
     "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"),
)
BASE_URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


class Command(BaseCommand):
    help = "Install the OpenCV Zoo face attendance models and initialize the local development encryption key."

    def handle(self, *args, **options):
        try:
            from cryptography.fernet import Fernet
        except ImportError as error:
            raise CommandError("Install requirements-face.txt first.") from error

        directory = Path(settings.FACE_ATTENDANCE_MODEL_DIR)
        directory.mkdir(parents=True, exist_ok=True)
        for model, name, size, sha256 in ASSETS:
            destination = directory / name
            if destination.is_file():
                with destination.open("rb") as file:
                    if digest(file) == sha256:
                        continue
            temporary = None
            try:
                with urlopen(f"{BASE_URL}/{model}/{name}", timeout=30) as response:
                    data = response.read(size + 1)
                if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
                    raise CommandError(f"Checksum mismatch for {name}.")
                with NamedTemporaryFile(dir=directory, delete=False) as file:
                    temporary = Path(file.name)
                    file.write(data)
                temporary.replace(destination)
            except (OSError, URLError) as error:
                raise CommandError(f"Could not install {name}: {error}") from error
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        if settings.DEBUG and not settings.FACE_ATTENDANCE_KEY:
            LOCAL_CONFIG.mkdir(parents=True, exist_ok=True)
            try:
                with (LOCAL_CONFIG / "encryption.key").open("xb") as file:
                    file.write(Fernet.generate_key())
            except FileExistsError:
                pass
        self.stdout.write(self.style.SUCCESS("Face attendance models are ready."))
