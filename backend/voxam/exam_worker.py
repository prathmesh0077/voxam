import logging

from . import exam
from .api import java_strip
from .audio import wav_header
from .database import execute, row, rows
from .providers import Award, RateLimited

log = logging.getLogger(__name__)


def prefix(text, length):
    return text.encode("utf-16-le")[:length * 2].decode("utf-16-le", errors="ignore")


def answer_text(turn):
    return turn["answer_text"] if turn["answer_text"] is not None else turn["transcript"] or ""


class ExamWorker:
    def __init__(self, database, audio, materials, providers):
        self.database = database
        self.audio = audio
        self.materials = materials
        self.providers = providers

    def work(self):
        with self.database.begin() as db:
            turn = row(db, """
                select a.id as attempt_id,t.*,c.label,c.description,c.points as max_points,a.voice,a.live_interview
                from attempt a join lateral
                  (select * from turn where attempt_id=a.id order by position desc limit 1) t on true
                join criterion c on c.id=t.criterion_id
                where a.state in ('IN_PROGRESS','EXTENDED','CLOSING') and not a.stalled
                  and (a.retry_at is null or a.retry_at<=?)
                  and (a.rate_limit_until is null or a.rate_limit_until<=?)
                  and t.status in ('QUESTION','TTS','TRANSLATE','TRANSCRIBE','GRADE','SCORED')
                order by a.id limit 1
            """, exam.now(), exam.now())
        if turn is None:
            self.live_transcript()
            return
        attempt_id, id, stage = turn["attempt_id"], turn["id"], turn["status"]
        try:
            result = self.perform(turn)
            with self.database.begin() as db:
                attempt = exam.locked(db, attempt_id)
                latest = exam.latest(db, attempt)
                if latest.get("id") != id or latest.get("status") != stage:
                    return
                self.publish(db, attempt, turn, result)
                execute(db, """
                    update attempt set retry_at=null,rate_limit_until=null,stalled=false,
                      clock_at=case when state in ('IN_PROGRESS','EXTENDED') then coalesce(clock_at,?) else clock_at end
                    where id=?
                """, exam.now(), attempt_id)
                if stage in {"GRADE", "SCORED"} and attempt["state"] in exam.LIVE | {"CLOSING"}:
                    exam.advance(db, exam.locked(db, attempt_id))
        except Exception as error:
            log.warning("exam_work_failed attempt=%s turn=%s stage=%s type=%s",
                        attempt_id, id, stage, type(error).__name__)
            with self.database.begin() as db:
                attempt = exam.locked(db, attempt_id)
                latest = exam.latest(db, attempt)
                if latest.get("id") != id or latest.get("status") != stage:
                    return
                if isinstance(error, RateLimited):
                    if attempt["clock_at"] is not None:
                        exam.stop_clock(db, attempt, exam.now())
                    execute(db, "update attempt set rate_limit_until=?,retry_at=null,stalled=false where id=?",
                            exam.now() + error.retry_after_ms, attempt_id)
                elif stage == "TTS":
                    execute(db, "update turn set status='READY',audio_fallback=true where id=?", id)
                elif attempt["retry_at"] is None:
                    execute(db, "update attempt set retry_at=?,rate_limit_until=null where id=?", exam.now() + 2500, attempt_id)
                else:
                    execute(db, "update attempt set stalled=true where id=?", attempt_id)

    def perform(self, turn):
        id, attempt, stage = turn["id"], turn["attempt_id"], turn["status"]
        criterion = f"{turn['label']}\n{turn['description']}"
        if stage == "QUESTION":
            context = self.context(attempt, criterion, 6000)
            with self.database.begin() as db:
                past = rows(db, """
                    select question,answer_text,transcript from turn where attempt_id=? and status='SCORED'
                    order by position desc limit 2
                """, attempt)
            history = ""
            for previous in reversed(past):
                label = "Clarification requested" if turn["live_interview"] and exam.clarification_requested(previous) else "Answer"
                history += f"\nQuestion: {prefix(previous['question'] or '', 400)}\n{label}: {prefix(answer_text(previous), 500)}"
            return self.providers.question(context, criterion, history, turn["difficulty"], turn["language"])
        if stage == "TRANSLATE":
            return self.providers.translate(turn["question"], turn["target_language"])
        if stage == "TTS":
            return self.providers.synthesize(turn["question"], turn["language"])
        if stage == "TRANSCRIBE":
            incomplete = False
            try:
                self.transcribe_pending(self.fragments(id), False)
            except Exception:
                incomplete = True
                log.info("answer_transcription_incomplete turn=%s", id)
            text = " ".join(part["transcript"] for part in self.fragments(id) if java_strip(part["transcript"] or ""))
            return java_strip(text), incomplete
        if stage == "GRADE":
            transcript = answer_text(turn)
            if turn["live_interview"] and exam.clarification_requested(turn):
                return Award(0, "Student asked for the question to be clarified. No points awarded for this turn.", False)
            if not java_strip(transcript):
                return Award(0, "No intelligible answer was transcribed.", True)
            return self.providers.grade(criterion, turn["max_points"], turn["question"], prefix(transcript, 7500),
                                        self.context(attempt, criterion, 7500))
        return None

    def publish(self, db, attempt, turn, result):
        id, stage = turn["id"], turn["status"]
        after_question = "TTS" if turn["voice"] else "READY"
        if stage == "QUESTION":
            execute(db, "update turn set question=?,status=? where id=?", result, after_question, id)
        elif stage == "TRANSLATE":
            previous = turn["question_audio_key"]
            if previous is not None:
                db.info["after_commit"].append(lambda: self.audio.cleanup([previous]))
            execute(db, """
                update turn set question=?,language=?,status=?,target_language=null,question_audio_key=null,audio_fallback=false
                where id=?
            """, result, turn["target_language"], after_question, id)
        elif stage == "TTS":
            key = self.audio.store(result) if result else None
            if key:
                db.info["after_rollback"].append(lambda: self.audio.cleanup([key]))
            execute(db, "update turn set question_audio_key=?,status='READY' where id=?", key, id)
        elif stage == "TRANSCRIBE":
            text, incomplete = result
            recording = self.audio.consolidate(db, id)
            review = attempt["live_interview"] and attempt["state"] != "CLOSING"
            time_ms = exam.now()
            execute(db, """
                update turn set transcript=:raw,answer_text=coalesce(answer_text,:draft),
                  answer_audio_key=:audio,answer_duration_ms=:duration,stt_incomplete=:partial,status=:stage,
                  answer_id=coalesce(answer_id,gen_random_uuid()),review_until=:review_until,review_limit=:review_limit,
                  answer_submitted_at=case when :review then null else now() end where id=:id
            """, raw=text, draft=text, audio=recording.key if recording else None,
                duration=recording.duration_ms if recording else None, partial=incomplete,
                stage="REVIEW" if review else "GRADE", review=review, id=id,
                review_until=time_ms + exam.REVIEW_MS if review else None,
                review_limit=time_ms + exam.REVIEW_LIMIT_MS if review else None)
        elif stage == "GRADE":
            execute(db, "insert into evidence(turn_id,points,justification) values (?,?,?) on conflict do nothing",
                    id, result.points, result.justification)
            execute(db, """
                update turn set uncertainty=?,status='SCORED',answer_id=coalesce(answer_id,gen_random_uuid()),
                  answer_submitted_at=coalesce(answer_submitted_at,now()) where id=?
            """, result.uncertain or turn["stt_incomplete"], id)

    def context(self, attempt, topic, budget):
        with self.database.begin() as db:
            sources = rows(db, """
                select m.* from attempt_source s join material m on m.id=s.material_id where s.attempt_id=? order by m.kind
            """, attempt)
        return "".join(f"{source['kind']} {source['id']}\n{self.materials.context(source, budget // len(sources), topic)}\n\n"
                       for source in sources)

    def fragments(self, id):
        with self.database.begin() as db:
            return rows(db, "select storage_key,transcript from audio_part where turn_id=? order by sequence", id)

    def live_transcript(self):
        with self.database.begin() as db:
            turn = row(db, """
                select t.id,t.recording_take from turn t join attempt a on a.id=t.attempt_id
                where a.state in ('IN_PROGRESS','EXTENDED') and t.status='READY'
                  and (t.stt_retry_at is null or t.stt_retry_at <= ?)
                  and (select count(*) from audio_part p where p.turn_id=t.id and p.transcript is null)
                      >= case when t.recording then 4 else 1 end
                order by t.id limit 1
            """, exam.now())
        if turn is None:
            return
        id = turn["id"]
        retry_at = None
        try:
            self.transcribe_pending(self.fragments(id), True)
        except Exception:
            retry_at = exam.now() + 8000
            log.info("live_transcription_unavailable turn=%s", id)
        with self.database.begin() as db:
            execute(db, "update turn set stt_retry_at=? where id=? and recording_take=?", retry_at, id, turn["recording_take"])

    def transcribe_pending(self, fragments, single):
        keys, buffers = [], []
        size, limit = 0, 192000 if single else 640000
        for part in fragments:
            if part["transcript"] is not None:
                continue
            key = part["storage_key"]
            wav = self.audio.read(key)
            if keys and size + len(wav) - 44 > limit:
                self.transcribe_batch(keys, buffers, size)
                if single:
                    return
                keys, buffers, size = [], [], 0
            keys.append(key)
            buffers.append(wav)
            size += len(wav) - 44
        if keys:
            self.transcribe_batch(keys, buffers, size)

    def transcribe_batch(self, keys, buffers, size):
        wav = wav_header(buffers[0], size) + b"".join(buffer[44:] for buffer in buffers)
        text = self.providers.transcribe(wav)
        with self.database.begin() as db:
            for index, key in enumerate(keys):
                execute(db, "update audio_part set transcript=? where storage_key=? and transcript is null",
                        text if index == 0 else "", key)

    def purge(self):
        with self.database.begin() as db:
            parts = rows(db, """
                select p.turn_id,p.sequence,p.storage_key from audio_part p join turn t on t.id=p.turn_id
                join attempt a on a.id=t.attempt_id
                where a.state in ('EVALUATED','FINALIZED','INTERRUPTED') and a.updated_at < now()-interval '30 days'
            """)
        for item in parts:
            try:
                self.audio.delete(item["storage_key"])
                with self.database.begin() as db:
                    execute(db, "delete from audio_part where turn_id=? and sequence=?", item["turn_id"], item["sequence"])
            except OSError:
                log.warning("audio_purge_failed turn=%s", item["turn_id"])
        for column in ("question_audio_key", "answer_audio_key"):
            with self.database.begin() as db:
                recordings = rows(db, f"""
                    select t.id,t.{column} as storage_key from turn t join attempt a on a.id=t.attempt_id
                    where a.state in ('EVALUATED','FINALIZED','INTERRUPTED') and a.updated_at < now()-interval '30 days'
                      and t.{column} is not null
                """)
            for item in recordings:
                try:
                    self.audio.delete(item["storage_key"])
                    with self.database.begin() as db:
                        execute(db, f"update turn set {column}=null where id=?", item["id"])
                except OSError:
                    log.warning("expired_audio_purge_failed turn=%s", item["id"])
