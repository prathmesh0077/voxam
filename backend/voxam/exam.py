import re
import time
from typing import Annotated

from fastapi import APIRouter, Body, Request
from sqlalchemy.exc import IntegrityError

from .api import ApiError, INT_MAX, JsonBody, bad, conflict, digest, empty, field, java_length, java_strip, number, required, token, user
from .classes import CAN_STOP
from .database import execute, row, rows, scalar

router = APIRouter(prefix="/api")
LIVE = {"IN_PROGRESS", "EXTENDED"}
LANGUAGES = {"en-IN", "hi-IN", "mr-IN", "bn-IN", "ta-IN", "te-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN", "od-IN"}
REVIEW_MS = 8000
REVIEW_LIMIT_MS = 45000
BASE = """
select a.*,e.title,e.class_id,e.pass_mark,e.initial_seconds,e.cap_seconds,e.difficulty,e.difficulty_floor,e.max_questions,
  e.stopped_at,e.stopped_at is null and statement_timestamp() between e.opens_at and e.closes_at as accepting
from attempt a join evaluation e on e.id=a.evaluation_id join classroom c on c.id=e.class_id
"""
CLARIFICATION = re.compile(
    r"(?:please )?(?:(?:can|could|would|will) you )?(?:please )?"
    r"(?:repeat|rephrase|clarify|explain|say) (?:that|it|(?:the|your|this) question)"
    r"(?: again)?(?: please)?[.!?]*", re.I | re.ASCII
)


def now():
    return time.time_ns() // 1_000_000


def next_phase(phase, elapsed_ms, earned, passing, initial, cap):
    if elapsed_ms >= cap * 1000:
        return "EVALUATED"
    if phase == "EXTENDED":
        return "EVALUATED" if earned >= passing else phase
    if elapsed_ms < initial * 1000:
        return phase
    return "EVALUATED" if earned >= passing else "EXTENDED"


def clarification_requested(turn):
    answer = turn.get("answer_text")
    response = answer if answer is not None else turn.get("transcript") or ""
    return java_length(response) < 100 and CLARIFICATION.fullmatch(java_strip(response)) is not None


def score(db, id):
    return scalar(db, """
        select cast(coalesce(sum(best),0) as int) from
        (select max(e.points) best from turn t join evidence e on e.turn_id=t.id
         where t.attempt_id=? group by t.criterion_id) scores
    """, id)


def locked(db, id):
    return required(row(db, BASE + " where a.id=? for update of a", id))


def lock_evaluation(db, id):
    required(scalar(db, """
        select c.id from classroom c join evaluation e on e.class_id=c.id
        where e.id=? and c.deleted_at is null for share of c
    """, id))
    scalar(db, "select id from evaluation where id=? for update", id)


def owned(db, id, who, lock=True):
    return required(row(db, BASE + """
        where a.id=? and a.student_id=? and c.deleted_at is null and exists
          (select 1 from membership where class_id=e.class_id and student_id=a.student_id)
    """ + (" for update of a" if lock else ""), id, who.id))


def turn_owner(db, id, who):
    attempt = required(scalar(db, "select attempt_id from turn where id=?", id))
    return owned(db, attempt, who)


def latest(db, attempt):
    return row(db, "select * from turn where attempt_id=? order by position desc limit 1", attempt["id"]) or {}


def current(db, id, attempt):
    turn = latest(db, attempt)
    if turn.get("id") != id:
        raise conflict("Open the current question.")
    return turn


def next_part(db, id):
    return scalar(db, "select coalesce(max(sequence)+1,0) from audio_part where turn_id=?", id)


def elapsed(attempt, time_ms):
    start = attempt["clock_at"]
    return attempt["elapsed_ms"] + (max(0, time_ms - start) if start is not None else 0)


def hard_deadline(attempt):
    return attempt["cap_seconds"] * 1000


def deadline(attempt):
    return hard_deadline(attempt) if attempt["phase"] == "EXTENDED" else attempt["initial_seconds"] * 1000


def stop_clock(db, attempt, time_ms):
    execute(db, "update attempt set elapsed_ms=?,clock_at=null where id=?",
            min(hard_deadline(attempt), elapsed(attempt, time_ms)), attempt["id"])


