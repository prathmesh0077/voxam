from fastapi import APIRouter, Request
from sqlalchemy.exc import IntegrityError

from . import exam
from .api import INT_MAX, JsonBody, conflict, empty, field, number, required, token, user
from .database import execute, row, rows, scalar

router = APIRouter(prefix="/api")


def workspace_attempts(request, finalized):
    viewer = user(request, "STUDENT", "TEACHER")
    with request.app.state.db.begin() as db:
        return rows(db, """
            select a.id,e.title,c.id as class_id,c.name as class_name,s.name as student_name,a.state,a.started_at,a.finalized_at,
              case when a.state='FINALIZED' then a.final_mark end as final_mark
            from attempt a join evaluation e on e.id=a.evaluation_id
              join classroom c on c.id=e.class_id join account s on s.id=a.student_id
            where c.deleted_at is null and a.started_at is not null
              and (not :finalized or a.state='FINALIZED')
              and ((:teacher and c.teacher_id=:viewer) or (not :teacher and a.student_id=:viewer and exists (
                select 1 from membership m where m.class_id=c.id and m.student_id=:viewer
              )))
            order by a.started_at desc,a.id desc
        """, viewer=viewer.id, teacher=viewer.role == "TEACHER", finalized=finalized)


@router.get("/results")
def results(request: Request):
    return workspace_attempts(request, True)


@router.get("/history")
def history(request: Request):
    return workspace_attempts(request, False)


@router.get("/evaluations/{id}/attempts")
def attempts(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        return rows(db, """
            select a.id,s.name,s.id as profile_id,s.avatar_id,s.photo_key as photo_version,a.state,a.reason,a.final_mark,a.incidents
            from attempt a join account s on s.id=a.student_id
              join evaluation e on e.id=a.evaluation_id join classroom c on c.id=e.class_id
            where e.id=? and c.teacher_id=? and c.deleted_at is null order by a.id desc
        """, id, teacher.id)


def authorized(db, attempt, teacher):
    return required(row(db, """
        select a.id,a.state,a.reason,a.version,a.final_mark,a.incidents,s.name,s.id as profile_id,s.avatar_id,
          s.photo_key as photo_version,e.title,project.label as project_label,project.revision as project_revision
        from attempt a join account s on s.id=a.student_id join evaluation e on e.id=a.evaluation_id
          join classroom c on c.id=e.class_id
          left join lateral (
            select m.label,m.revision from attempt_source src join material m on m.id=src.material_id
            where src.attempt_id=a.id and m.kind='PROJECT'
          ) project on true
        where a.id=? and c.teacher_id=? and c.deleted_at is null
    """, attempt, teacher))


def require_reviewable(attempt):
    if attempt["state"] not in {"EVALUATED", "FINALIZED", "INTERRUPTED", "CLOSING"}:
        raise conflict("Review is available after the student finishes.")


@router.get("/attempts/{id}/review")
def review(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        result = authorized(db, id, teacher.id)
        require_reviewable(result)
        result["ai_mark"] = exam.score(db, id)
        result["turns"] = rows(db, """
            select t.id,t.answer_id,t.id as question_id,a.student_id,t.position,t.question,t.language,t.transcript,t.answer_text,
              t.answer_submitted_at,t.answer_duration_ms,t.stt_incomplete,t.uncertainty,t.difficulty,
              c.label,c.description,c.points as max_points,e.points,e.justification,
              case when t.answer_audio_key is not null then 1 else
                (select count(*) from audio_part p where p.turn_id=t.id) end as audio_count
            from turn t join attempt a on a.id=t.attempt_id join criterion c on c.id=t.criterion_id left join evidence e on e.turn_id=t.id
            where t.attempt_id=? and t.question is not null order by t.position
        """, id)
        result["events"] = rows(db, "select kind,occurred_at from exam_event where attempt_id=? order by occurred_at", id)
        result["revisions"] = rows(db, """
            select before_mark,after_mark,reason,r.created_at,a.name,a.id as profile_id,a.avatar_id,a.photo_key as photo_version
            from mark_revision r join account a on a.id=r.teacher_id where r.attempt_id=? order by r.id
        """, id)
        return result


@router.get("/attempts/{id}/review/project")
def project(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        require_reviewable(authorized(db, id, teacher.id))
        key = required(scalar(db, """
            select m.storage_key from attempt_source s join material m on m.id=s.material_id
            where s.attempt_id=? and m.kind='PROJECT' and m.status='READY'
        """, id))
    return {"text": request.app.state.materials.project_text(key)}


@router.post("/attempts/{id}/finalize")
def finalize(id: int, request: Request, body: JsonBody):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        authorized(db, id, teacher.id)
        attempt = exam.locked(db, id)
        mark, version = number(body, "mark", 0, 100), number(body, "version", 0, INT_MAX)
        reason = field(body, "reason", 1000)
        if attempt["state"] not in {"EVALUATED", "FINALIZED"}:
            raise conflict("Evaluation is still pending.")
        if attempt["version"] != version:
            if (attempt["final_mark"] == mark and version + 1 == attempt["version"] and
                    reason == scalar(db, "select reason from mark_revision where attempt_id=? order by id desc limit 1", id)):
                return empty()
            raise conflict("Marks changed since this review opened. Reload the review.")
        before = attempt["final_mark"] if attempt["final_mark"] is not None else exam.score(db, id)
        execute(db, "insert into mark_revision(attempt_id,teacher_id,before_mark,after_mark,reason) values (?,?,?,?,?)",
                id, teacher.id, before, mark, reason)
        execute(db, "update attempt set state='FINALIZED',final_mark=?,finalized_at=now(),version=version+1 where id=?", mark, id)
    return empty()


@router.post("/attempts/{id}/restore")
def restore(id: int, request: Request):
    user(request, "ADMIN")
    try:
        with request.app.state.db.begin() as db:
            evaluation = required(scalar(db, "select evaluation_id from attempt where id=?", id))
            exam.lock_evaluation(db, evaluation)
            attempt = exam.locked(db, id)
            if attempt["state"] != "INTERRUPTED":
                raise conflict("This attempt is not interrupted.")
            if attempt["stopped_at"] is not None:
                raise conflict("The teacher stopped this evaluation.")
            execute(db, "update attempt set state='PAUSED',paused_at=?,reason=null,version=version+1 where id=?", exam.now(), id)
            execute(db, "insert into exam_event(attempt_id,event_key,kind) values (?,?,'admin_restored')", id, token(16))
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) != "23505":
            raise
        raise conflict("The exam seat is currently occupied.") from error
    return empty()


@router.get("/admin/interrupted")
def interrupted(request: Request):
    user(request, "ADMIN")
    with request.app.state.db.begin() as db:
        return rows(db, """
            select a.id,s.name,s.id as profile_id,s.avatar_id,s.photo_key as photo_version,e.title
            from attempt a join account s on s.id=a.student_id join evaluation e on e.id=a.evaluation_id
              join classroom c on c.id=e.class_id
            where a.state='INTERRUPTED' and e.stopped_at is null and c.deleted_at is null order by a.id desc
        """)
