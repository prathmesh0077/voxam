import base64
import os
import struct
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from voxam.config import Settings
from voxam.database import execute, scalar
from voxam.exam import now
from voxam.main import create_app
from voxam.providers import RateLimited

ADMIN_PASSWORD = "sample-admin-password"
PASSWORD = "sample-student-password"
TEXT_START = {"consent": True, "fullscreen": True, "voice": False}
VOICE_START = {"consent": True, "fullscreen": True, "devices": True}


class Client:
    def __init__(self, app):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.csrf = None

    def request(self, method, route, expected=200, **kwargs):
        headers = kwargs.pop("headers", {})
        if self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        response = self.client.request(method, "/api" + route, headers=headers, **kwargs)
        assert response.status_code == expected, f"{method} {route}: {response.status_code} {response.text[:500]}"
        return response

    def call(self, method, route, body=None, expected=200):
        response = self.request(method, route, expected, **({"json": body} if body is not None else {}))
        return response.json() if response.content else None

    def session(self):
        result = self.call("GET", "/session")
        self.csrf = result["csrf"]
        return result

    def login(self, email, password):
        self.session()
        previous = self.client.cookies["JSESSIONID"]
        self.call("POST", "/auth/login", {"email": email, "password": password})
        assert self.client.cookies["JSESSIONID"] != previous
        return self.session()["user"]

    def upload(self, route, name, value):
        return self.request("POST", route, files={"file": (name, value, "application/octet-stream")}).json()["id"]

    def profile(self, choice, avatar=None, photo=None, expected=200):
        files = {"choice": (None, choice)}
        if avatar is not None:
            files["avatarId"] = (None, avatar)
        if photo is not None:
            files["photo"] = photo
        return self.request("PUT", "/profile", expected, files=files).json()

    def wav(self, route, audio, expected=200):
        return self.request("PUT", route, expected, content=audio, headers={"Content-Type": "audio/wav"})


def little_wave(value=0):
    return struct.pack("<4sI4s4sIHHIIHH4sIh", b"RIFF", 38, b"WAVE", b"fmt ", 16, 1, 1, 16000,
                       32000, 2, 16, b"data", 2, value)


def zipped(name, content):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(name, content)
    return stream.getvalue()


def wait_for(client, route, predicate):
    end = time.monotonic() + 15
    while True:
        value = client.call("GET", route)
        if predicate(value):
            return value
        if time.monotonic() >= end:
            pytest.fail(f"Timed out waiting for {route}: {value}")
        time.sleep(.15)


def prepare(client, evaluation, project):
    result = client.call("POST", f"/evaluations/{evaluation}/attempts", {"projectId": project})
    return f"/attempts/{result['id']}"


def account(app, admin, name, role):
    email = f"{name}@college.example"
    approved = admin.call("POST", "/admin/accounts", {"email": email, "name": name, "role": role})
    client = Client(app)
    client.session()
    client.call("POST", "/auth/activate", {"email": email, "code": approved["code"], "password": PASSWORD})
    assert client.login(email, PASSWORD)["role"] == role
    return client


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    url = os.getenv("VOXAM_TEST_DB_URL")
    if not url:
        pytest.skip("Set VOXAM_TEST_DB_URL to a disposable PostgreSQL database.")
    schema = f"voxam_test_{os.getpid()}_{time.time_ns()}"
    assert "currentSchema=" not in url
    settings = Settings(**{
        "VOXAM_DB_URL": f"{url}{'&' if '?' in url else '?'}currentSchema={schema}",
        "VOXAM_DB_USER": os.getenv("VOXAM_TEST_DB_USER", "voxam"),
        "VOXAM_DB_PASSWORD": os.getenv("VOXAM_TEST_DB_PASSWORD", ""),
        "VOXAM_ADMIN_EMAIL": "admin@college.example", "VOXAM_ADMIN_PASSWORD": ADMIN_PASSWORD,
        "VOXAM_DATA_DIR": tmp_path_factory.mktemp("files"), "VOXAM_FAKE_PROVIDERS": True,
        "SERVER_SERVLET_SESSION_COOKIE_SECURE": False,
    })
    app = create_app(settings)
    with TestClient(app):
        yield app


def test_all_api_routes_match_java_source():
    inventory = os.path.join(os.path.dirname(__file__), "api_routes.txt")
    with open(inventory, encoding="utf-8") as contract:
        expected = set(contract.read().splitlines())
    python = {f"{method} {route.path}" for route in create_app().routes
              if route.path.startswith("/api/") for method in route.methods}
    assert python == expected
    assert len(python) == 62


