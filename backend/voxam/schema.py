import zlib
from pathlib import Path

from alembic import command, op
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.schema import CreateSchema

from .database import execute, rows, scalar

MIGRATIONS = Path(__file__).with_name("migrations")
VERSIONS = {int(file.name.split("__")[0][1:]): file for file in (MIGRATIONS / "sql").glob("*.sql")}
TABLES_V1 = frozenset({
    "account", "classroom", "membership", "material", "evaluation", "criterion",
    "attempt", "attempt_source", "turn", "evidence", "exam_event", "mark_revision", "audio_part",
})
VERSIONED_COLUMNS = {
    2: {"account": {"avatar_id", "photo_key"}},
    3: {"turn": {"answer_text", "answer_audio_key", "recording_take", "stt_retry_at", "stt_incomplete"}},
    4: {"attempt": {"live_interview"}, "turn": {"last_audio_at", "review_until", "review_limit", "answer_id",
                                               "answer_submitted_at", "answer_duration_ms"}},
    5: {"evaluation": {"stopped_at"}},
    7: {"classroom": {"deleted_at"}},
    8: {"material": {"deleted_at"}, "attempt": {"rate_limit_until"}},
    9: {"evaluation": {"max_questions"}},
    10: {"attempt": {"started_at"}},
}


def apply_sql(name):
    connection = op.get_bind()
    with connection.connection.driver_connection.cursor() as cursor:
        cursor.execute((MIGRATIONS / "sql" / name).read_text(encoding="utf-8"), prepare=False)


def flyway_checksum(path):
    checksum = 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        checksum = zlib.crc32(line.encode(), checksum)
    return checksum if checksum < (1 << 31) else checksum - (1 << 32)


def flyway_version(db):
    history = rows(db, """
        select version,script,checksum,success,type from flyway_schema_history order by installed_rank
    """)
    applied = []
    for entry in history:
        if entry["version"] is None and entry["type"] == "SCHEMA" and entry["success"]:
            continue
        if entry["type"] != "SQL" or not entry["success"] or entry["version"] != str(len(applied) + 1):
            raise RuntimeError("Voxam could not verify the Flyway migration history.")
        version = len(applied) + 1
        source = VERSIONS.get(version)
        if source is None or entry["script"] != source.name or entry["checksum"] != flyway_checksum(source):
            raise RuntimeError(f"Voxam could not verify Flyway migration {version}.")
        applied.append(version)
    if not applied:
        raise RuntimeError("Voxam found an empty Flyway migration history.")
    return applied[-1]


def validate_schema(db, tables, version):
    expected = TABLES_V1 | ({"rubric_preset"} if version >= 11 else set())
    if not expected <= tables or (version < 11 and "rubric_preset" in tables):
        raise RuntimeError("The Voxam tables do not match the recorded database version.")
    inspector = inspect(db)
    columns = {table: {item["name"]: item for item in inspector.get_columns(table)} for table in expected}
    nullable = ((5, "material", "class_id"), (6, "classroom", "section"))
    for number, table, column in nullable:
        if columns[table].get(column, {}).get("nullable") != (number <= version):
            raise RuntimeError(f"Voxam schema nullability differs at {table}.{column}.")
    for number, changes in VERSIONED_COLUMNS.items():
        for table, names in changes.items():
            existing = names.intersection(columns[table])
            if existing != (names if number <= version else set()):
                raise RuntimeError(f"Voxam schema columns differ from migration {number}.")
    indexes = inspector.get_indexes("attempt")
    if not any(item["name"] == "one_exam_seat" and item["unique"] and item["dialect_options"].get("postgresql_where") for item in indexes):
        raise RuntimeError("Voxam could not verify the one-exam-seat index.")
    if not scalar(db, """
        select exists(select 1 from pg_trigger where tgrelid='attempt'::regclass and tgname='attempt_touch' and not tgisinternal)
    """):
        raise RuntimeError("Voxam could not verify the attempt update trigger.")


def migrate(database, settings):
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    # Create the same named schema the original launcher selected on a fresh install.
    named = settings.configured_schema()
    if named:
        with database.begin() as db:
            if not scalar(db, "select exists(select 1 from pg_namespace where nspname=?)", named):
                db.execute(CreateSchema(named, if_not_exists=True))
        database.engine.dispose()
    with database.begin() as db:
        config.attributes["connection"] = db
        execute(db, "select pg_advisory_xact_lock(hashtext('voxam:' || current_schema()))")
        tables = set(inspect(db).get_table_names())
        flyway = flyway_version(db) if "flyway_schema_history" in tables else None
        if "alembic_version" in tables:
            revision = scalar(db, "select version_num from alembic_version")
            versions = {f"voxam_{number:02d}": number for number in VERSIONS}
            version = versions.get(revision)
            if version is None or (flyway and flyway > version):
                raise RuntimeError("The Voxam database migration histories disagree.")
            validate_schema(db, tables, version)
        elif flyway:
            validate_schema(db, tables, flyway)
            command.stamp(config, f"voxam_{flyway:02d}")
        elif tables:
            raise RuntimeError("Voxam requires an empty schema or a verified migration history.")
        command.upgrade(config, "head")
        validate_schema(db, set(inspect(db).get_table_names()), max(VERSIONS))
