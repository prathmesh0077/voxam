import hashlib
import logging
import re
import shutil
import subprocess
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, File, Form, Request, UploadFile

from .api import bad, empty, java_length, java_strip, missing, required, token, user
from .classes import access
from .database import execute, row, rows, scalar

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)
MAX = 50 * 1024 * 1024
REPO = re.compile(r"https://github\.com/([a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100})/?")
CONTEXT_ORDER = ("summary", "architecture", "documentation", "functions", "classes",
                 "dependencies", "algorithms", "project-structure")
KEY = re.compile(r"[a-f0-9]{40}")


class AnalysisFailure(Exception):
    pass


def extension(name):
    return name.rsplit(".", 1)[-1].lower()


def prioritize(text, limit, topic):
    if java_length(text) <= limit:
        return text
    terms = list(dict.fromkeys(t for t in re.split("[^a-z0-9]+", topic.lower()) if len(t) >= 4))[:15]
    sections = text.split("\n\n")
    while len(sections) > 1 and not sections[-1]:
        sections.pop()
    sections.sort(key=lambda section: sum(t in section.lower() for t in terms), reverse=True)
    excerpt = ""
    for section in sections:
        if java_length(section) + java_length(excerpt) + 25 <= limit:
            excerpt += section + "\n\n"
    if not excerpt:
        excerpt = sections[0].encode("utf-16-le")[:(limit - 25) * 2].decode("utf-16-le", errors="ignore")
    return excerpt + "\n[context shortened]"