def snapshot(db, attempt, request):
    result = {key: attempt[key] for key in (
        "id", "title", "state", "reason", "incidents", "voice", "final_mark", "stalled",
        "live_interview", "accepting", "stopped_at",
    )}
    result["text_rehearsal"] = request.app.state.settings.fake_providers
    result["running"] = attempt["clock_at"] is not None
    turn = latest(db, attempt)
    time_ms = now()
    if attempt["state"] in LIVE | {"CLOSING"} and attempt["rate_limit_until"] is not None:
        result["rate_limit_wait_ms"] = max(0, attempt["rate_limit_until"] - time_ms)
    result["remaining_ms"] = max(0, deadline(attempt) - elapsed(attempt, time_ms))
    result["hard_remaining_ms"] = max(0, hard_deadline(attempt) - elapsed(attempt, time_ms))
    if turn:
        visible = {key: turn[key] for key in (
            "id", "position", "question", "language", "status", "audio_fallback", "recording",
        )}
        visible.update(has_audio=turn["question_audio_key"] is not None, next_part=next_part(db, turn["id"]),
                       recording_take=turn["recording_take"])
        if turn["status"] == "READY":
            visible.update(
                answer_draft=turn["answer_text"], recognition_unavailable=turn["stt_retry_at"] is not None,
                live_transcript=scalar(db, """
                    select coalesce(left(string_agg(transcript,' ' order by sequence)
                      filter (where transcript<>''),6000),'') from audio_part where turn_id=?
                """, turn["id"]),
            )
        elif turn["status"] == "REVIEW":
            visible.update(answer_draft=turn["answer_text"], live_transcript=turn["transcript"],
                           recognition_unavailable=turn["stt_incomplete"], review_ms=max(0, turn["review_until"] - now()),
                           has_answer_audio=turn["answer_audio_key"] is not None)
        result["turn"] = visible
    return result


def next_turn(db, attempt):
    id = attempt["id"]
    criterion = row(db, """
        select c.id,coalesce(max(e.points),0) as awarded,count(t.id) as seen
        from criterion c left join turn t on t.criterion_id=c.id and t.attempt_id=?
        left join evidence e on e.turn_id=t.id where c.evaluation_id=?
        group by c.id,c.points
        order by (count(t.id)=0) desc,(c.points-coalesce(max(e.points),0)) desc,count(t.id),c.id limit 1
    """, id, attempt["evaluation_id"])
    prior = latest(db, attempt)
    position = prior.get("position", 0) + 1
    difficulty = attempt["difficulty"]
    if attempt["state"] == "EXTENDED":
        difficulty = max(attempt["difficulty_floor"], prior.get("difficulty", difficulty) - 1)
    clarify = attempt["live_interview"] and clarification_requested(prior)
    execute(db, "insert into turn(attempt_id,position,criterion_id,difficulty,language) values (?,?,?,?,?)",
            id, position, prior["criterion_id"] if clarify else criterion["id"],
            prior["difficulty"] if clarify else difficulty, prior.get("language", "en-IN"))


def close(db, attempt, reason):
    id = attempt["id"]
    stop_clock(db, attempt, now())
    turn = latest(db, attempt)
    state = "EVALUATED"
    if turn.get("status") == "REVIEW":
        execute(db, "update turn set status='GRADE',answer_submitted_at=now() where id=?", turn["id"])
        state = "CLOSING"
    elif turn and turn["status"] not in {"SCORED", "SKIPPED"}:
        processing = turn["status"] in {"TRANSCRIBE", "GRADE"}
        recorded = next_part(db, turn["id"]) > 0
        typed = bool(java_strip(turn["answer_text"] or ""))
        if processing or recorded or typed:
            state = "CLOSING"
        if not processing:
            status = "TRANSCRIBE" if recorded else "GRADE" if typed else "SKIPPED"
            execute(db, "update turn set status=?,recording=false where id=?", status, turn["id"])
    if state == "EVALUATED" and reason == "focus_limit" and attempt["live_interview"]:
        state = "AWAITING_END"
    execute(db, "update attempt set state=?,reason=?,version=version+1 where id=?", state, reason, id)


