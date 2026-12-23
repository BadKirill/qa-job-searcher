import argparse
import hashlib
import json
import re

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from qa_job_bot import pg_schema as s
from qa_job_bot.openai_config import private_text
from qa_job_bot.pg_database import Database
from qa_job_bot.web_store import StoreError

CHECKS = (
    "owner_history",
    "search_professions",
    "personal_states",
    "candidate_templates",
    "conversations",
    "documents",
    "access_isolation",
)
BETA_SEATS = ("beta_user_id", "second_beta_user_id", "third_beta_user_id", "fourth_beta_user_id")


def lock(connection):
    connection.execute(
        insert(s.runtime_control).values(key="pilot", payload={}).on_conflict_do_nothing()
    )
    return dict(
        connection.execute(
            select(s.runtime_control.c.payload)
            .where(s.runtime_control.c.key == "pilot")
            .with_for_update()
        ).scalar_one()
    )


def save(connection, state):
    connection.execute(
        s.runtime_control.update().where(s.runtime_control.c.key == "pilot").values(payload=state)
    )


def beta_user_ids(state):
    return tuple(state[seat] for seat in BETA_SEATS if state.get(seat))


def enabled_users(excluding=()):
    return select(s.users).where(s.users.c.disabled.is_(False), s.users.c.id.not_in(excluding))


def reserved(connection, *, excluding=(), activated=False):
    query = enabled_users(excluding).with_only_columns(func.count(), maintain_column_froms=True)
    if activated:
        query = query.where(s.users.c.password_hash.is_not(None))
    return connection.execute(query).scalar_one()


def next_beta_seat_available(connection, limit, beta_ids):
    assigned = len(beta_ids)
    if assigned < 2:
        return reserved(connection, activated=True) == limit + assigned
    if assigned >= len(BETA_SEATS):
        return False
    later_ids = beta_ids[1:]
    enabled = connection.execute(
        select(func.count()).where(s.users.c.id.in_(later_ids), s.users.c.disabled.is_(False))
    ).scalar_one()
    return (
        enabled == len(later_ids)
        and reserved(connection, excluding=later_ids, activated=True) == limit + 1
    )


def guard_admission(connection, state, user_id, *, invited_by=None):
    limit = state.get("limit")
    if limit is None:
        return
    if state.get("phase") != "pair":
        if reserved(connection) >= limit:
            raise StoreError("Все 20 мест закрытого пилота заняты.", 409)
        return
    beta_ids = beta_user_ids(state)
    if user_id in beta_ids or reserved(connection, excluding=beta_ids) < limit:
        return
    assigned = len(beta_ids)
    if assigned == len(BETA_SEATS):
        raise StoreError(
            "Все шесть мест закрытого пилота зарезервированы. "
            "Для расширения нужна проверка двух основных аккаунтов.",
            409,
        )
    if invited_by == state["owner_id"] and next_beta_seat_available(connection, limit, beta_ids):
        save(connection, {**state, BETA_SEATS[assigned]: user_id})
        return
    if assigned == 3:
        raise StoreError(
            "Владелец может пригласить шестого участника, когда первые три аккаунта активны, "
            "а четвёртый и пятый включены.",
            409,
        )
    if assigned == 2:
        raise StoreError(
            "Четвёртое место закреплено за бета-тестером. "
            "Владелец может пригласить ещё одного, когда первые три аккаунта активны "
            "и четвёртый включён.",
            409,
        )
    if assigned:
        raise StoreError(
            "Третье место закреплено за бета-тестером. "
            "Владелец может пригласить ещё одного после активации трёх аккаунтов.",
            409,
        )
    raise StoreError(
        "Сначала завершите проверку владельца и второго участника. "
        "Пригласить одного бета-тестера владелец может после активации обоих аккаунтов.",
        409,
    )


