import logging
from io import BytesIO

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from PIL import Image, UnidentifiedImageError

from .api import bad, missing, required, token, user
from .database import row, scalar
from .identity import USER_COLUMNS, User
from .materials import KEY

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)
AVATARS = {"fern", "sunbird", "orca", "fox", "moth", "frog"}


def normalize(photo):
    if not photo.size or photo.size > 5 * 1024 * 1024:
        raise bad("Choose a PNG, JPG, or WebP photo up to 5 MB.")
    try:
        with Image.open(photo.file, formats=["PNG", "JPEG", "WEBP"]) as image:
            width, height = image.size
            if not (1 <= width <= 4096 and 1 <= height <= 4096):
                raise bad("Choose a photo no larger than 4096 × 4096 pixels.")
            side = min(width, height)
            x, y = (width - side) // 2, (height - side) // 2
            square = image.convert("RGBA").resize((256, 256), Image.Resampling.BICUBIC, box=(x, y, x + side, y + side))
            with BytesIO() as result:
                square.save(result, "PNG")
                return result.getvalue()
    except UnidentifiedImageError:
        raise bad("Choose a valid PNG, JPG, or WebP photo.") from None
    except Image.DecompressionBombError:
        raise bad("Choose a photo no larger than 4096 × 4096 pixels.") from None
    except (OSError, ValueError, IndexError):
        raise bad("This photo could not be read. Choose another image.") from None


def photo_path(request, key):
    if not KEY.fullmatch(key):
        raise missing()
    return request.app.state.materials.root / "profile-photos" / f"{key}.png"


def unlink(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("Unable to clean up a replaced profile photo", exc_info=True)


@router.put("/profile")
def update(request: Request, choice: str = Form(), avatarId: str | None = Form(None), photo: UploadFile | None = File(None)):
    account = user(request, "STUDENT", "TEACHER")
    valid = ((choice == "initial" and avatarId is None and photo is None)
             or (choice == "illustration" and avatarId in AVATARS and photo is None)
             or (choice == "photo" and avatarId is None and photo is not None))
    if not valid:
        raise bad("Choose an initial, an illustration, or a photo.")
    image = normalize(photo) if photo is not None else None
    with request.app.state.db.begin() as db:
        previous = scalar(db, "select photo_key from account where id=? for update", account.id)
        replacement = None
        if previous:
            db.info["after_commit"].append(lambda: unlink(photo_path(request, previous)))
        if image is not None:
            replacement = token(20)
            path = photo_path(request, replacement)
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as stream:
                db.info["after_rollback"].append(lambda: unlink(path))
                stream.write(image)
        result = row(db, f"update account set avatar_id=?,photo_key=? where id=? returning {USER_COLUMNS}",
                     avatarId, replacement, account.id)
    return User.model_validate(result).model_dump(by_alias=True)


@router.get("/profiles/{id}/photo")
def photo(id: int, request: Request):
    viewer = user(request)
    with request.app.state.db.begin() as db:
        key = required(scalar(db, """
            select a.photo_key from account a
            where a.id=:id and a.photo_key is not null and (
                a.id=:viewer or :admin or
                exists (select 1 from classroom c join membership m on m.class_id=c.id
                        where c.deleted_at is null and ((c.teacher_id=a.id and m.student_id=:viewer)
                           or (c.teacher_id=:viewer and m.student_id=a.id))) or
                exists (select 1 from attempt v join evaluation e on e.id=v.evaluation_id
                        join classroom c on c.id=e.class_id
                        where v.student_id=a.id and c.teacher_id=:viewer and c.deleted_at is null) or
                exists (select 1 from mark_revision r join attempt v on v.id=r.attempt_id
                        join evaluation e on e.id=v.evaluation_id join classroom c on c.id=e.class_id
                        where r.teacher_id=a.id and c.teacher_id=:viewer and c.deleted_at is null))
        """, id=id, viewer=viewer.id, admin=viewer.role == "ADMIN"))
    try:
        data = photo_path(request, key).read_bytes()
    except OSError:
        raise missing() from None
    return Response(data, media_type="image/png", headers={"X-Content-Type-Options": "nosniff"})