def test_one_seat_focus_dedup_and_final_marks(app, monkeypatch):
    admin = Client(app)
    admin.request("POST", "/admin/accounts", 403, json={})
    admin.login("admin@college.example", ADMIN_PASSWORD)
    teacher = account(app, admin, "teacher", "TEACHER")
    student = account(app, admin, "student", "STUDENT")
    second = account(app, admin, "second", "STUDENT")
    stranger = account(app, admin, "other-teacher", "TEACHER")

    room = teacher.call("POST", "/classes", {"name": "Software engineering", "color": 13})
    classroom = f"/classes/{room['id']}"
    evaluations = classroom + "/evaluations"
    class_details = teacher.call("GET", classroom)
    assert class_details["color"] == 13 and "section" not in class_details
    for client in (student, second, student):
        client.call("POST", "/classes/join", {"code": room["code"]})
    assert len(teacher.call("GET", classroom + "/members")) == 2
    student.call("PATCH", classroom + "/color", {"color": 0}, 403)
    stranger.call("PATCH", classroom + "/color", {"color": 0}, 404)
    teacher.call("PATCH", classroom + "/color", {"color": 14}, 400)
    teacher.call("PATCH", classroom + "/color", {"color": 11})
    assert student.call("GET", classroom)["color"] == student.call("GET", "/classes")[0]["color"] == 11

    preset = {"name": "Project rubric", "criteria": [
        {"label": "Design", "description": "Explain the main design decisions.", "points": 55},
        {"label": "Testing", "description": "Describe appropriate tests.", "points": 45},
    ]}
    assert teacher.call("GET", "/rubric-presets") == []
    student.call("GET", "/rubric-presets", expected=403)
    student.call("POST", "/rubric-presets", preset, 403)
    teacher.call("POST", "/rubric-presets", dict(preset, criteria=preset["criteria"][:1]), 400)
    preset_id = teacher.call("POST", "/rubric-presets", preset)["id"]
    teacher.call("POST", "/rubric-presets", preset, 409)
    assert teacher.call("GET", "/rubric-presets") == [dict(preset, id=preset_id)]
    assert stranger.call("GET", "/rubric-presets") == []
    stranger.call("POST", "/rubric-presets", preset)

    assert teacher.profile("illustration", "fern")["avatarId"] == "fern"
    assert student.call("GET", "/classes")[0]["avatar_id"] == "fern"
    teacher.profile("illustration", "unknown", expected=400)
    teacher.profile("photo", photo=("forged.png", b"not an image", "image/png"), expected=400)
    assert teacher.session()["user"]["avatarId"] == "fern"
    webp = base64.b64decode("UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoQAAgAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA=")
    profile = student.profile("photo", photo=("profile.webp", webp, "image/webp"))
    assert profile["photoVersion"] and student.session()["user"]["photoVersion"] == profile["photoVersion"]
    photo_route = f"/profiles/{profile['id']}/photo"
    photo = teacher.request("GET", photo_route)
    assert photo.headers["content-type"] == "image/png"
    assert Image.open(BytesIO(photo.content)).size == (256, 256)
    second.request("GET", photo_route, 404)
    Client(app).request("GET", photo_route, 401)
    cleared = student.profile("initial")
    assert cleared["avatarId"] is None and cleared["photoVersion"] is None
    teacher.request("GET", photo_route, 404)

    syllabus = teacher.upload(classroom + "/materials", "syllabus.pptx", zipped(
        "ppt/slides/slide1.xml", '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:t>Architecture and data validation</a:t></p:sld>'))
    project = zipped("README.md", "# Architecture\n\nThe service validates data before writing to the repository.")
    first_project = student.upload(classroom + "/submissions", "project.zip", project)
    second_project = second.upload("/projects", "project.zip", project)
    alternate = second.upload("/projects", "alternate.zip",
                              zipped("README.md", "# Alternate project\n\nThe alternate project batches records."))
    ready = wait_for(second, "/projects", lambda value: len(value) == 2 and all(item["status"] == "READY" for item in value))
    assert ready[0]["id"] == alternate
    assert len(student.call("GET", "/projects")) == 1
    teacher.call("GET", "/projects", expected=403)
    assert len(teacher.call("GET", classroom + "/materials")) == 1
    teacher.call("GET", f"/materials/{first_project}/preview", expected=404)
    assert "Architecture and data validation" in teacher.call("GET", f"/materials/{syllabus}/preview")["text"]
    time_now = datetime.now(timezone.utc)

    def publish(**changes):
        settings = {
            "title": "Architecture viva", "opensAt": (time_now - timedelta(minutes=1)).isoformat(),
            "closesAt": (time_now + timedelta(hours=1)).isoformat(), "syllabusId": syllabus,
            "passMark": 50, "initialSeconds": 15, "capSeconds": 60, "difficulty": 3, "difficultyFloor": 1,
            "requiresProject": True,
            "criteria": [{"label": "Architecture", "description": "Explain the approach", "points": 100}],
        } | changes
        id = teacher.call("POST", evaluations, settings)["id"]
        if "maxQuestions" in changes:
            assert teacher.call("GET", f"/evaluations/{id}/draft")["max_questions"] == changes["maxQuestions"]
            teacher.call("PATCH", f"/evaluations/{id}", settings)
        teacher.call("POST", f"/evaluations/{id}/publish")
        return id

    evaluation = publish()
    evaluation_path = f"/evaluations/{evaluation}"
    student.call("POST", evaluation_path + "/attempts", expected=400)
    student.call("POST", evaluation_path + "/attempts", {"projectId": second_project}, 409)
    first = prepare(student, evaluation, first_project)
    other = prepare(second, evaluation, second_project)
    assert other == prepare(second, evaluation, alternate)
    teacher.call("GET", first + "/review/project", expected=409)
    student.call("POST", first + "/start", TEXT_START)
    second.call("POST", other + "/start", TEXT_START, 409)
    second.call("GET", first, expected=404)
    event = {"key": "first", "kind": "fullscreen_exit"}
    student.call("POST", first + "/events", event)
    assert student.call("POST", first + "/events", event)["incidents"] == 1
    student.call("POST", first + "/events", {"key": "second", "kind": "window_blur"})
    closed = student.call("POST", first + "/events", {"key": "third", "kind": "page_hidden"})
    assert (closed["state"], closed["reason"]) == ("EVALUATED", "focus_limit")
    first_review = teacher.call("GET", first + "/review")
    assert first_review["project_label"] == "project.zip"
    assert "The service validates data" in teacher.call("GET", first + "/review/project")["text"]
    second.call("GET", first + "/review/project", expected=403)
    assert len(first_review["events"]) == 3 and first_review["ai_mark"] == 0

    def mark(path, points, review=None):
        review = review or teacher.call("GET", path + "/review")
        body = {"mark": points, "version": review["version"], "reason": "Teacher assessment"}
        teacher.call("POST", path + "/finalize", body)
        return body

    first_mark = mark(first, 18, first_review)
    teacher.call("POST", first + "/finalize", first_mark)
    teacher.call("POST", first + "/finalize", dict(first_mark, mark=19), 409)
    assert student.call("GET", first)["final_mark"] == 18
    assert len(teacher.call("GET", first + "/review")["revisions"]) == 1
    assert not teacher.call("GET", evaluations)[0]["all_students_graded"]

    def wait_ready(path, position=1):
        return wait_for(second, path, lambda value: value.get("turn", {}).get("status") == "READY"
                        and value["turn"]["position"] == position)

    def update(sql, *params):
        with app.state.db.begin() as db:
            execute(db, sql, *params)

    second.call("POST", other + "/start", VOICE_START)
    active = wait_ready(other)
    turn = active["turn"]["id"]
    turn_path = f"/turns/{turn}"
    second.call("POST", turn_path + "/language", {"language": "hi-IN"})
    assert wait_ready(other)["turn"]["language"] == "hi-IN"
    second.request("GET", turn_path + "/question-audio", 404)
    second.call("POST", turn_path + "/ready")
    second.call("POST", turn_path + "/recording/start")
    second.wav(turn_path + "/audio-parts/0", little_wave())
    second.wav(turn_path + "/audio-parts/0", little_wave())
    second.wav(turn_path + "/audio-parts/0", little_wave(1), 409)
    reset = second.call("POST", turn_path + "/recording/reset?take=0")["turn"]
    assert reset["recording_take"] == 1 and reset["next_part"] == 0
    second.call("POST", turn_path + "/recording/start")
    for index in range(4):
        second.wav(f"{turn_path}/audio-parts/{index}?take=1", little_wave(index))
    live = wait_for(second, other, lambda value: "validates" in value["turn"]["live_transcript"])
    assert live["turn"]["next_part"] == 4
    edited = "I checked the input and then wrote the result."
    second.call("PUT", turn_path + "/draft?take=1", {"answer": edited})
    update("update attempt set heartbeat_at=? where id=?", now() - 13000, active["id"])
    paused = second.call("POST", other + "/heartbeat")
    assert (paused["state"], paused["turn"]["next_part"], paused["turn"]["answer_draft"]) == ("PAUSED", 4, edited)
    second.call("POST", other + "/resume", {"fullscreen": True})
    second.call("POST", turn_path + "/ready")
    second.call("POST", turn_path + "/recording/stop?take=1")
    assert second.call("POST", other + "/end", {"action": "submit", "take": 1, "turnId": turn})["reason"] == "submitted_early"
    wait_for(second, other, lambda value: value["state"] == "EVALUATED")
    grade = teacher.call("GET", other + "/review")
    assert grade["ai_mark"] == 100
    scored = grade["turns"][0]
    assert "validates" in scored["transcript"] and scored["answer_text"] == edited and scored["audio_count"] == 1
    recording = teacher.request("GET", turn_path + "/answer-audio").content
    assert len(recording) == 52 and struct.unpack_from("<I4h", recording, 40) == (8, 0, 1, 2, 3)
    ranged = teacher.request("GET", turn_path + "/answer-audio", 206, headers={"Range": "bytes=44-47"})
    assert ranged.content == recording[44:48] and ranged.headers["content-range"] == "bytes 44-47/52"
    teacher.request("GET", turn_path + "/answer-audio", 416, headers={"Range": "bytes=100-"})
    with app.state.db.begin() as db:
        assert scalar(db, "select count(*) from audio_part where turn_id=?", turn) == 0
    assert not student.call("GET", evaluations)[0]["all_students_graded"]
    mark(other, 100, grade)
    for client in (teacher, student, second):
        assert client.call("GET", evaluations)[0]["all_students_graded"]

    another = publish()
    leaving = prepare(second, another, alternate)
    second.call("POST", leaving + "/start", TEXT_START)
    gave_up = second.call("POST", leaving + "/end", {"action": "give_up"})
    assert (gave_up["reason"], gave_up["state"]) == ("gave_up", "EVALUATED")
    mark(leaving, 0)
    incomplete = teacher.call("GET", evaluations)[0]
    assert incomplete["id"] == another and not incomplete["all_students_graded"]
    assert "The alternate project batches records" in teacher.call("GET", leaving + "/review/project")["text"]
    assert "The alternate project batches records" not in teacher.call("GET", other + "/review/project")["text"]

    live_eval = publish(initialSeconds=45, maxQuestions=2)
    interview = prepare(second, live_eval, second_project)
    original = app.state.providers.question
    failures = iter([True, False])

    def fail_once(*args):
        if next(failures, False):
            raise RateLimited(2500)
        return original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(app.state.providers, "question", fail_once)
        live = second.call("POST", interview + "/start", dict(VOICE_START, liveInterview=True))
        assert live["live_interview"] and live["running"]
        backoff = wait_for(second, interview, lambda value: value.get("rate_limit_wait_ms", 0) > 0)
        assert not backoff["stalled"] and not backoff["running"]
        second.call("POST", interview + "/retry")
        assert second.call("GET", interview)["rate_limit_wait_ms"] > 0
        second.call("POST", interview + "/end", {"action": "submit"}, 409)
        prior = None
        for position in (1, 2):
            view = wait_ready(interview, position)
            assert "rate_limit_wait_ms" not in view and view["running"]
            question = view["turn"]["id"]
            assert question != prior
            prior = question
            question_path = f"/turns/{question}"
            second.call("POST", question_path + "/recording/start", expected=409)
            second.call("POST", question_path + "/ready")
            second.call("POST", question_path + "/recording/start")
            second.wav(question_path + "/audio-parts/0", little_wave(position))
            second.call("POST", question_path + "/finish", {"take": 0})
            correction = wait_for(second, interview, lambda value: value["turn"]["status"] == "REVIEW")
            assert correction["turn"]["has_answer_audio"]
            second.call("PUT", question_path + "/draft?take=0", {"answer": f"{edited} Answer {position}"})
            update("update turn set review_until=0 where id=?", question)
            second.call("POST", interview + "/heartbeat")
    reached = wait_for(second, interview, lambda value: value["state"] == "AWAITING_END")
    assert reached["reason"] == "question_limit"
    teacher.call("GET", interview + "/review", expected=409)
    assert second.call("POST", interview + "/end", {"action": "complete"})["state"] == "EVALUATED"
    turns = teacher.call("GET", interview + "/review")["turns"]
    assert len(turns) == 2 and turns[0]["answer_id"] != turns[1]["answer_id"]
    assert all(t["answer_submitted_at"] and t["answer_text"].startswith(edited) and t["audio_count"] == 1 for t in turns)

    stopped_eval = publish()
    stop_path = f"/evaluations/{stopped_eval}"
    student.call("DELETE", classroom, expected=403)
    stranger.call("DELETE", classroom, expected=404)
    teacher.call("DELETE", classroom, expected=409)
    for id in (evaluation, another, live_eval):
        teacher.call("POST", f"/evaluations/{id}/stop")
    teacher.call("DELETE", classroom, expected=409)
    student.call("DELETE", f"/projects/{second_project}", expected=404)
    teacher.call("DELETE", f"/projects/{second_project}", expected=403)
    second.call("DELETE", f"/projects/{second_project}")
    assert [item["id"] for item in second.call("GET", "/projects")] == [alternate]
    assert "The service validates data" in teacher.call("GET", other + "/review/project")["text"]
    second.call("POST", stop_path + "/attempts", {"projectId": second_project}, 409)
    active_attempt = prepare(second, stopped_eval, alternate)
    setup = prepare(student, stopped_eval, first_project)
    second.call("POST", active_attempt + "/start", VOICE_START)
    stop_turn = f"/turns/{wait_ready(active_attempt)['turn']['id']}"
    second.call("POST", stop_turn + "/ready")
    second.call("POST", stop_turn + "/recording/start")
    second.wav(stop_turn + "/audio-parts/0", little_wave())
    update("update evaluation set closes_at=now()-interval '1 second' where id=?", stopped_eval)
    teacher.call("DELETE", classroom, expected=409)
    expired = next(item for item in teacher.call("GET", evaluations) if item["id"] == stopped_eval)
    assert not expired["accepting"] and expired["can_stop"]
    admin.call("POST", stop_path + "/stop", expected=403)
    teacher.call("POST", stop_path + "/stop")
    teacher.call("POST", stop_path + "/stop")
    student.call("POST", setup + "/start", TEXT_START, 409)
    assert not student.call("GET", setup)["accepting"]
    assert wait_for(second, active_attempt, lambda value: value["state"] == "EVALUATED")["reason"] == "evaluation_stopped"
    assert teacher.call("GET", active_attempt + "/review")["turns"][0]["audio_count"] == 1

    timed = publish()
    timed_attempt = prepare(second, timed, alternate)
    started = second.call("POST", timed_attempt + "/start", dict(VOICE_START, liveInterview=True))
    reading = wait_ready(timed_attempt)
    assert reading["running"] and reading["remaining_ms"] < started["remaining_ms"]
    update("update attempt set clock_at=? where id=?", now() - 16000, started["id"])
    extended = second.call("POST", timed_attempt + "/heartbeat")
    assert extended["state"] == "EXTENDED" and extended["turn"]["id"] == reading["turn"]["id"]
    update("update attempt set clock_at=? where id=?", now() - 61000, started["id"])
    time_limit = second.call("POST", timed_attempt + "/heartbeat")
    assert (time_limit["state"], time_limit["reason"], time_limit["running"]) == ("EVALUATED", "time_limit", False)
    teacher.call("POST", f"/evaluations/{timed}/stop")

    student_history = student.call("GET", "/history")
    assert len(student_history) == 1 and f"/attempts/{student_history[0]['id']}" == first
    assert student_history[0]["class_id"] == room["id"] and student_history[0]["started_at"]
    second_history = second.call("GET", "/history")
    assert len(second_history) == 5 and f"/attempts/{second_history[0]['id']}" == timed_attempt
    assert second_history[0]["final_mark"] is None
    results = teacher.call("GET", "/results")
    assert len(results) == 3 and results[0]["class_id"] == room["id"] and results[0]["class_name"] == "Software engineering"
    assert student.call("GET", "/results")[0]["final_mark"] == 18
    assert len(second.call("GET", "/results")) == 2
    assert len(teacher.call("GET", "/history")) == 6
    assert stranger.call("GET", "/results") == stranger.call("GET", "/history") == []
    admin.call("GET", "/history", expected=403)

    scheduled = publish(opensAt=(time_now + timedelta(hours=1)).isoformat(), closesAt=(time_now + timedelta(hours=2)).isoformat())
    teacher.call("DELETE", classroom)
    for client in (teacher, student, second):
        assert client.call("GET", "/classes") == []
        client.call("GET", classroom, expected=404)
    student.call("POST", "/classes/join", {"code": room["code"]}, 404)
    teacher.call("GET", evaluations, expected=404)
    teacher.call("POST", f"/evaluations/{scheduled}/publish", expected=404)
    teacher.call("GET", first + "/review", expected=404)
    student.call("GET", first, expected=404)
    assert teacher.call("GET", "/history") == student.call("GET", "/results") == []
    assert len(student.call("GET", "/projects")) == 1


