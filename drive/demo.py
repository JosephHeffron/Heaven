import io

from django.conf import settings
from PIL import Image

from drive import actions, storage


def fill(people):
    storage.prepare(settings.DATA_DIR)
    alice = people["Alice"]
    christmas = actions.new_folder(None, None, "Christmas", alice)
    picture = io.BytesIO()
    Image.linear_gradient("L").resize((1200, 900)).save(picture, "JPEG")
    for owner, folder, name, data in [
        (None, christmas, "tree.jpg", picture.getvalue()),
        (None, None, "Emergency numbers.txt", b"Call me first.\n"),
        (alice, None, "Diary.txt", b"Only mine.\n"),
    ]:
        upload = actions.start(alice, owner, folder, name, len(data))
        actions.write(upload, 0, len(data), io.BytesIO(data).read)
        actions.finish(upload)