def advance(db, attempt):
    id, state = attempt["id"], attempt["state"]
    if state == "CLOSING":
        complete = "AWAITING_END" if attempt["live_interview"] and attempt["reason"] == "focus_limit" else "EVALUATED"
        execute(db, "update attempt set state=?,version=version+1 where id=?", complete, id)
        return
    spent = elapsed(attempt, now())
    if spent >= hard_deadline(attempt):
        close(db, attempt, "time_limit")
        return
    phase = next_phase(state, spent, score(db, id), attempt["pass_mark"], attempt["initial_seconds"], attempt["cap_seconds"])
    question_limit = attempt["max_questions"] is not None and latest(db, attempt).get("position", 0) >= attempt["max_questions"]
    if question_limit or phase == "EVALUATED":
        reason = "question_limit" if question_limit else "threshold"
        if attempt["live_interview"]:
            stop_clock(db, attempt, now())
            execute(db, "update attempt set state='AWAITING_END',reason=? where id=?", reason, id)
        else:
            close(db, attempt, reason)
        return
    execute(db, "update attempt set state=?,phase=? where id=?", phase, phase, id)
    next_turn(db, dict(attempt, state=phase))


def tick(db, attempt):
    time_ms = now()
    id = attempt["id"]
    if attempt["state"] in LIVE:
        heartbeat = attempt["heartbeat_at"]
        if time_ms - heartbeat > 12000:
            stop_clock(db, attempt, heartbeat)
            execute(db, "update attempt set phase=state,state='PAUSED',paused_at=? where id=?", time_ms, id)
            execute(db, "update turn set recording=false where attempt_id=? and recording", id)
            execute(db, "insert into exam_event(attempt_id,event_key,kind) values (?,?,'connection_paused')", id, token(16))
            return
        spent = elapsed(attempt, time_ms)
        if spent >= hard_deadline(attempt):
            close(db, attempt, "time_limit")
            return
        if attempt["state"] == "IN_PROGRESS" and spent >= deadline(attempt):
            if score(db, id) >= attempt["pass_mark"]:
                close(db, attempt, "threshold")
                return
            execute(db, "update attempt set state='EXTENDED',phase='EXTENDED' where id=?", id)
        turn = latest(db, attempt)
        if turn.get("status") == "REVIEW" and time_ms >= turn["review_until"]:
            execute(db, "update turn set status='GRADE',answer_submitted_at=now() where id=?", turn["id"])
    elif attempt["state"] == "PAUSED" and time_ms - attempt["paused_at"] > 300000:
        execute(db, "update attempt set state='INTERRUPTED',reason='connection_timeout',version=version+1 where id=?", id)


def sweep(database):
    with database.begin() as db:
        ids = execute(db, "select id from attempt where state in ('IN_PROGRESS','EXTENDED','PAUSED')").scalars().all()
    for id in ids:
        with database.begin() as db:
            tick(db, locked(db, id))


def recover(database):
    with database.begin() as db:
        execute(db, """
            update attempt set elapsed_ms=elapsed_ms+case when clock_at is null then 0
              else greatest(0,coalesce(heartbeat_at,clock_at)-clock_at) end,
              phase=state,state='PAUSED',clock_at=null,paused_at=?
            where state in ('IN_PROGRESS','EXTENDED')
        """, now())
        execute(db, "update turn set recording=false where recording")


@router.post("/evaluations/{id}/attempts")
def prepare(id: int, request: Request, body: Annotated[dict | None, Body()] = None):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        lock_evaluation(db, id)
        existing = scalar(db, """
            select a.id from attempt a join evaluation e on e.id=a.evaluation_id
            join membership m on m.class_id=e.class_id and m.student_id=a.student_id
            where a.evaluation_id=? and a.student_id=?
        """, id, student.id)
        if existing is not None:
            return {"id": existing}
        evaluation = required(row(db, """
            select e.* from evaluation e join membership m on m.class_id=e.class_id
            where e.id=? and m.student_id=? and e.published and e.stopped_at is null
              and statement_timestamp() between e.opens_at and e.closes_at
        """, id, student.id))
        sources = []
        if evaluation["syllabus_id"] is not None:
            sources.append(evaluation["syllabus_id"])
        if evaluation["requires_project"]:
            if body is None:
                raise bad("Choose a project for this viva.")
            sources.append(required(scalar(db, """
                select id from material where id=? and owner_id=? and kind='PROJECT' and status='READY'
                  and deleted_at is null for share
            """, number(body, "projectId", 1, INT_MAX), student.id),
                lambda: conflict("Choose one of your projects that has finished analysis.")))
        attempt = scalar(db, "insert into attempt(evaluation_id,student_id) values (?,?) returning id", id, student.id)
        for source in sources:
            execute(db, "insert into attempt_source values (?,?)", attempt, source)
        return {"id": attempt}


