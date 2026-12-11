from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import subprocess

from alarm.store import Store

class PGliteStore(Store):
    def __init__(self):
        self.process = subprocess.Popen(["node", str(Path(__file__).with_name("pglite.mjs"))],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    @contextmanager
    def connect(self):
        self.execute("BEGIN")
        try:
            yield self
        except BaseException:
            self.execute("ROLLBACK")
            raise
        else:
            self.execute("COMMIT")

    def execute(self, sql, args=()):
        for n in range(len(args)):
            sql = sql.replace("%s", "$" + str(n+1), 1)
        self.process.stdin.write(json.dumps([sql,args], default=lambda d:d.isoformat()) + "\n")
        self.process.stdin.flush()
        raw = self.process.stdout.readline()
        if not raw:
            raise RuntimeError("PGlite stopped")
        result = json.loads(raw)
        if result.get("error"):
            raise RuntimeError(result["error"])
        rows = result.get("rows") or []
        for row in rows:
            for k, v in row.items():
                if v is not None and k.endswith("_at"):
                    row[k] = datetime.fromisoformat(v)
        class Rows:
            def fetchone(self):
                return rows[0] if rows else None
        return Rows()

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)
        self.process.stdout.close()