def test_admin_membership_and_restore(app):
    admin = Client(app)
    admin.login("admin@college.example", ADMIN_PASSWORD)
    teacher = account(app, admin, "teacher-two", "TEACHER")
    student = account(app, admin, "student-two", "STUDENT")
    new_owner = account(app, admin, "owner-two", "TEACHER")
    uid = student.session()["user"]["id"]
    room = teacher.call("POST", "/classes", {"name": "Operations"})["id"]
    path = f"/classes/{room}"
    assert teacher.call("POST", path + "/join-code/rotate")["code"]
    admin.call("POST", path + "/members", {"email": "student-two@college.example"})
    assert student.call("GET", path)["id"] == room
    admin.call("DELETE", path + f"/members/{uid}")
    student.call("GET", path, expected=404)
    admin.call("POST", path + "/members", {"email": "student-two@college.example"})
    admin.call("PATCH", path + "/owner", {"email": "owner-two@college.example"})
    teacher.call("GET", path, expected=404)
    assert new_owner.call("GET", path)["teacher_id"] == new_owner.session()["user"]["id"]
    with app.state.db.begin() as db:
        evaluation = scalar(db, """
            insert into evaluation(class_id,title,opens_at,closes_at,requires_project,pass_mark,
              initial_seconds,cap_seconds,difficulty,difficulty_floor,published)
            values (?,'Restore',now()-interval '1 minute',now()+interval '1 hour',true,50,15,60,3,1,true)
            returning id
        """, room)
        id = scalar(db, "insert into attempt(evaluation_id,student_id,state) values (?,?,'INTERRUPTED') returning id",
                    evaluation, uid)
    assert new_owner.call("GET", f"/evaluations/{evaluation}/attempts")[0]["id"] == id
    assert any(value["id"] == id for value in admin.call("GET", "/admin/interrupted"))
    admin.call("POST", f"/attempts/{id}/restore")
    assert student.call("GET", f"/attempts/{id}")["state"] == "PAUSED"
    assert any(item["id"] == uid for item in admin.call("GET", "/admin/accounts"))
    admin.call("PATCH", f"/admin/accounts/{uid}", {"active": False})
    assert student.session()["user"] is None
    admin.call("PATCH", f"/admin/accounts/{uid}", {"active": True})
    code = admin.call("POST", f"/admin/accounts/{uid}/reset")["code"]
    student.call("POST", "/auth/activate", {"email": "student-two@college.example", "password": PASSWORD, "code": code})
    time.sleep(1)
    assert student.login("student-two@college.example", PASSWORD)["id"] == uid
    student.call("POST", "/auth/logout")
    assert student.session()["user"] is None


