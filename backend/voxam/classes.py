import json
from datetime import datetime

from fastapi import APIRouter, Request

from .api import INT_MAX, JsonBody, bad, conflict, empty, field, hash_text, missing, number, required, token, user
from .database import execute, row, rows, scalar

router = APIRouter(prefix="/api")
CAN_STOP = """
(e.published and e.stopped_at is null and (
    statement_timestamp() between e.opens_at and e.closes_at or exists (
        select 1 from attempt running where running.evaluation_id=e.id
          and running.state in ('IN_PROGRESS','EXTENDED','PAUSED','AWAITING_END')
    )
))
"""
CLASS_COLUMNS = "c.id,c.name,c.color,a.name as teacher,c.teacher_id,a.avatar_id,a.photo_key as photo_version"


@router.get("/classes")
def list_classes(request: Request):
    who = user(request)
    with request.app.state.db.begin() as db:
        return rows(db, f"""
            select {CLASS_COLUMNS},
              (select min(e.closes_at) from evaluation e where e.class_id=c.id and e.published
               and e.stopped_at is null and e.closes_at>now() and not exists
                 (select 1 from attempt v where v.student_id=:viewer and v.evaluation_id=e.id and v.state in ('EVALUATED','FINALIZED'))) as next_due
            from classroom c join account a on a.id=c.teacher_id
            where c.deleted_at is null and (:admin or c.teacher_id=:viewer or exists
              (select 1 from membership m where m.class_id=c.id and m.student_id=:viewer))
            order by c.name
        """, admin=who.role == "ADMIN", viewer=who.id)


def access(db, id, who):
    return required(row(db, f"""
        select {CLASS_COLUMNS}
        from classroom c join account a on a.id=c.teacher_id where c.id=? and c.deleted_at is null
          and (? or c.teacher_id=? or exists
               (select 1 from membership where class_id=c.id and student_id=?))
    """, id, who.role == "ADMIN", who.id, who.id))


@router.get("/classes/{id}")
def detail(id: int, request: Request):
    with request.app.state.db.begin() as db:
        return access(db, id, user(request))


def lock_owned(db, id, teacher):
    required(scalar(db, "select id from classroom where id=? and teacher_id=? and deleted_at is null for update", id, teacher.id))


