"""Runs the long-Arabic benchmark through the application's real services (SYNTHETIC DATA ONLY).

Upload (ContractService: validation, child-process extraction, page storage), analysis
(AnalysisService + AnalysisEngine), and chat (ChatService.prepare_message → generate_reply:
routing, analysis lookup, page selection, prompt, streaming provider call, quote verification,
persistence). Everything runs in-process against a separate database (`contracts_bench`).

    # once: database, user, uploads (+ analyses, restored from fixtures/analysis or run with AI_MODEL)
    PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/bench.py setup
    # a configuration: model, reasoning effort, retrieval strategy (A/B/C/D), repeats
    PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/bench.py run \
        --model gpt-6-luna --effort low --strategy A --name luna-low-A [--repeats 1] [--cases ar48-01/,review] [--dry-run]

Uses OPENAI_API_KEY from backend/.env. Results: scripts/chat-eval/arabic_long/results/<name>.jsonl
"""

import argparse
import json
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BENCH_DB = os.environ.get("BENCH_DATABASE_URL", "postgresql+psycopg://contracts:contracts@localhost:5432/contracts_bench")
os.environ.update({
    "ENVIRONMENT": "development", "DATABASE_URL": BENCH_DB, "LOG_LEVEL": "WARNING",
    "STORAGE_DIR": os.environ.get("BENCH_STORAGE_DIR", str(HERE / ".bench-storage")),
})

from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.database import get_session_factory  # noqa: E402
from app.models.analysis import AnalysisResult, AnalysisRun, AnalysisStatus, ModuleStatus  # noqa: E402
from app.models.chat import ChatMessage, ChatMessageStatus  # noqa: E402
from app.models.contract import Contract  # noqa: E402
from app.models.user import User  # noqa: E402
from app.repositories.analysis import AnalysisRepository  # noqa: E402
from app.services import chat as chat_module  # noqa: E402
from app.services.analysis import AnalysisService  # noqa: E402
from app.services.chat import ChatService  # noqa: E402
from app.services.contract_analysis.engine import AnalysisEngine  # noqa: E402
from app.services.contract_chat.analysis_map import analysis_pages  # noqa: E402
from app.services.contracts import ContractService  # noqa: E402
from app.services.storage.local import LocalDocumentStorage  # noqa: E402

sys.path.insert(0, str(HERE))
import strategies  # noqa: E402

FIXTURES = HERE / "fixtures"
STATE = HERE / ".bench-state.json"
RESULTS = HERE / "results"
EMAIL = "benchmark@synthetic.invalid"
ENV = dotenv_values(ROOT / "backend" / ".env")


def settings(**overrides) -> Settings:
    base = dict(
        _env_file=None, environment="development", database_url=BENCH_DB, ai_system_provider="openai",
        openai_api_key=ENV.get("OPENAI_API_KEY", ""), ai_model=ENV.get("AI_MODEL") or "gpt-5-mini",
        storage_dir=os.environ["STORAGE_DIR"],
        # Benchmark volume only (one synthetic user sends hundreds of messages); production limits unchanged.
        max_uploads_per_user_per_day=10_000, max_storage_per_user_mb=10_000, chat_max_user_messages_per_hour=1_000_000,
        chat_max_messages_per_contract_per_day=1_000_000, chat_max_conversations_per_contract=1_000_000,
        chat_max_user_messages_per_conversation=1_000_000, chat_system_max_messages_per_day=1_000_000,
        ai_max_runs_per_user_per_day=10_000, ai_system_max_runs_per_day=10_000, chat_request_timeout_seconds=180,
    )
    base.update(overrides)
    return Settings(**base)


def ensure_database() -> None:
    url = make_url(BENCH_DB)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        if not connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}):
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    config.set_main_option("sqlalchemy.url", BENCH_DB)
    command.upgrade(config, "head")