def test_scanned_pdf_and_rejected_archive(app):
    from PIL import ImageDraw, ImageFont

    admin = Client(app)
    admin.login("admin@college.example", ADMIN_PASSWORD)
    teacher = account(app, admin, "ocr-teacher", "TEACHER")
    student = account(app, admin, "ocr-student", "STUDENT")
    classroom = teacher.call("POST", "/classes", {"name": "Scanned materials"})["id"]
    path = f"/classes/{classroom}/materials"
    scan = Image.new("RGB", (1200, 800), "white")
    draw = ImageDraw.Draw(scan)
    draw.text((75, 95), "Architecture and data validation", font=ImageFont.load_default(size=52), fill="black")
    pdf = BytesIO()
    scan.save(pdf, "PDF", resolution=150)
    syllabus = teacher.upload(path, "syllabus.pdf", pdf.getvalue())
    ready = wait_for(teacher, path, lambda value: bool(value) and value[0]["status"] in {"READY", "FAILED"})
    assert ready[0]["status"] == "READY", ready[0]
    preview = teacher.call("GET", f"/materials/{syllabus}/preview")["text"]
    assert "architecture and data validation" in preview.lower()
    project = student.upload("/projects", "broken.zip", b"not an archive")
    failed = wait_for(student, "/projects", lambda value: bool(value) and value[0]["status"] == "FAILED")[0]
    assert failed["id"] == project and failed["error"]