class Materials:
    def __init__(self, database, root):
        self.database = database
        self.root = root.absolute()
        self.http = httpx.Client(timeout=httpx.Timeout(15, connect=10), headers={"User-Agent": "Voxam-local"})

    def initialize(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.root.chmod(0o700)
        local_script = Path(__file__).resolve().parent / "extract.py"
        shutil.copyfile(local_script, self.root / "extract.py")
        with self.database.begin() as db:
            execute(db, "update material set status='PENDING' where status='PROCESSING'")

    def path(self, key):
        if not KEY.fullmatch(key):
            raise missing()
        return self.root / key

    def insert(self, db, id, who, kind, label, key, repo):
        return {"id": scalar(db, """
            insert into material(class_id,owner_id,kind,label,storage_key,github_repo)
            values (?,?,?,?,?,?) returning id
        """, id, who.id, kind, label, key, repo)}

    def upload(self, db, id, who, kind, file, allowed):
        name = (file.filename or "").replace(chr(92), "/").rsplit("/", 1)[-1]
        if java_length(name) > 220 or extension(name) not in allowed or not file.size or file.size > MAX:
            raise bad("Choose a supported nonempty file up to 50 MiB.")
        key = token(20)
        folder = self.path(key)
        folder.mkdir()
        try:
            with (folder / "input").open("xb") as output:
                shutil.copyfileobj(file.file, output)
            return self.insert(db, id, who, kind, name, key, None)
        except Exception:
            shutil.rmtree(folder)
            raise

    def submit(self, db, who, file, url):
        if (file is None) == (url is None or not java_strip(url)):
            raise bad("Choose one ZIP or public GitHub URL.")
        if file is not None:
            return self.upload(db, None, who, "PROJECT", file, {"zip"})
        match = REPO.fullmatch(java_strip(url))
        if not match:
            raise bad("Enter a public github.com owner/repository URL.")
        repo = match[1].removesuffix(".git")
        if repo.endswith(("/.", "/..", "/")):
            raise bad("Invalid repository name.")
        return self.insert(db, None, who, "PROJECT", repo, token(20), repo)

    def process_next(self):
        with self.database.begin() as db:
            work = row(db, """
                update material set status='PROCESSING' where id=(
                  select id from material where status='PENDING' and deleted_at is null order by id limit 1 for update skip locked)
                returning id,kind,label,storage_key,github_repo,revision
            """)
        if work is None:
            return
        id = work["id"]
        folder = self.path(work["storage_key"])
        try:
            folder.mkdir(exist_ok=True)
            source = folder / "input"
            if work["github_repo"] and not source.exists():
                self.fetch(work, source)
            self.extract(folder, "zip" if work["kind"] == "PROJECT" else extension(work["label"]))
            with source.open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            with self.database.begin() as db:
                execute(db, "update material set status='READY',digest=? where id=?", checksum, id)
            log.info("material_ready id=%s", id)
        except Exception as error:
            detail = str(error) if isinstance(error, AnalysisFailure) else "Analysis failed. Check the file and retry with a new upload."
            with self.database.begin() as db:
                execute(db, "update material set status='FAILED',error=? where id=?", detail, id)
            log.warning("material_failed id=%s type=%s", id, type(error).__name__)

    def fetch(self, work, source):
        import json

        repo, sha = work["github_repo"], work["revision"]
        if sha is None:
            metadata = json.loads(self.download(f"https://api.github.com/repos/{repo}", 100000))
            if metadata.get("private") is not False:
                raise AnalysisFailure("Only public repositories are supported.")
            branch = metadata.get("default_branch", "")
            if not re.fullmatch(r"[a-zA-Z0-9_./-]{1,150}", branch) or ".." in branch:
                raise AnalysisFailure("Upload a ZIP for this branch name.")
            sha = json.loads(self.download(f"https://api.github.com/repos/{repo}/commits/{branch}", 2000000)).get("sha", "")
            if not KEY.fullmatch(sha):
                raise AnalysisFailure("Could not resolve the public repository.")
            with self.database.begin() as db:
                execute(db, "update material set revision=? where id=?", sha, work["id"])
        if not KEY.fullmatch(sha):
            raise AnalysisFailure("Could not resolve the public repository.")
        staged = source.with_name("download")
        staged.write_bytes(self.download(f"https://codeload.github.com/{repo}/zip/{sha}", MAX))
        staged.replace(source)

    def download(self, url, limit):
        with self.http.stream("GET", url) as response:
            if response.status_code != 200:
                raise AnalysisFailure("GitHub did not return a public archive. Try a ZIP upload.")
            result = bytearray()
            deadline = time.monotonic() + 25
            for chunk in response.iter_bytes(65536):
                if time.monotonic() > deadline:
                    raise TimeoutError
                if len(result) + len(chunk) > limit:
                    raise AnalysisFailure("GitHub response exceeds its size limit.")
                result.extend(chunk)
            return bytes(result)

    def extract(self, folder, format):
        command = [
            "prlimit", "--as=1073741824", "--cpu=60", "--fsize=33554432",
            "bwrap", "--unshare-all", "--die-with-parent", "--clearenv", "--setenv", "PATH", "/usr/bin",
            "--setenv", "LANG", "C.UTF-8", "--ro-bind", "/usr", "/usr", "--tmpfs", "/dev", "--tmpfs", "/tmp",
        ]
        for device in ("/dev/null", "/dev/zero", "/dev/random", "/dev/urandom"):
            command.extend(["--dev-bind", device, device])
        for library in ("/lib", "/lib64", "/etc/fonts"):
            if Path(library).exists():
                command.extend(["--ro-bind", library, library])
        command.extend(["--bind", str(folder), "/job", "--ro-bind", str(self.root / "extract.py"),
                        "/extract.py", "--chdir", "/job", "/usr/bin/python3", "-I", "-B", "/extract.py", format])
        output = folder / "processing.log"
        try:
            with output.open("wb") as stream:
                result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=120)
        except OSError as error:
            raise AnalysisFailure("The local extraction sandbox is unavailable. Check bubblewrap and prlimit.") from error
        except subprocess.TimeoutExpired as error:
            raise AnalysisFailure("The material exceeded the extraction time limit.") from error
        if result.returncode != 0:
            with output.open(encoding="utf-8", errors="replace") as stream:
                message = stream.readline(241).rstrip("\r\n")
            if message.startswith("bwrap:"):
                raise AnalysisFailure("The local extraction sandbox could not start. Check user namespace support.")
            raise AnalysisFailure(message if 0 < java_length(message) <= 240 else "The material could not be read.")
        output.unlink(missing_ok=True)

    def context(self, material, budget, topic):
        folder = self.path(material["storage_key"])
        if material["kind"] == "SYLLABUS":
            return prioritize((folder / "syllabus.txt").read_text(), budget, topic)
        result = ""
        for entry in CONTEXT_ORDER:
            limit = min(budget - java_length(result), budget // 7)
            if limit <= 50:
                break
            name = f"{entry}.txt"
            result += f"{name}\n" + prioritize((folder / name).read_text(), limit - 30, topic) + "\n\n"
        return result

    def project_text(self, key):
        folder = self.path(key)
        return "\n\n".join(f"{entry}.txt\n" + (folder / f"{entry}.txt").read_text() for entry in CONTEXT_ORDER)


@router.get("/classes/{id}/materials")
def list_materials(id: int, request: Request):
    who = user(request)
    with request.app.state.db.begin() as db:
        access(db, id, who)
        return rows(db, """
            select id,kind,label,digest,revision,status,error,created_at from material
            where class_id=? and kind='SYLLABUS' order by id desc
        """, id)


@router.get("/projects")
def projects(request: Request):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        return rows(db, """
            select id,label,revision,status,error,created_at from material
            where owner_id=? and kind='PROJECT' and deleted_at is null order by id desc
        """, student.id)


@router.delete("/projects/{id}")
def delete_project(id: int, request: Request):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        if not execute(db, """
            update material set deleted_at=coalesce(deleted_at,now()) where id=? and owner_id=? and kind='PROJECT'
        """, id, student.id).rowcount:
            raise missing()
    return empty()


@router.post("/classes/{id}/submissions")
def submit_for_class(id: int, request: Request, file: UploadFile | None = File(None), url: str | None = Form(None)):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        access(db, id, student)
        return request.app.state.materials.submit(db, student, file, url if url is not None else request.query_params.get("url"))


@router.post("/projects")
def submit(request: Request, file: UploadFile | None = File(None), url: str | None = Form(None)):
    student = user(request, "STUDENT")
    with request.app.state.db.begin() as db:
        return request.app.state.materials.submit(db, student, file, url if url is not None else request.query_params.get("url"))


@router.post("/classes/{id}/materials")
def syllabus(id: int, request: Request, file: UploadFile = File()):
    teacher = user(request, "TEACHER")
    with request.app.state.db.begin() as db:
        access(db, id, teacher)
        return request.app.state.materials.upload(db, id, teacher, "SYLLABUS", file, {"pdf", "pptx"})


@router.get("/materials/{id}/preview")
def preview(id: int, request: Request):
    who = user(request, "TEACHER", "ADMIN")
    with request.app.state.db.begin() as db:
        material = required(row(db, "select * from material where id=? and kind='SYLLABUS' and status='READY'", id))
        access(db, material["class_id"], who)
    return {"text": request.app.state.materials.context(material, 8000, "")}