@router.post("/evaluations/{id}/stop")
def stop_evaluation(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        evaluation = required(row(db, """
            select e.stopped_at from evaluation e join classroom c on c.id=e.class_id
            where e.id=? and c.teacher_id=? and c.deleted_at is null for update of e
        """, id, teacher.id))
        if evaluation["stopped_at"] is not None:
            return empty()
        if not scalar(db, f"select {CAN_STOP} from evaluation e where e.id=?", id):
            raise conflict("Only active evaluations can be stopped.")
        execute(db, "update evaluation set stopped_at=now() where id=?", id)
        attempts = execute(db, """
            select id from attempt where evaluation_id=? and state in ('IN_PROGRESS','EXTENDED','PAUSED','INTERRUPTED','AWAITING_END')
            order by id for update
        """, id).scalars().all()
        for attempt in attempts:
            close(db, locked(db, attempt), "evaluation_stopped")
    return empty()


@router.get("/attempts/{id}")
def get_snapshot(id: int, request: Request):
    with request.app.state.db.begin() as db:
        return snapshot(db, owned(db, id, user(request, "STUDENT")), request)


@router.post("/attempts/{id}/start")
def start(id: int, request: Request, body: JsonBody):
    student = user(request, "STUDENT")
    voice = body.get("voice") is not False
    if not voice and not request.app.state.settings.fake_providers:
        raise bad("Use the spoken viva in live mode.")
    if body.get("consent") is not True or body.get("fullscreen") is not True or (voice and body.get("devices") is not True):
        raise bad("Complete the setup checks before starting.")
    try:
        with request.app.state.db.begin() as db:
            lock_evaluation(db, owned(db, id, student, False)["evaluation_id"])
            attempt = owned(db, id, student)
            if attempt["state"] != "SETUP":
                return snapshot(db, attempt, request)
            if not attempt["accepting"]:
                raise conflict("The evaluation window has closed.")
            started = now()
            execute(db, """
                update attempt set state='IN_PROGRESS', voice=?,live_interview=?,consent_version='pilot-v1',
                  started_at=statement_timestamp(),heartbeat_at=?,clock_at=? where id=?
            """, voice, voice and body.get("liveInterview") is True, started, started, id)
            next_turn(db, attempt)
            return snapshot(db, owned(db, id, student), request)
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) != "23505":
            raise
        raise conflict("Another student is taking a viva. Try again once the seat is available.") from error


@router.post("/attempts/{id}/heartbeat")
def heartbeat(id: int, request: Request):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        tick(db, owned(db, id, student))
        execute(db, "update attempt set heartbeat_at=? where id=? and state in ('IN_PROGRESS','EXTENDED')", now(), id)
        return snapshot(db, owned(db, id, student), request)


@router.post("/attempts/{id}/resume")
def resume(id: int, request: Request, body: JsonBody):
    student = user(request, "STUDENT")
    if body.get("fullscreen") is not True:
        raise bad("Enter fullscreen before resuming.")
    with request.app.state.db.begin() as db:
        attempt = owned(db, id, student)
        if attempt["state"] == "PAUSED":
            execute(db, """
                update attempt set state=phase,paused_at=null,heartbeat_at=?,
                clock_at=case when rate_limit_until is null then ? else null end,
                stalled=false,retry_at=null where id=?
            """, now(), now(), id)
            until = now() + REVIEW_MS
            execute(db, """
                update turn set review_until=greatest(review_until,?),review_limit=greatest(review_limit,?)
                where attempt_id=? and status='REVIEW'
            """, until, until, id)
        if body.get("liveInterview") is True and attempt["voice"]:
            execute(db, "update attempt set live_interview=true where id=? and state in ('IN_PROGRESS','EXTENDED')", id)
        return snapshot(db, owned(db, id, student), request)