class Pilot:
    def __init__(self, database):
        self.database = database

    def status(self):
        with self.database.transaction() as connection:
            state = (
                connection.execute(
                    select(s.runtime_control.c.payload).where(s.runtime_control.c.key == "pilot")
                ).scalar_one_or_none()
                or {}
            )
            count = reserved(connection)
            limit = state.get("limit")
            if state.get("phase") == "pair":
                beta_ids = beta_user_ids(state)
                if next_beta_seat_available(connection, limit, beta_ids):
                    limit += 1
                limit += len(beta_ids)
        return {
            "phase": state.get("phase", "not_started"),
            "limit": limit,
            "reserved": count,
            "pair_verified": bool(state.get("evidence_hash")),
        }

    def begin(self, owner_id):
        with self.database.transaction() as connection:
            state = lock(connection)
            if state:
                if state.get("phase") != "pair" or state.get("owner_id") != owner_id:
                    raise StoreError(
                        "Пилот уже настроен. Автоматическое повторное переключение запрещено.", 409
                    )
            else:
                owner = (
                    connection.execute(
                        select(s.users).where(
                            s.users.c.id == owner_id,
                            s.users.c.role == "admin",
                            s.users.c.disabled.is_(False),
                        )
                    )
                    .mappings()
                    .first()
                )
                if owner is None or reserved(connection) != 1:
                    raise StoreError(
                        "Начните пилот с единственного активного владельца-администратора.", 409
                    )
                save(connection, {"phase": "pair", "owner_id": owner_id, "limit": 2})
        return self.status()

    def expand(self, evidence):
        if (
            not isinstance(evidence, dict)
            or set(evidence) != {"owner_id", "tester_id", "source_hash", "checks"}
            or not isinstance(evidence["checks"], dict)
            or set(evidence["checks"]) != set(CHECKS)
            or any(evidence["checks"][name] is not True for name in CHECKS)
            or any(
                not isinstance(evidence[key], str) or not evidence[key]
                for key in ("owner_id", "tester_id", "source_hash")
            )
            or not re.fullmatch(r"[a-f0-9]{64}", evidence["source_hash"])
        ):
            raise StoreError("Нужен полный отчёт проверки двух аккаунтов.", 422)
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
        with self.database.transaction() as connection:
            state = lock(connection)
            if state.get("phase") != "pair":
                if state.get("phase") != "cohort" or state.get("evidence_hash") != digest:
                    raise StoreError("Сначала включите проверку двух аккаунтов.", 409)
            else:
                users = connection.execute(enabled_users(beta_user_ids(state))).mappings().all()
                ids = {row["id"] for row in users if row["password_hash"] is not None}
                imported = connection.execute(
                    select(s.import_runs.c.source_hash).where(
                        s.import_runs.c.user_id == evidence["owner_id"],
                        s.import_runs.c.source_hash == evidence["source_hash"],
                    )
                ).first()
                if (
                    state["owner_id"] != evidence["owner_id"]
                    or evidence["owner_id"] == evidence["tester_id"]
                    or ids != {evidence["owner_id"], evidence["tester_id"]}
                    or len(users) != 2
                    or imported is None
                ):
                    raise StoreError(
                        "Отчёт не соответствует импортированной истории и двум активным аккаунтам.",
                        409,
                    )
                save(connection, {**state, "phase": "cohort", "limit": 20, "evidence_hash": digest})
        return self.status()


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    begin = commands.add_parser("begin")
    begin.add_argument("--owner-id", required=True)
    expand = commands.add_parser("expand")
    expand.add_argument("--evidence", type=Path, required=True)
    arguments = parser.parse_args()
    database = Database.from_env()
    try:
        pilot = Pilot(database)
        if arguments.command == "begin":
            result = pilot.begin(arguments.owner_id)
        elif arguments.command == "expand":
            result = pilot.expand(json.loads(private_text(arguments.evidence, 4096)))
        else:
            result = pilot.status()
        print(json.dumps(result))
    except (StoreError, OSError, ValueError, KeyError, SQLAlchemyError) as error:
        print(
            json.dumps(
                {
                    "error": "pilot_unavailable",
                    "detail": str(error)
                    if isinstance(error, StoreError)
                    else "Проверьте подключение, аргументы и приватный отчёт.",
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1) from None
    finally:
        database.close()


if __name__ == "__main__":
    main()