def setup(args) -> None:
    ensure_database()
    s = settings()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"contracts": {}}
    with get_session_factory()() as db:
        user = db.scalar(select(User).where(User.email == EMAIL))
        if user is None:
            user = User(email=EMAIL, full_name="Synthetic Benchmark", preferred_locale="ar", email_verified_at=datetime.now(UTC))
            db.add(user)
            db.commit()
        state["user"] = str(user.id)
        contracts = ContractService(db, s, LocalDocumentStorage(Path(os.environ["STORAGE_DIR"])))
        for pdf in sorted((FIXTURES / "pdf").glob("*.pdf")):
            cid = pdf.stem
            if args.reupload or cid not in state["contracts"]:
                with pdf.open("rb") as stream:
                    contract = contracts.upload(user, stream=stream, filename=pdf.name, title=f"{cid} (synthetic)")
                state["contracts"][cid] = str(contract.id)
                print("uploaded", cid, contract.extraction_status.value, contract.page_count, "pages")
    STATE.write_text(json.dumps(state, indent=1))
    analyse(state, s, run_missing=not args.no_analysis)


def analyse(state: dict, s: Settings, *, run_missing: bool) -> None:
    """Analysis snapshots (fixtures/analysis) make runs reproducible: restored if present, else run once."""
    (FIXTURES / "analysis").mkdir(exist_ok=True)

    def one(cid: str) -> None:
        with get_session_factory()() as db:
            user = db.get(User, uuid.UUID(state["user"]))
            contract_id = uuid.UUID(state["contracts"][cid])
            snapshot = FIXTURES / "analysis" / f"{cid}.json"
            for run in AnalysisRepository(db).list_for_contract(contract_id, user.id):
                db.delete(run)
            db.commit()
            if snapshot.exists():
                data = json.loads(snapshot.read_text())
                run = AnalysisRun(contract_id=contract_id, owner_id=user.id, status=AnalysisStatus(data["status"]), provider_mode="system",
                                  provider_label="OpenAI", model=data["model"], output_language="ar", modules=list(data["results"]),
                                  consented_at=datetime.now(UTC), created_at=datetime.now(UTC), completed_at=datetime.now(UTC))
                run.results = [AnalysisResult(module=m, module_version=r["module_version"], status=ModuleStatus(r["status"]), output=r["output"])
                               for m, r in data["results"].items()]
                db.add(run)
                db.commit()
                print("restored analysis", cid)
                return
            if not run_missing:
                return
            started = time.monotonic()
            run = AnalysisService(db, s).start(user, contract_id, consent=True)
            AnalysisEngine(db, s).process(run)
            db.refresh(run)
            snapshot.write_text(json.dumps({
                "synthetic": True, "model": run.model, "status": run.status.value,
                "note": "Model-generated analysis of a synthetic contract (input to retrieval strategies, not ground truth).",
                "results": {r.module: {"module_version": r.module_version, "status": r.status.value, "output": r.output,
                                       "input_tokens": r.input_tokens, "output_tokens": r.output_tokens} for r in run.results},
            }, ensure_ascii=False, indent=1))
            print("analysed", cid, run.status.value, f"{time.monotonic() - started:.0f}s")

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, sorted(state["contracts"])))


_local = threading.local()