@router.post("/attempts/{id}/events")
def incident(id: int, request: Request, body: JsonBody):
    student = user(request, "STUDENT")
    key, kind = field(body, "key", 70), field(body, "kind", 25)
    if kind not in {"fullscreen_exit", "page_hidden", "window_blur"}:
        raise bad("Unknown exam event.")
    with request.app.state.db.begin() as db:
        attempt = owned(db, id, student)
        if attempt["state"] not in LIVE | {"PAUSED"}:
            return snapshot(db, attempt, request)
        if execute(db, "insert into exam_event(attempt_id,event_key,kind) values (?,?,?) on conflict do nothing", id, key, kind).rowcount:
            strikes = attempt["incidents"] + 1
            execute(db, "update attempt set incidents=? where id=?", strikes, id)
            if strikes >= 3:
                close(db, attempt, "focus_limit")
        return snapshot(db, owned(db, id, student), request)


@router.post("/turns/{id}/ready")
def ready(id: int, request: Request):
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, user(request, "STUDENT"))
        if attempt["state"] in LIVE and current(db, id, attempt)["status"] == "READY":
            execute(db, "update turn set opened_at=coalesce(opened_at,now()) where id=?", id)
    return empty()


@router.post("/turns/{id}/language")
def language(id: int, request: Request, body: JsonBody):
    student = user(request, "STUDENT")
    selected = field(body, "language", 10)
    if selected not in LANGUAGES:
        raise bad("Choose a supported examiner language.")
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, student)
        turn = current(db, id, attempt)
        if attempt["state"] not in LIVE or turn["status"] != "READY" or turn["recording"] or next_part(db, id) > 0:
            raise conflict("Finish your answer before changing language.")
        if selected != turn["language"]:
            execute(db, "update turn set target_language=?,status='TRANSLATE',opened_at=null where id=?", selected, id)
    return empty()


@router.post("/turns/{id}/recording/start")
def record(id: int, request: Request):
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, user(request, "STUDENT"))
        turn = current(db, id, attempt)
        if (attempt["state"] not in LIVE or attempt["clock_at"] is None or not attempt["voice"]
                or turn["status"] != "READY" or turn["opened_at"] is None or elapsed(attempt, now()) >= hard_deadline(attempt)):
            raise conflict("This question is not ready for recording.")
        execute(db, "update turn set recording=true where id=?", id)
        return {"next_part": next_part(db, id)}


@router.post("/turns/{id}/recording/stop")
def stop_recording(id: int, take: int, request: Request):
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, user(request, "STUDENT"))
        if current(db, id, attempt)["recording_take"] == take:
            execute(db, "update turn set recording=false where id=?", id)
    return empty()


@router.post("/turns/{id}/recording/reset")
def reset_recording(id: int, take: int, request: Request):
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, user(request, "STUDENT"))
        turn = current(db, id, attempt)
        if attempt["state"] not in LIVE or turn["status"] != "READY":
            raise conflict("This question is no longer accepting a new recording.")
        if turn["recording_take"] == take:
            request.app.state.audio.discard_parts(db, id)
            execute(db, """
                update turn set recording=false,recording_take=recording_take+1,answer_text=null,stt_retry_at=null where id=?
            """, id)
        return snapshot(db, attempt, request)


def edited_text(body):
    if "answer" not in body:
        return None
    answer = body["answer"]
    if not isinstance(answer, str) or java_length(answer) > 6000:
        raise bad("The answer must be at most 6000 characters.")
    return java_strip(answer)


@router.put("/turns/{id}/draft")
def save_draft(id: int, take: int, request: Request, body: JsonBody):
    student, answer = user(request, "STUDENT"), edited_text(body)
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, student)
        turn = latest(db, attempt)
        if (attempt["state"] in LIVE and turn.get("id") == id and turn["status"] in {"READY", "REVIEW"}
                and turn["recording_take"] == take):
            execute(db, """
                update turn set answer_text=?,review_until=case when review_until is not null
                  then least(review_limit,greatest(review_until,?)) end where id=?
            """, answer, now() + REVIEW_MS, id)
    return empty()


