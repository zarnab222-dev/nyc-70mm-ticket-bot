// Test-only, in-process PostgreSQL for workspaces without local sockets.
import {createInterface} from "node:readline";
const {PGlite} = await import(process.env.PGLITE_MODULE || "@electric-sql/pglite");
const db = new PGlite();
for await (const line of createInterface({input: process.stdin, crlfDelay: Infinity})) {
  try {
    const [sql, args] = JSON.parse(line);
    const rows = args.length ? (await db.query(sql, args)).rows : (await db.exec(sql)).at(-1)?.rows;
    process.stdout.write(JSON.stringify({rows}) + "\n");
  } catch (err) {
    process.stdout.write(JSON.stringify({error: err.message}) + "\n");
  }
}
await db.close();
