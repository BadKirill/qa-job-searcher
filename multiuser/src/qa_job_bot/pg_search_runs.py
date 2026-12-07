import copy
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from functools import cache
from math import inf
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from qa_job_bot import pg_schema as s
from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match
from qa_job_bot.matching import LEGACY_WEAK_MATCH_REASON
from qa_job_bot.models import utcnow
from qa_job_bot.pg_access import OwnedRepository, upsert
from qa_job_bot.pg_jobs import PublicJobRepository, public_payload
from qa_job_bot.posting_details import last_confirmed_posting, posting_observation_key
from qa_job_bot.search_models import AGGREGATORS, SearchSpec, public_search_profile
from qa_job_bot.search_pipeline import load_job, personal_match, source_key
from qa_job_bot.source_catalog import source_queries
from qa_job_bot.source_http import MAX_RUN_SOURCES
from qa_job_bot.source_links import ATS_KINDS
from qa_job_bot.utils import parse_datetime
from qa_job_bot.web_store import StoreError, digest
from qa_job_bot.work_time import display_work_time

WINDOWED_SOURCES = {*AGGREGATORS, "remote_ok", "telegram"}


def search_card(job, source, result, profile, day, freshness="fresh"):
    return {
        "job": public_payload(job),
        "source": source,
        "freshness": freshness,
        "fetched_at": source["fetched_at"],
        "location_status": result.location_status,
        "location_code": result.location_code,
        "work_time": display_work_time(job.description, profile.availability, day),
        "reasons": result.reasons,
    }


