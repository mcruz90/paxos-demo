"""Direct constraint checks for immutable review history, using synthetic rows only."""

import json
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_review_replacement import park_ok

pytestmark = pytest.mark.postgres


def clone(conn, table, changes):
    conn.execute(
        sql.SQL("""INSERT INTO {t}
        SELECT (jsonb_populate_record(NULL::{t}, to_jsonb(r) || %s::jsonb)).*
        FROM {t} r LIMIT 1""").format(t=sql.Identifier(table)),
        (json.dumps(changes),),
    )


@pytest.mark.parametrize(
    "invalid",
    [
        "released",
        "superseded",
        "alias",
        "draft",
        "mutate_target",
        "missing_header",
        "gap",
        "backwards",
        "reversed_replacement",
        "second_replacement",
    ],
)
def test_r9_direct_history_constraints(review_client, bound_case, invalid):
    target, case = bound_case
    park_ok(review_client)
    if invalid == "second_replacement":
        park_ok(review_client, 2, 1)
    with connection_for(target) as conn:
        # A missing amendment is a baseline failure, never an expected constraint error.
        columns = conn.execute("""SELECT column_name FROM information_schema.columns
            WHERE table_schema=current_schema() AND table_name='case_artifact_review_events'""").fetchall()
        assert ("review_seq",) in columns, "case-local review sequence is absent"
        seq = (
            conn.execute("SELECT max(review_seq) FROM case_artifact_review_events").fetchone()[0]
            + 1
        )
        attempt = 3
        artifact = str(uuid4())
        header = {
            "attempt": attempt,
            "correlation_id": f"{case}:a{attempt}",
            "artifact_id": artifact,
            "review_seq": seq,
        }
        version = {"artifact_id": artifact}
        clone(conn, "case_artifact_versions", version)
        if invalid == "draft":
            clone(conn, "case_artifact_versions", version | {"version": 2, "parent_version": 1})
        with pytest.raises(psycopg.IntegrityError) as error, conn.transaction():
            if invalid in ("released", "superseded"):
                if invalid == "released":
                    header.update(state="released", released_version=1)
                else:
                    header.update(state="superseded", superseded_by_attempt=4)
                clone(conn, "case_artifact_reviews", header)
                conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
            elif invalid in ("alias", "draft", "second_replacement"):
                if invalid == "alias":
                    del header["artifact_id"]
                elif invalid == "draft":
                    header["draft_version"] = 2
                else:
                    header["replaces_attempt"] = 1
                clone(conn, "case_artifact_reviews", header)
            elif invalid == "mutate_target":
                conn.execute(
                    "UPDATE case_artifact_reviews SET review_seq=%s,replaces_attempt=1 WHERE attempt=1",
                    (seq,),
                )
            elif invalid == "reversed_replacement":
                clone(
                    conn,
                    "case_artifact_reviews",
                    header | {"replaces_attempt": 1, "review_seq": seq + 1},
                )
                conn.execute(
                    """UPDATE case_artifact_reviews SET state='superseded',
                    superseded_by_attempt=3,review_seq=%s WHERE attempt=1""",
                    (seq,),
                )
                clone(
                    conn,
                    "case_artifact_review_events",
                    {
                        "action": "review_superseded",
                        "review_seq": seq,
                        "replacement_attempt": 3,
                        "idempotency_key": "supersede",
                    },
                )
            else:
                value = {"backwards": seq - 1, "gap": seq + 1, "missing_header": seq}[invalid]
                clone(conn, "case_artifact_review_events", {"review_seq": value})
        if invalid == "reversed_replacement":
            assert error.value.diag.message_primary == "supersede_before_replacement_park"
            assert conn.execute("SELECT attempt,state FROM case_artifact_reviews").fetchall() == [
                (1, "pending")
            ]


def test_upgrade_from_0007_and_refuse_prior_0008_checksum(isolated_database):
    from storage.migrate import apply_migrations
    from storage.migration_files import MigrationError
    from tests.integration.test_postgres_foundation import MIGRATIONS

    with connection_for(isolated_database) as conn:
        assert apply_migrations(conn, MIGRATIONS[:-1])[-1] == "0007"
    with connection_for(isolated_database) as conn:
        assert apply_migrations(conn, MIGRATIONS) == ("0008",)
    with connection_for(isolated_database) as conn:
        assert apply_migrations(conn, MIGRATIONS) == ()
        old = "717b45076125907b68777cd2b13b7a6465cdbc5b600baaa652f5d407a81428fe"
        conn.execute(
            "UPDATE clearauth_schema_migrations SET sha256=%s WHERE version='0008'", (old,)
        )
        with pytest.raises(MigrationError, match="migration_checksum_mismatch"):
            apply_migrations(conn, MIGRATIONS)
        assert conn.execute(
            "SELECT sha256 FROM clearauth_schema_migrations WHERE version='0008'"
        ).fetchone() == (old,)