def run(args) -> None:
    state = json.loads(STATE.read_text())
    s = settings(ai_chat_model=args.model, ai_chat_reasoning_effort=args.effort,
                 ai_chat_reasoning_effort_complex=args.effort_complex or args.effort)
    contracts = {p.stem: json.loads(p.read_text()) for p in sorted((FIXTURES / "contracts").glob("*.json"))}
    cases = [case for c in contracts.values() if args.set == "all" or bool(c.get("holdout")) == (args.set == "holdout") for case in c["cases"]]
    if args.cases:
        wanted = args.cases.split(",")
        cases = [c for c in cases if any(w in c["id"] or w == c["type"] for w in wanted)]
    jobs = [(case, repeat) for repeat in range(args.repeats) for case in cases]

    original = chat_module.select_pages
    strategy = strategies.STRATEGIES[args.strategy]

    def select(pages, query, budget, *, priority_pages=(), cover_all=False):
        context = strategy(original, pages, query, budget, priority_pages=priority_pages, cover_all=cover_all,
                           analysis_pages=getattr(_local, "analysis_pages", []))
        _local.context = context
        return context

    chat_module.select_pages = select
    if args.without_analysis:
        # As if the user never ran an analysis (production uses it for reviews).
        chat_module.analysis_pages = lambda contract, run: []
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{args.name}.jsonl"
    lock = threading.Lock()
    done = {(r["case"], r["repeat"]) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()
    jobs = [j for j in jobs if (j[0]["id"], j[1]) not in done]
    print(f"{args.name}: {len(jobs)} cases to run")

    def one(job):
        case, repeat = job
        with get_session_factory()() as db:
            user = db.get(User, uuid.UUID(state["user"]))
            contract_id = uuid.UUID(state["contracts"][case["contract"]])
            contract = db.get(Contract, contract_id)
            _local.analysis_pages = [] if args.without_analysis else analysis_pages(
                contract, AnalysisRepository(db).latest_finished_for_contract(contract_id, user.id))
            _local.context = None
            service = ChatService(db, s)
            conversation = service.create_conversation(user, contract_id, consent=True)
            prepared = service.prepare_message(user, contract_id, conversation.id, content=case["question"], client_message_id=uuid.uuid4().hex)
            if not prepared.done and args.dry_run:
                # Retrieval only: everything up to the prompt runs; nothing is sent to a provider.
                prepared.reply.status, prepared.reply.error = ChatMessageStatus.FAILED, "dry run"
                db.commit()
            elif not prepared.done:
                for _ in service.generate_reply(prepared, stream=True):
                    pass
            reply = db.get(ChatMessage, prepared.reply.id)
            context = _local.context
            record = {
                "run": args.name, "case": case["id"], "repeat": repeat, "contract": case["contract"], "model": args.model,
                "effort": args.effort, "strategy": args.strategy, "route": reply.route, "status": reply.status.value,
                "error": reply.error, "answer": reply.content, "structured": reply.answer,
                "usage": {k: getattr(reply, k) for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens", "ttft_ms", "duration_ms", "cost_usd")},
                # Characters of each page that were sent (a page excerpt is shorter than the stored page).
                "context": None if context is None else {"sent": {p.page_number: len(p.text) for p in context.pages},
                                                         "narrowed": context.narrowed, "excerpted": list(context.excerpted),
                                                         "chars": sum(len(p.text) for p in context.pages)},
                "page_lengths": {p.page_number: len(p.text) for p in db.get(Contract, contract_id).pages},
                "analysis_pages": _local.analysis_pages,
            }
        with lock:
            with out.open("a") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        print(f"{case['id']:<36} {record['route']:<9} {record['status']:<9} {record['usage']['duration_ms']}ms", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        for future in [pool.submit(one, job) for job in jobs]:
            try:
                future.result()
            except Exception as exc:  # noqa: BLE001
                print("FAILED", type(exc).__name__, str(exc)[:200], flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("setup")
    p.add_argument("--reupload", action="store_true", help="upload the PDFs again (after an extraction change)")
    p.add_argument("--no-analysis", action="store_true", help="don't run analyses that have no snapshot")
    p = sub.add_parser("run")
    p.add_argument("--model", required=True)
    p.add_argument("--effort", default="low")
    p.add_argument("--effort-complex", default=None)
    p.add_argument("--strategy", default="A", choices=sorted(strategies.STRATEGIES))
    p.add_argument("--name", required=True)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--cases", default="")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--set", default="main", choices=["main", "holdout", "all"], help="main benchmark or held-out wording")
    p.add_argument("--without-analysis", action="store_true", help="behave as if the contract had no analysis")
    p.add_argument("--dry-run", action="store_true", help="select pages and build the prompt, but don't call the model")
    args = parser.parse_args()
    setup(args) if args.command == "setup" else run(args)


if __name__ == "__main__":
    main()
