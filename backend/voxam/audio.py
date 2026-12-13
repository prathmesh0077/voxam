import logging
import re
import struct
from dataclasses import dataclass

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse

from .api import bad, missing, required, token, user
from .database import execute, row, scalar

router = APIRouter(prefix="/api/turns")
log = logging.getLogger(__name__)


@dataclass
class Recording:
    key: str
    duration_ms: int


def wav_header(template, size):
    header = bytearray(template[:44])
    struct.pack_into("<I", header, 4, 36 + size)
    struct.pack_into("<I", header, 40, size)
    return bytes(header)


def stream_file(path, start=0, count=None):
    with path.open("rb") as stream:
        stream.seek(start)
        while count is None or count > 0:
            chunk = stream.read(8192 if count is None else min(8192, count))
            if not chunk:
                break
            yield chunk
            if count is not None:
                count -= len(chunk)


class Audio:
    def __init__(self, materials):
        self.path = materials.path

    def validate(self, wav):
        if len(wav) <= 44 or len(wav) > 640044 or len(wav) % 2:
            raise bad("Invalid audio size.")
        riff, length, wave, fmt, fmt_size, audio_fmt, channels, rate, _, _, bits, data, size = struct.unpack(
            "<4sI4s4sIHHIIHH4sI", wav[:44])
        if (riff, wave, fmt, data, fmt_size, audio_fmt, channels, rate, bits, length, size) != (
                b"RIFF", b"WAVE", b"fmt ", b"data", 16, 1, 1, 16000, 16, len(wav) - 8, len(wav) - 44):
            raise bad("Invalid WAV recording.")

    def store(self, content):
        key = token(20)
        with self.path(key).open("xb") as stream:
            stream.write(content)
        return key

    def read(self, key):
        return self.path(key).read_bytes()

    def delete(self, key):
        self.path(key).unlink(missing_ok=True)

    def cleanup(self, keys):
        for key in keys:
            try:
                self.delete(key)
            except OSError:
                log.warning("Unable to clean up a recording fragment", exc_info=True)

    def parts(self, db, turn):
        return execute(db, "select storage_key from audio_part where turn_id=? order by sequence", turn).scalars().all()

    def header(self, parts):
        size = sum(self.path(key).stat().st_size - 44 for key in parts)
        with self.path(parts[0]).open("rb") as stream:
            return wav_header(stream.read(44), size)

    def wave(self, parts, header):
        yield header
        for key in parts:
            yield from stream_file(self.path(key), 44)

    def discard_parts(self, db, turn):
        parts = self.parts(db, turn)
        execute(db, "delete from audio_part where turn_id=?", turn)
        db.info["after_commit"].append(lambda: self.cleanup(parts))

    def consolidate(self, db, turn):
        parts = self.parts(db, turn)
        if not parts:
            return None
        key = token(20)
        db.info["after_rollback"].append(lambda: self.cleanup([key]))
        header = self.header(parts)
        with self.path(key).open("xb") as stream:
            stream.writelines(self.wave(parts, header))
        self.discard_parts(db, turn)
        return Recording(key, struct.unpack_from("<I", header, 40)[0] * 1000 // 32000)


@router.get("/{id}/question-audio")
def question(id: int, request: Request):
    who = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        key = required(scalar(db, """
            select t.question_audio_key from turn t join attempt a on a.id=t.attempt_id
            join evaluation e on e.id=a.evaluation_id join membership m on m.class_id=e.class_id and m.student_id=a.student_id
            join classroom c on c.id=e.class_id
            where t.id=? and a.student_id=? and c.deleted_at is null and t.question_audio_key is not null
        """, id, who.id))
    return Response(request.app.state.audio.read(key), media_type="audio/wav")


@router.get("/{id}/answer-audio")
def answer(id: int, request: Request):
    who = user(request, "STUDENT", "TEACHER")
    audio = request.app.state.audio
    with request.app.state.db.begin() as db:
        turn = required(row(db, """
            select t.answer_audio_key from turn t join attempt a on a.id=t.attempt_id
            join evaluation e on e.id=a.evaluation_id join classroom c on c.id=e.class_id
            where t.id=:turn and c.deleted_at is null and (
              (:teacher and c.teacher_id=:viewer and a.state in ('EVALUATED','FINALIZED','INTERRUPTED'))
              or (not :teacher and a.student_id=:viewer and exists (
                  select 1 from membership m where m.class_id=c.id and m.student_id=:viewer)))
        """, turn=id, teacher=who.role == "TEACHER", viewer=who.id))
        key = turn["answer_audio_key"]
        if key is None:
            parts = audio.parts(db, id)
            if not parts:
                raise missing()
            header = audio.header(parts)
            length = struct.unpack_from("<I", header, 40)[0] + 44
            return StreamingResponse(audio.wave(parts, header), media_type="audio/wav", headers={"Content-Length": str(length)})
    path = audio.path(key)
    size = path.stat().st_size
    requested = request.headers.get("Range")
    headers = {"Accept-Ranges": "bytes", "Content-Length": str(size)}
    if requested is None:
        return StreamingResponse(stream_file(path), media_type="audio/wav", headers=headers)
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", requested)
    if match and (match[1] or match[2]) and len(match[1]) <= 19 and len(match[2]) <= 19:
        start = int(match[1]) if match[1] else max(0, size - int(match[2]))
        end = min(size - 1, int(match[2])) if match[1] and match[2] else size - 1
        if start <= end:
            length = end - start + 1
            headers.update({"Content-Length": str(length), "Content-Range": f"bytes {start}-{end}/{size}"})
            return StreamingResponse(stream_file(path, start, length), status_code=206, media_type="audio/wav", headers=headers)
    return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
