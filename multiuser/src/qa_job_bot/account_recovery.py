import argparse
import sys

from sqlalchemy.exc import SQLAlchemyError

from qa_job_bot.accounts import Accounts
from qa_job_bot.pg_database import Database
from qa_job_bot.web_store import StoreError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Выдать ссылку восстановления для администратора.")
    parser.add_argument("--login", required=True)
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Запустите команду в приватном интерактивном терминале.", file=sys.stderr)
        return 1
    database = None
    try:
        database = Database.from_env()
        reset = Accounts.issue_operator_reset(database, args.login)
    except StoreError as error:
        print(error.detail, file=sys.stderr)
        return 1
    except (KeyError, SQLAlchemyError, ValueError):
        print("Не удалось открыть базу данных для восстановления.", file=sys.stderr)
        return 1
    finally:
        if database is not None:
            database.close()
    print(f"/#reset={reset['token']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
