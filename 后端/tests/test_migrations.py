import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_upgrade_preserves_existing_sqlite_data(tmp_path):
    path = tmp_path / "sqlite-upgrade.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}"}
    backend = Path(__file__).resolve().parents[1]

    def alembic(*args):
        result = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=backend, env=env,
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr

    alembic("upgrade", "e8467b7b3352")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("INSERT INTO users (id, username, password_hash) VALUES (9, 'old_user', 'test-hash')")
        db.execute("INSERT INTO user_profiles (user_id, nickname, verify_status) VALUES (9, 'Old profile', 'verified')")
        db.execute("INSERT INTO messages (user_id, type, title, content) VALUES (9, 'system', 'Old notice', 'Test')")
        db.execute("INSERT INTO refresh_tokens (user_id, jti, expires_at) VALUES (9, 'old-token', '2028-02-01')")
        db.execute("INSERT INTO loan_products (name, annual_rate_bp, min_amount_cents, max_amount_cents, term_days) "
                   "VALUES ('Old product', 1234, 10000, 100000, 90)")

    alembic("upgrade", "head")
    alembic("check")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT id, username, credit_line FROM users").fetchone() == (9, "old_user", 50000)
        assert db.execute("SELECT nickname, verify_status, identity_file_id FROM user_profiles").fetchone() == (
            "Old profile", "verified", None)
        assert db.execute("SELECT user_id, title FROM messages").fetchone() == (9, "Old notice")
        assert db.execute("SELECT user_id, jti FROM refresh_tokens").fetchone() == (9, "old-token")
        assert db.execute("SELECT annual_rate_bp, term_days, min_term, repay_type FROM loan_products").fetchone() == (
            1234, 90, 1, 1)
        assert db.execute("SELECT COUNT(*) FROM t_repayment_plan").fetchone() == (0,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