@router.delete("/classes/{id}")
def delete(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        lock_owned(db, id, teacher)
        if scalar(db, f"select exists (select 1 from evaluation e where e.class_id=? and {CAN_STOP})", id):
            raise conflict("Stop all active evaluations before deleting this class.")
        execute(db, "update classroom set deleted_at=now() where id=?", id)
    return empty()


@router.post("/classes")
def create(request: Request, body: JsonBody):
    who = user(request, "TEACHER")
    code = token(8)
    color = number(body, "color", 0, 13) if "color" in body else 0
    with request.app.state.db.begin() as db:
        id = scalar(db, "insert into classroom(teacher_id,name,code_hash,color) values (?,?,?,?) returning id",
                    who.id, field(body, "name", 120), hash_text(code), color)
    return {"id": id, "code": code}


@router.patch("/classes/{id}/color")
def change_color(id: int, request: Request, body: JsonBody):
    who = user(request, "TEACHER")
    color = number(body, "color", 0, 13)
    with request.app.state.db.begin() as db:
        if not execute(db, "update classroom set color=? where id=? and teacher_id=? and deleted_at is null", color, id, who.id).rowcount:
            raise missing()
    return empty()


@router.post("/classes/join")
def join(request: Request, body: JsonBody):
    who = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        id = required(scalar(db, "select id from classroom where code_hash=? and deleted_at is null for share",
                             hash_text(field(body, "code", 50).lower())))
        execute(db, "insert into membership values (?,?) on conflict do nothing", id, who.id)
    return {"id": id}


@router.post("/classes/{id}/join-code/rotate")
def rotate(id: int, request: Request):
    who = user(request, "TEACHER")
    code = token(8)
    with request.app.state.db.begin() as db:
        if not execute(db, "update classroom set code_hash=? where id=? and teacher_id=? and deleted_at is null", hash_text(code), id, who.id).rowcount:
            raise missing()
    return {"code": code}


@router.get("/classes/{id}/members")
def members(id: int, request: Request):
    with request.app.state.db.begin() as db:
        access(db, id, user(request, "TEACHER", "ADMIN"))
        return rows(db, """
            select a.id,a.email,a.name,a.avatar_id,a.photo_key as photo_version from membership m
            join account a on a.id=m.student_id where m.class_id=? order by a.name
        """, id)


def account_id(db, body, role):
    return required(scalar(db, "select id from account where email=? and role=? and active",
                           field(body, "email", 254).lower(), role),
                    lambda: bad(f"Select an active {role.lower()}."))


@router.post("/classes/{id}/members")
def add_member(id: int, request: Request, body: JsonBody):
    with request.app.state.db.begin() as db:
        access(db, id, user(request, "ADMIN"))
        execute(db, "insert into membership values (?,?) on conflict do nothing", id, account_id(db, body, "STUDENT"))
    return empty()


@router.delete("/classes/{id}/members/{student}")
def remove_member(id: int, student: int, request: Request):
    with request.app.state.db.begin() as db:
        access(db, id, user(request, "ADMIN"))
        execute(db, "delete from membership where class_id=? and student_id=?", id, student)
    return empty()


@router.patch("/classes/{id}/owner")
def assign(id: int, request: Request, body: JsonBody):
    with request.app.state.db.begin() as db:
        access(db, id, user(request, "ADMIN"))
        execute(db, "update classroom set teacher_id=? where id=? and deleted_at is null", account_id(db, body, "TEACHER"), id)
    return empty()


def criteria(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 12:
        raise bad("Add between 1 and 12 rubric criteria.")
    rubric = []
    for item in value:
        if not isinstance(item, dict):
            raise bad("Invalid rubric criterion.")
        rubric.append({"label": field(item, "label", 100), "description": field(item, "description", 800),
                       "points": number(item, "points", 1, 100)})
    if sum(rule["points"] for rule in rubric) != 100:
        raise bad("Rubric points must add up to 100.")
    return rubric


@router.get("/rubric-presets")
def presets(request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        return rows(db, "select id,name,criteria from rubric_preset where teacher_id=? order by lower(name),id", teacher.id)


@router.post("/rubric-presets")
def save_preset(request: Request, body: JsonBody):
    teacher = user(request, "TEACHER")
    name = field(body, "name", 80)
    rubric = criteria(body.get("criteria"))
    with request.app.state.db.begin() as db:
        id = required(scalar(db, """
            insert into rubric_preset(teacher_id,name,criteria) values (?,?,cast(? as jsonb))
            on conflict do nothing returning id
        """, teacher.id, name, json.dumps(rubric)), lambda: conflict("You already have a rubric preset with this name."))
    return {"id": id}


@router.get("/classes/{id}/evaluations")
def list_evaluations(id: int, request: Request):
    who = user(request)
    with request.app.state.db.begin() as db:
        access(db, id, who)
        return rows(db, f"""
            select e.*, a.id as attempt_id, a.state as attempt_state, a.final_mark,
              e.published and e.stopped_at is null and now() between e.opens_at and e.closes_at as accepting,
              {CAN_STOP} as can_stop,
              now() > e.closes_at as expired,
              e.published
                and exists (select 1 from membership m where m.class_id=e.class_id)
                and not exists (
                  select 1 from membership m where m.class_id=e.class_id and not exists (
                    select 1 from attempt graded
                    where graded.evaluation_id=e.id and graded.student_id=m.student_id and graded.state='FINALIZED'
                  )
                ) as all_students_graded
            from evaluation e left join attempt a on a.evaluation_id=e.id and a.student_id=?
            where e.class_id=? and (e.published or ?) order by coalesce(e.stopped_at,e.closes_at) desc,e.id desc
        """, who.id, id, who.role != "STUDENT")


def date(body, key):
    value = field(body, key, 40)
    try:
        result = datetime.fromisoformat(value)
        if result.utcoffset() is None or "T" not in value.upper():
            raise ValueError
        return result
    except ValueError:
        raise bad(f"Enter a valid {key} time.") from None


def save_draft(db, id, existing, body):
    opens, closes = date(body, "opensAt"), date(body, "closesAt")
    if closes <= opens:
        raise bad("Closing time must follow opening time.")
    syllabus = None if body.get("syllabusId") is None else number(body, "syllabusId", 1, INT_MAX)
    if syllabus is not None and scalar(db, "select id from material where id=? and class_id=? and kind='SYLLABUS' and status='READY'", syllabus, id) is None:
        raise bad("Choose a ready syllabus in this class.")
    project = body.get("requiresProject") is True
    if not project and syllabus is None:
        raise bad("Select a project, syllabus, or both.")
    initial = number(body, "initialSeconds", 15, 3600)
    difficulty = number(body, "difficulty", 1, 5)
    cap = number(body, "capSeconds", initial, 5400)
    maximum = None if body.get("maxQuestions") is None else number(body, "maxQuestions", 1, 100)
    rubric = criteria(body.get("criteria"))
    params = dict(title=field(body, "title", 150), opens=opens, closes=closes, project=project, syllabus=syllabus,
                  passing=number(body, "passMark", 1, 100), initial=initial, cap=cap, difficulty=difficulty,
                  floor=number(body, "difficultyFloor", 1, difficulty), maximum=maximum)
    if existing is None:
        evaluation = scalar(db, """
            insert into evaluation(class_id,title,opens_at,closes_at,requires_project,syllabus_id,
              pass_mark,initial_seconds,cap_seconds,difficulty,difficulty_floor,max_questions)
            values (:class_id,:title,:opens,:closes,:project,:syllabus,:passing,:initial,:cap,:difficulty,:floor,:maximum) returning id
        """, class_id=id, **params)
    else:
        evaluation = scalar(db, """
            update evaluation set title=:title,opens_at=:opens,closes_at=:closes,requires_project=:project,
              syllabus_id=:syllabus,pass_mark=:passing,initial_seconds=:initial,cap_seconds=:cap,
              difficulty=:difficulty,difficulty_floor=:floor,max_questions=:maximum where id=:id returning id
        """, id=existing, **params)
        execute(db, "delete from criterion where evaluation_id=?", evaluation)
    for rule in rubric:
        execute(db, "insert into criterion(evaluation_id,label,description,points) values (?,?,?,?)",
                evaluation, rule["label"], rule["description"], rule["points"])
    return {"id": evaluation}


@router.post("/classes/{id}/evaluations")
def save_evaluation(id: int, request: Request, body: JsonBody):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        lock_owned(db, id, teacher)
        return save_draft(db, id, None, body)


@router.get("/evaluations/{id}/draft")
def draft(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        result = required(row(db, """
            select e.* from evaluation e join classroom c on c.id=e.class_id
            where e.id=? and c.teacher_id=? and c.deleted_at is null and not e.published
        """, id, teacher.id))
        result["criteria"] = rows(db, "select label,description,points from criterion where evaluation_id=? order by id", id)
        return result


@router.patch("/evaluations/{id}")
def edit(id: int, request: Request, body: JsonBody):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        classroom = required(scalar(db, """
            select e.class_id from evaluation e join classroom c on c.id=e.class_id
            where e.id=? and c.teacher_id=? and c.deleted_at is null and not e.published
        """, id, teacher.id))
        lock_owned(db, classroom, teacher)
        required(scalar(db, "select id from evaluation where id=? and not published for update", id))
        return save_draft(db, classroom, id, body)


@router.post("/evaluations/{id}/publish")
def publish(id: int, request: Request):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        classroom = required(scalar(db, "select class_id from evaluation where id=?", id))
        lock_owned(db, classroom, teacher)
        execute(db, "update evaluation set published=true where id=?", id)
    return empty()