class PersonalSearchRuns(OwnedRepository):
    def enqueue_search(self, request_id=None):
        with self.write() as connection:
            return self.enqueue_search_in(connection, request_id)

    def enqueue_search_in(self, connection, request_id=None):
        request_id = request_id or str(uuid4())
        request = {"operation": "personal-search"}
        prior = self.requested_id(connection, request_id, request)
        if prior:
            return self.task_data(connection, prior)
        state = self.preferences_in(connection)
        if not state["search_profile"]["configured"]:
            raise StoreError("Сначала настройте профиль поиска в разделе «Настройки поиска».", 409)
        sources = [row for row in state["sources"]["items"] if row["enabled"] and row["valid"]]
        if not sources:
            raise StoreError("Настройте и включите источники в разделе «Настройки поиска».", 409)
        if len(sources) > MAX_RUN_SOURCES:
            raise StoreError("В одном поиске можно включить не более 128 источников.", 409)
        inputs = {
            "profile_version": state["search_profile"]["version"],
            "profile_name": state["search_profile"].get("name"),
            "profile_id": state["search_profile"]["id"],
            "profile_generation": state["search_profile"]["generation"],
            "sources_version": state["sources"]["version"],
            "profile": state["search_profile"]["profile"],
            "sources": sources,
        }
        scope = f"search:{inputs['profile_generation']}:{inputs['sources_version']}"
        task_id = self.enqueue_in(
            connection, "search", scope, {"search_inputs": inputs}, request_id, request
        )
        exists = connection.execute(
            select(s.search_runs.c.id).where(
                self.owned(s.search_runs), s.search_runs.c.id == task_id
            )
        ).first()
        if not exists:
            connection.execute(
                s.search_runs.insert().values(
                    id=task_id,
                    user_id=self.user_id,
                    profile_version=str(inputs["profile_version"]),
                    payload={"inputs": inputs, "state": "pending", "published": False},
                )
            )
        self.put_setting(connection, "latest_search_requested", task_id)
        return self.task_data(connection, task_id)

    def search_run_data(self, connection, run_id):
        row = self.row(connection, s.search_runs, run_id, "Поиск не найден.")
        task = (
            connection.execute(
                select(s.tasks.c.status, s.tasks.c.error).where(
                    self.owned(s.tasks), s.tasks.c.id == run_id
                )
            )
            .mappings()
            .first()
        )
        data = copy.deepcopy(row["payload"])
        if criteria := data.get("inputs", {}).get("profile"):
            data["inputs"]["profile"] = public_search_profile(criteria)
        source_inputs = {
            source["id"]: source for source in data.get("inputs", {}).get("sources", [])
        }
        for source in data.get("sources", []):
            original = source_inputs.get(source["id"], {})
            handle = original.get("config", {}).get("handle")
            if original.get("kind") == "telegram" and handle:
                source["name"] = f"Telegram · @{handle}"
        if data.get("sources"):
            data["errors"] = [
                f"{source['name']}: {source['error']}"
                for source in data["sources"]
                if source.get("error")
            ]
        data.update(
            id=run_id,
            created_at=row["created_at"].isoformat(),
            completed_at=row["completed_at"].isoformat() if row["completed_at"] else None,
            profile_version=row["profile_version"],
            task_status=task["status"] if task else "ready",
            task_error=task["error"] if task else None,
        )
        if "count" not in data:
            data["count"] = connection.execute(
                select(func.count())
                .select_from(s.search_run_jobs)
                .where(self.owned(s.search_run_jobs), s.search_run_jobs.c.run_id == run_id)
            ).scalar_one()
        if row["completed_at"] is None and task:
            data["state"] = task["status"]
        return data

    def search_run(self, run_id):
        with self.read() as connection:
            data = self.search_run_data(connection, run_id)
            data["count"] = len(
                connection.execute(
                    select(s.search_run_jobs.c.job_id).where(
                        self.owned(s.search_run_jobs), s.search_run_jobs.c.run_id == run_id
                    )
                ).all()
            )
            return data

    def search_runs(self, page=1):
        with self.read() as connection:
            ids = (
                connection.execute(
                    select(s.search_runs.c.id)
                    .where(self.owned(s.search_runs))
                    .order_by(s.search_runs.c.created_at.desc(), s.search_runs.c.id.desc())
                    .offset((page - 1) * 20)
                    .limit(21)
                )
                .scalars()
                .all()
            )
            return {
                "items": [self.search_run_data(connection, key) for key in ids[:20]],
                "page": page,
                "has_more": len(ids) > 20,
            }

    def recent_source_fetches(self, connection, sources, now):
        wanted = {
            source["id"]: source["key"] for source in sources if source["kind"] in WINDOWED_SOURCES
        }
        if not wanted:
            return {}
        fetches = {}
        recent_runs = connection.execute(
            select(s.search_runs.c.payload)
            .where(
                self.owned(s.search_runs),
                s.search_runs.c.completed_at >= now - timedelta(days=7),
                s.search_runs.c.payload["published"].as_boolean().is_(True),
            )
            .order_by(s.search_runs.c.completed_at.desc())
            .limit(5)
        ).scalars()
        for run in recent_runs:
            for source in run.get("sources", []):
                if source["count"] and wanted.get(source["id"]) == source["key"]:
                    fetches[source["fetch_id"]] = source
                    wanted.pop(source["id"])
        return fetches

    def saved_public_candidates(self, connection, sources, omitted, now):
        fetches = self.recent_source_fetches(connection, sources, now)
        if not fetches:
            return
        checks = self.setting(connection, "posting_checks", {})
        rows = connection.execute(
            select(s.jobs.c.id, s.jobs.c.payload, s.source_fetch_jobs.c.fetch_id)
            .join(s.source_fetch_jobs, s.source_fetch_jobs.c.job_id == s.jobs.c.id)
            .where(s.source_fetch_jobs.c.fetch_id.in_(fetches), s.jobs.c.id.not_in(omitted))
            .order_by(s.jobs.c.last_seen_at.desc(), s.jobs.c.id, s.source_fetch_jobs.c.fetch_id)
            .limit(1000)
        )
        for job_id, payload, fetch_id in rows:
            observation = checks.get(posting_observation_key(job_id, digest(payload)), {})
            if last_confirmed_posting(observation).get("status") != "closed":
                yield job_id, load_job(payload), fetches[fetch_id]

    def complete_search(self, task, worker_id, batches):
        inputs = task["payload"]["search_inputs"]
        profile = SearchSpec.model_validate(inputs["profile"]).runtime()
        now = utcnow()
        day = now.date()
        candidate = prepare_cv_match(self.active_cv_facts())
        candidate_available = bool(candidate.evidence)

        @cache
        def cv_score(title, description):
            return (
                assess_cv_match(
                    title, description, candidate, day=day, target_roles=profile.role_keywords
                )["score"]
                or 0
            )

        def card_score(card):
            job = card["job"]
            return cv_score(job["title"], job.get("description", "")) if candidate_available else 0

        def card_rank(card):
            published_at = parse_datetime(card["job"].get("published_at"))
            return -card_score(card), (-published_at.timestamp() if published_at else inf)

        results = []
        for batch in batches:
            batch_results = []
            for job in batch.jobs:
                result = personal_match(job, batch.source, profile, day=day)
                if result.accepted and candidate_available:
                    cv_score(job.title, job.description)
                batch_results.append(result)
            results.append(batch_results)
        with self.write() as connection:
            live = (
                connection.execute(
                    select(s.tasks).where(
                        *self.live_lease(task["id"], worker_id),
                        s.tasks.c.kind == "search",
                        s.tasks.c.status == "running",
                    )
                )
                .mappings()
                .first()
            )
            if live is None:
                return False
            if live["payload"].get("search_inputs") != inputs:
                raise StoreError("Вход поиска изменился.", 409)
            run = self.row(connection, s.search_runs, task["id"], "Поиск не найден.")
            if run["payload"].get("inputs") != inputs:
                raise StoreError("Вход поиска не соответствует запуску.", 409)
            if run["completed_at"] is not None:
                return False
            all_sources_failed = bool(batches) and all(
                batch.error and not batch.jobs for batch in batches
            )
            state = self.preferences_in(connection)
            published = (
                not all_sources_failed
                and state["search_profile"]["generation"]
                == inputs.get("profile_generation", inputs["profile_version"])
                and state["sources"]["version"] == inputs["sources_version"]
                and self.setting(connection, "latest_search_requested") == task["id"]
            )
            if sorted(batch.source["id"] for batch in batches) != sorted(
                source["id"] for source in inputs["sources"]
            ) or any(batch.source not in inputs["sources"] for batch in batches):
                raise StoreError("Источники не соответствуют входу поиска.", 409)
            matches, sources, seen, ats_seen = {}, [], set(), set()
            rejected = {}
            closed_by_source = {}
            source_order = {batch.source["id"]: index for index, batch in enumerate(batches)}
            ordered_batches = sorted(
                zip(batches, results, strict=True),
                key=lambda pair: pair[0].source["kind"] not in ATS_KINDS,
            )
            for batch, batch_results in ordered_batches:
                source = batch.source
                if batch.closed_urls:
                    closed_by_source[source["id"]] = batch.closed_urls
                fetch_id = str(uuid4())
                info = {
                    "id": source["id"],
                    "version": source["version"],
                    "name": source["name"],
                    "kind": source["kind"],
                    "key": source_key(source),
                    "fetch_id": fetch_id,
                    "fetched_at": batch.fetched_at,
                    "error": batch.error,
                    "limited": source["kind"] not in {"greenhouse", "ashby"},
                    "cached": False,
                    "count": len(batch.jobs),
                }
                if batch.snapshot_date is not None:
                    info["snapshot_date"] = batch.snapshot_date
                sources.append(info)
                connection.execute(
                    s.source_fetches.insert().values(
                        id=fetch_id,
                        cache_key=source_key(source, source_queries(profile)),
                        payload={
                            "kind": source["kind"],
                            "fetched_at": batch.fetched_at,
                            "error": batch.error,
                            "limited": info["limited"],
                            "cached": False,
                        },
                    )
                )
                jobs = [replace(job, match_reasons=list(job.match_reasons)) for job in batch.jobs]
                PublicJobRepository(self.database).save(
                    connection, jobs, canonical_source=source, fetched_at=batch.fetched_at
                )
                if jobs:
                    connection.execute(
                        insert(s.source_fetch_jobs).on_conflict_do_nothing(),
                        [{"fetch_id": fetch_id, "job_id": job.fingerprint} for job in jobs],
                    )
                for job, result in zip(jobs, batch_results, strict=True):
                    seen.add(job.fingerprint)
                    if source["kind"] in ATS_KINDS:
                        ats_seen.add(job.fingerprint)
                    elif (
                        source["kind"] in {"telegram", "design_feed"}
                        and job.fingerprint in ats_seen
                    ):
                        continue
                    if result.rejection:
                        rejected.setdefault(job.fingerprint, result.rejection)
                    if result.accepted:
                        card = search_card(job, info, result, profile, now.date())
                        if job.fingerprint not in matches or card_rank(card) < card_rank(
                            matches[job.fingerprint]
                        ):
                            matches[job.fingerprint] = card
            sources.sort(key=lambda source: source_order[source["id"]])
            previous = [] if all_sources_failed else self.setting(connection, "current_jobs", [])
            source_map = {source["id"]: source for source in inputs["sources"]}
            infos = {source["id"]: source for source in sources}
            for job_id in previous:
                if job_id in seen:
                    continue
                row = (
                    connection.execute(
                        select(s.matches).where(self.owned(s.matches), s.matches.c.job_id == job_id)
                    )
                    .mappings()
                    .first()
                )
                old = row["payload"] if row else {}
                provenance = old.get("source", {})
                source = source_map.get(provenance.get("id"))
                if not source or provenance.get("key") != source_key(source):
                    continue
                if old["job"].get("url") in closed_by_source.get(source["id"], ()):
                    continue
                result = personal_match(load_job(old["job"]), source, profile, day=now.date())
                if result.accepted:
                    matches[job_id] = {
                        **old,
                        "reasons": result.reasons,
                        "location_status": result.location_status,
                        "location_code": result.location_code,
                        "work_time": display_work_time(
                            old["job"]["description"], profile.availability, now.date()
                        ),
                        "freshness": "retained" if infos[source["id"]]["error"] else "unconfirmed",
                    }
            if not all_sources_failed:
                for job_id, job, provenance in self.saved_public_candidates(
                    connection, sources, seen | set(previous), now
                ):
                    source = source_map[provenance["id"]]
                    result = personal_match(job, source, profile, day=now.date())
                    if result.accepted:
                        freshness = "retained" if infos[source["id"]]["error"] else "unconfirmed"
                        card = search_card(job, provenance, result, profile, day, freshness)
                        if job_id not in matches or card_rank(card) < card_rank(matches[job_id]):
                            matches[job_id] = card
            ids = sorted(matches, key=lambda key: (*card_rank(matches[key]), key))
            rejected_counts = Counter(
                reason for job_id, reason in rejected.items() if job_id not in matches
            )
            hidden = Counter(
                "archived" if archived else "applied"
                for archived, applied in connection.execute(
                    select(s.states.c.archived_at, s.states.c.applied_at).where(
                        self.owned(s.states), s.states.c.job_id.in_(ids)
                    )
                )
                if archived or applied
            )
            for position, job_id in enumerate(ids):
                card = matches[job_id]
                card.pop("score", None)
                score = card_score(card)
                card["reasons"] = [
                    reason for reason in card["reasons"] if reason != LEGACY_WEAK_MATCH_REASON
                ]
                existing = connection.execute(
                    select(s.matches.c.job_id).where(
                        self.owned(s.matches), s.matches.c.job_id == job_id
                    )
                ).first()
                if published or not existing:
                    upsert(
                        connection,
                        s.matches,
                        {
                            "user_id": self.user_id,
                            "job_id": job_id,
                            "score": score,
                            "reasons": card["reasons"],
                            "location_status": card["location_status"],
                            "payload": card,
                        },
                        ["user_id", "job_id"],
                    )
                connection.execute(
                    s.search_run_jobs.insert().values(
                        user_id=self.user_id,
                        run_id=task["id"],
                        job_id=job_id,
                        position=position,
                        score=score,
                        reasons=card["reasons"],
                        payload=card,
                    )
                )
            errors = [
                f"{source['name']}: {source['error']}" for source in sources if source["error"]
            ]
            if all_sources_failed:
                outcome = "failed"
                run_state = "failed"
                task_error = "Ни один источник не удалось загрузить. Повторите поиск позже."
            else:
                outcome = "partial" if errors else "success" if ids else "empty"
                run_state = "published" if published else "superseded"
                task_error = None
            result = {
                "count": len(ids),
                "errors": errors,
                "published": published,
                "run_id": task["id"],
                "outcome": outcome,
                "diagnostics": {
                    "fetched": sum(source["count"] for source in sources),
                    "duplicates": sum(source["count"] for source in sources) - len(seen),
                    "rejected": dict(rejected_counts),
                    "retained": sum(job_id not in seen for job_id in ids),
                    "archived": hidden["archived"],
                    "applied": hidden["applied"],
                },
            }
            payload = {
                **run["payload"],
                **result,
                "state": run_state,
                "sources": sources,
            }
            completed_at = utcnow()
            connection.execute(
                update(s.search_runs)
                .where(self.owned(s.search_runs), s.search_runs.c.id == task["id"])
                .values(payload=payload, completed_at=completed_at)
            )
            if published:
                for key, value in [
                    ("current_jobs", ids),
                    ("current_search_run", task["id"]),
                    ("last_search_at", completed_at.isoformat()),
                    ("search_errors", errors),
                ]:
                    self.put_setting(connection, key, value)
                self.enqueue_posting_checks_after_search(
                    connection, matches, ids, completed_at.timestamp()
                )
            changed = connection.execute(
                update(s.tasks)
                .where(*self.live_lease(task["id"], worker_id))
                .values(
                    status="failed" if all_sources_failed else "ready",
                    result=result,
                    error=task_error,
                )
            ).rowcount
            if not changed:
                raise StoreError("Истёк срок исполнения поиска.", 409)
            self.touch(connection)
        return True