def persist_part(request, student, id, sequence, take, wav):
    audio = request.app.state.audio
    audio.validate(wav)
    if len(wav) > 32044:
        raise bad("Recording data exceeded one second.")
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, student)
        turn = current(db, id, attempt)
        if turn["recording_take"] != take:
            raise conflict("This recording has been replaced.")
        if not 0 <= sequence < 5500:
            raise bad("Recording part exceeds the limit.")
        checksum = digest(wav)
        previous = scalar(db, "select digest from audio_part where turn_id=? and sequence=?", id, sequence)
        if previous is not None:
            if previous != checksum:
                raise conflict("This audio part has already been saved.")
            return empty()
        if (attempt["state"] not in LIVE or turn["status"] != "READY" or not turn["recording"]
                or attempt["clock_at"] is None or elapsed(attempt, now()) >= hard_deadline(attempt)):
            raise conflict("Recording has stopped.")
        if sequence != next_part(db, id):
            raise conflict("Send recording parts in order.")
        key = audio.store(wav)
        db.info["after_rollback"].append(lambda: audio.cleanup([key]))
        execute(db, "insert into audio_part(turn_id,sequence,storage_key,digest) values (?,?,?,?)", id, sequence, key, checksum)
    return empty()


@router.put("/turns/{id}/audio-parts/{sequence}")
async def save_audio(id: int, sequence: int, request: Request, take: int = 0):
    from starlette.concurrency import run_in_threadpool

    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/wav":
        raise ApiError(415)
    student = user(request, "STUDENT")
    wav = bytearray()
    async for chunk in request.stream():
        wav.extend(chunk[:650001 - len(wav)])
        if len(wav) == 650001:
            break
    return await run_in_threadpool(persist_part, request, student, id, sequence, take, bytes(wav))


@router.post("/turns/{id}/finish")
def finish(id: int, request: Request, body: JsonBody):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        attempt = turn_owner(db, id, student)
        if scalar(db, "select status from turn where id=?", id) in {"TRANSCRIBE", "GRADE", "SCORED"}:
            return empty()
        turn = current(db, id, attempt)
        if (attempt["state"] not in LIVE or turn["status"] != "READY" or turn["opened_at"] is None
                or attempt["clock_at"] is None or elapsed(attempt, now()) >= hard_deadline(attempt)):
            raise conflict("This question is not accepting answers.")
        if attempt["voice"]:
            if next_part(db, id) == 0:
                raise bad("Record an answer before finishing.")
            if "take" in body and (type(body["take"]) is not int or turn["recording_take"] != body["take"]):
                raise conflict("This recording has been replaced.")
            execute(db, "update turn set status='TRANSCRIBE',recording=false,answer_text=coalesce(?,answer_text) where id=?",
                    edited_text(body), id)
        else:
            execute(db, "update turn set status='GRADE',transcript=? where id=?", field(body, "answer", 6000), id)
    return empty()


@router.post("/attempts/{id}/end")
def end(id: int, request: Request, body: JsonBody):
    student, action = user(request, "STUDENT"), field(body, "action", 10)
    if action not in {"submit", "give_up", "complete"}:
        raise bad("Choose whether to submit or give up.")
    with request.app.state.db.begin() as db:
        attempt = owned(db, id, student)
        if attempt["state"] == "AWAITING_END" and action == "complete":
            execute(db, "update attempt set state='EVALUATED',version=version+1 where id=?", id)
            return snapshot(db, owned(db, id, student), request)
        if action == "complete" or attempt["state"] not in LIVE | {"PAUSED"}:
            return snapshot(db, attempt, request)
        if attempt["live_interview"] and action == "submit":
            raise conflict("Use Give up to leave an interview before its questions are complete.")
        turn = latest(db, attempt)
        if turn.get("status") == "READY":
            turn_id = turn["id"]
            if action == "give_up":
                request.app.state.audio.discard_parts(db, turn_id)
                execute(db, "update turn set status='SKIPPED',recording=false,answer_text=null where id=?", turn_id)
            elif type(body.get("turnId")) in (int, float) and int(body["turnId"]) == turn_id:
                answer = edited_text(body)
                if attempt["voice"] and type(body.get("take")) is int and turn["recording_take"] == body["take"] and "answer" in body:
                    execute(db, "update turn set answer_text=? where id=?", answer, turn_id)
                elif not attempt["voice"] and answer:
                    execute(db, "update turn set transcript=?,status='GRADE' where id=?", answer, turn_id)
        close(db, attempt, "submitted_early" if action == "submit" else "gave_up")
        return snapshot(db, owned(db, id, student), request)


@router.post("/attempts/{id}/retry")
def retry(id: int, request: Request):
    with request.app.state.db.begin() as db:
        owned(db, id, user(request, "STUDENT"))
        execute(db, "update attempt set stalled=false,retry_at=null where id=?", id)
    return empty()
