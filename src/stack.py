"""Olive Grove on its stack: an object store keeps the sources, Iceberg tables keep the lakehouse, the notebook is the
workbench.

    Stack(lake)
        .bring()             the bucket's six files → data/raw, each proved by its fingerprint       (Notebook 03)
        .bring(*layers)      the lakehouse's layers → the local lakehouse, when missing or different  (Notebooks 04, 05)
        .put_back(*layers)   the local lakehouse's layers → Iceberg tables, loaded by Trino
        .count_back(*layers) Trino counts rows and control totals; the notebook holds them to its own

Both platforms run on this computer (platform/up.py starts them); their settings live in platform/.env.
"""
from __future__ import annotations

import hashlib
import math
import tempfile
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pandas as pd

SOURCE, STAGING = "raw", "staging"                     # Buckets: the six files as delivered · Parquet on its way in
LAKEHOUSE = "lakehouse"                                # Trino catalog of the Iceberg tables (and their table bucket)
STARTS = "Start Docker Desktop, then the lakehouse: python platform/up.py"
LAKEHOUSE_TYPES: dict[str, str] = {
    # DuckDB (the workbench)   Iceberg, as Trino names it
    "BOOLEAN":                 "boolean",
    "INTEGER":                 "integer",
    "BIGINT":                  "bigint",
    "HUGEINT":                 "decimal(38,0)",
    "DOUBLE":                  "double",
    "VARCHAR":                 "varchar",
    "DATE":                    "date",
    "TIMESTAMP":               "timestamp(6)",
}


def fingerprint(path: Path) -> str:
    with path.open("rb") as file:                       # Read in pieces: the largest file is 1.7 GB
        return hashlib.file_digest(file, "md5").hexdigest()   # A file fingerprint, not a secret


def settings_in(file: Path) -> dict[str, str]:
    """platform/.env as a dictionary: where the two platforms answer, and the object store's access key."""
    if not Path(file).exists():
        raise FileNotFoundError(f"{file} is missing. Start the lakehouse once, it writes this file: "
                                "python platform/up.py")
    kept = Path(file).read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in kept if "=" in line and not line.startswith("#"))


def lakehouse_type(duckdb_type: str) -> str:
    """The Iceberg type that holds a DuckDB type without changing a value."""
    if duckdb_type.startswith("DECIMAL("):
        return duckdb_type.lower()
    if duckdb_type not in LAKEHOUSE_TYPES:
        raise TypeError(f"{duckdb_type} has no place in the lakehouse yet")
    return LAKEHOUSE_TYPES[duckdb_type]


def control_total(column: str, duckdb_type: str, lakehouse: bool = False) -> str:
    """One control total per column, the same text in DuckDB and Trino except for text: numbers add up (whole
    numbers as 38-digit decimals, which cannot overflow), true values are counted, dates and times add up as days or
    seconds since 1970, and text adds up as the first eight digits of each value's MD5, read as a number in each
    one's own SQL, so a changed letter changes the total."""
    name = f'"{column.lower()}"'
    if duckdb_type == "BOOLEAN":
        return f"SUM(CAST({name} AS INTEGER))"
    if duckdb_type in ("INTEGER", "BIGINT", "HUGEINT"):
        return f"SUM(CAST({name} AS DECIMAL(38,0)))"
    if duckdb_type == "DATE":
        return f"SUM(date_diff('day', DATE '1970-01-01', {name}))"
    if duckdb_type == "TIMESTAMP":
        return f"SUM(date_diff('second', TIMESTAMP '1970-01-01 00:00:00', {name}))"
    if duckdb_type == "VARCHAR":
        return (f"SUM(from_base(substr(to_hex(md5(to_utf8({name}))), 1, 8), 16))" if lakehouse else
                f"SUM(CAST('0x' || substr(md5({name}), 1, 8) AS BIGINT))")
    return f"SUM({name})"


def count_query(layer: str, tables: dict[str, list[tuple[str, str]]], lakehouse: bool = False) -> str:
    """One statement that counts a layer: per table its name, its rows and its control totals (as text, | between
    them, so every table fits the same three columns). Written for DuckDB, or with lakehouse=True for Trino."""
    def counted(table: str, columns: list[tuple[str, str]]) -> str:
        totals = " || '|' || ".join(f"COALESCE(CAST({control_total(column, kind, lakehouse)} AS VARCHAR), '')"
                                    for column, kind in columns)
        return f"SELECT '{table}', COUNT(*), {totals} FROM \"{layer}\".\"{table.lower()}\""
    return "\nUNION ALL ".join(counted(table, columns) for table, columns in tables.items())


def same(here: str, there: str, duckdb_type: str) -> bool:
    """Do two control totals agree? Whole numbers and decimals exactly, floating-point sums to 9 significant digits."""
    if not here or not there:
        return here == there
    if duckdb_type == "DOUBLE":
        ours, theirs = float(here), float(there)
        return math.isclose(ours, theirs, rel_tol=1e-9, abs_tol=1e-12) or (math.isnan(ours) and math.isnan(theirs))
    return Decimal(here) == Decimal(there)


class ObjectStore:
    """The source system: SeaweedFS on k3s. The bucket raw holds PwC's six files as delivered, with a control file
    (bytes and MD5 per file); the bucket staging holds Parquet only while Trino loads it. A key is bucket/name."""

    def __init__(self, settings: Path = Path("platform/.env")) -> None:
        keys = settings_in(settings)
        import s3fs                                     # Imported here: only a notebook that reaches the store needs it

        self.files = s3fs.S3FileSystem(
            key=keys["S3_ACCESS_KEY"], secret=keys["S3_SECRET_KEY"],
            client_kwargs={"endpoint_url": keys["S3_ENDPOINT"], "region_name": "us-east-1"},
            config_kwargs={"s3": {"addressing_style": "path"}},     # http://host/bucket/key: no DNS name per bucket
            use_listings_cache=False, skip_instance_cache=True)     # Every answer comes from the bucket itself
        try:
            self.files.ls(SOURCE)                       # One question tells: not there, key refused, or ready
        except PermissionError as error:
            raise PermissionError(f"The object store did not accept the access key in {settings}. It keeps the key "
                                  "it was first started with (platform/README.md, Start over).") from error
        except Exception as error:
            raise RuntimeError(f"The object store cannot be reached. {STARTS}") from error

    def control(self) -> list[tuple[str, int, str]]:
        """Per file: name, bytes and MD5, as the seed recorded them."""
        if not self.files.exists(f"{SOURCE}/control.csv"):
            return []
        lines = self.files.cat_file(f"{SOURCE}/control.csv").decode("utf-8").splitlines()[1:]
        return [(file, int(size), md5) for file, size, md5 in (line.split(",") for line in lines)]

    def record(self, rows: list[tuple[str, int, str]]) -> None:
        text = "file,bytes,md5\n" + "".join(f"{file},{size},{md5}\n" for file, size, md5 in rows)
        self.files.pipe_file(f"{SOURCE}/control.csv", text.encode("utf-8"))

    def get(self, key: str, path: Path) -> None:
        self.files.get_file(key, str(path))

    def put(self, path: Path, key: str) -> None:
        self.files.put_file(str(path), key)

    def remove(self, prefix: str) -> None:
        if self.files.exists(prefix):
            self.files.rm(prefix, recursive=True)

    def close(self) -> None:
        pass                                            # Nothing stays open between calls


class Trino:
    """The lakehouse's engine: Trino on k3s. The catalog lakehouse holds one Iceberg schema per layer, lower-case
    names; the catalog staging reads the Parquet a notebook has staged, in place, while it is loaded."""

    def __init__(self, settings: Path = Path("platform/.env")) -> None:
        keys = settings_in(settings)
        import trino.dbapi                              # Imported here: only a notebook that reaches Trino needs it
        import trino.exceptions

        self.connection = trino.dbapi.connect(
            host=keys["TRINO_HOST"], port=int(keys["TRINO_PORT"]), user="notebook", catalog=LAKEHOUSE,
            timezone="UTC",                             # Times go in and come out as written, never shifted
            max_attempts=3)                             # A stopped engine is reported now, not after 20 tries
        try:
            self.run("SELECT 1")
        except trino.exceptions.TrinoConnectionError as error:
            raise RuntimeError(f"Trino cannot be reached. {STARTS}") from error

    def run(self, sql: str) -> list[tuple]:
        cursor = self.connection.cursor()
        cursor.execute(sql)
        return [tuple(row) for row in cursor.fetchall()]

    def load(self, layer: str, table: str, columns: list[tuple[str, str]], comment: str | None, location: str) -> None:
        """Replace one Iceberg table with the rows of the Parquet staged at location. Every column carries its
        original name and DuckDB type as a comment, so a layer can be brought back exactly; the table carries its
        catalog description."""
        staged = f'{STAGING}.landing."{layer}__{table.lower()}"'
        name = f'"{layer}"."{table.lower()}"'
        typed = [(f'"{column.lower()}" {lakehouse_type(kind)}', f"{column} · {kind}") for column, kind in columns]
        described = f" COMMENT '{comment.replace(chr(39), chr(39) * 2)}'" if comment else ""
        self.run(f"CREATE SCHEMA IF NOT EXISTS {STAGING}.landing")
        self.run(f"DROP TABLE IF EXISTS {staged}")
        self.run(f"CREATE TABLE {staged} ({', '.join(column for column, _ in typed)}) "
                 f"WITH (format = 'PARQUET', external_location = '{location}')")
        self.run(f'CREATE SCHEMA IF NOT EXISTS "{layer}"')
        self.run(f"DROP TABLE IF EXISTS {name}")
        self.run(f"CREATE TABLE {name} (" + ", ".join(f"{column} COMMENT '{note}'" for column, note in typed)
                 + f"){described}")
        self.run(f"INSERT INTO {name} SELECT * FROM {staged}")
        self.run(f"DROP TABLE {staged}")                # The staged table was a pointer: the files go with the caller

    def columns(self, layer: str, table: str) -> list[tuple[str, str]]:
        """Each column's original name and DuckDB type, read back from its comment."""
        noted = self.run(f'SHOW COLUMNS FROM "{layer}"."{table.lower()}"')    # column · type · extra · comment
        return [tuple(comment.split(" · ")) for *_, comment in noted]

    def files(self, layer: str, table: str) -> list[str]:
        """The Parquet files that make up a table now, as Iceberg lists them."""
        return [path for (path,) in self.run(f'SELECT file_path FROM "{layer}"."{table.lower()}$files"')]

    def close(self) -> None:
        self.connection.close()


class Stack:
    """The three verbs. Each takes whole layers by name and, by keyword, the tables of a layer that one notebook
    writes or reads:  put_back("silver", "gold")  ·  put_back(forecast=("prediction",)).
    Adapters are made on first use, so a notebook connects only to what it calls."""

    def __init__(self, lake, source: ObjectStore | None = None, lakehouse: Trino | None = None) -> None:
        self.lake = lake
        self._source, self._lakehouse = source, lakehouse
        self._settings = lake.raw.parents[1] / "platform" / ".env"

    @property
    def source(self) -> ObjectStore:
        if self._source is None:
            self._source = ObjectStore(self._settings)
        return self._source

    @property
    def lakehouse(self) -> Trino:
        if self._lakehouse is None:
            self._lakehouse = Trino(self._settings)
        return self._lakehouse

    # --- bring ---
    def bring(self, *layers: str, **tables: Sequence[str]) -> pd.DataFrame:
        """With nothing named: land the bucket's files in data/raw. A file whose fingerprint already equals the
        bucket's control is kept; any other is fetched again and must then carry that fingerprint.
        With layers or tables named: make the local lakehouse hold them as the Iceberg tables do. What already
        agrees in rows and control totals is kept; anything else is fetched, under its original column names and
        types."""
        if layers or tables:
            scope = {**dict.fromkeys(layers), **tables}
            compared = {layer: self._compare(layer, only) for layer, only in scope.items()}
            for layer, only in scope.items():
                if compared[layer][0]:
                    self._fetch(layer, only)
                    compared[layer] = self._compare(layer, only)
            return self._table(compared, "Brought")
        landed = []
        for file, size, recorded in self.source.control():
            path = self.lake.raw / file
            if not (path.exists() and fingerprint(path) == recorded):
                path.unlink(missing_ok=True)            # A landed file is replaced whole, never edited
                self.source.get(f"{SOURCE}/{file}", path)
                if fingerprint(path) != recorded:
                    raise RuntimeError(f"{file} was brought, but it is not the file the bucket recorded: its "
                                       f"fingerprint is {fingerprint(path)}, the control file's is {recorded}.")
            landed.append((f"s3://{SOURCE}/{file}", size, file, path.stat().st_size, "✅"))
        return pd.DataFrame(landed, columns=["Source Object", "Bytes in the Bucket", "File Landed", "Bytes Landed",
                                             "Intact"])

    def _fetch(self, layer: str, only: Sequence[str] | None) -> None:
        """Replace local tables with the lakehouse's, read from the Iceberg tables' own data files; each column comes
        back under its own name and type. Layers 2 and 3 stay Parquet files behind views, as the notebook built them."""
        con = self.lake.con
        con.execute(f'CREATE SCHEMA IF NOT EXISTS "{layer}"')
        for table in self._held(layer, only):
            columns = self.lakehouse.columns(layer, table)
            with tempfile.TemporaryDirectory() as folder:
                parts = []
                for number, file in enumerate(self.lakehouse.files(layer, table)):
                    parts.append(str(Path(folder) / f"{number}.parquet"))
                    self.source.get(file.removeprefix("s3://"), Path(parts[-1]))
                if parts:
                    select = ", ".join(f'CAST("{column.lower()}" AS {kind}) AS "{column}"' for column, kind in columns)
                    select = f"SELECT {select} FROM read_parquet({parts})"
                else:                                   # No rows, so no data file: the columns alone come back
                    select = ", ".join(f'CAST(NULL AS {kind}) AS "{column}"' for column, kind in columns)
                    select = f"SELECT {select} WHERE false"
                if self.lake.storage == "parquet" and layer in self.lake.layers[1:]:
                    self.lake.write(layer, table, select)
                else:
                    con.execute(f'CREATE OR REPLACE TABLE "{layer}"."{table}" AS {select}')

    # --- put back ---
    def put_back(self, *layers: str, **tables: Sequence[str]) -> None:
        """Replace in the lakehouse what the notebook holds: every table of a layer named whole (in this lakehouse
        every view), after which the lakehouse keeps no table the notebook no longer builds; or only the tables named
        by keyword. Each table travels as one Parquet file through the bucket staging, and Trino loads it.
        Nothing is loaded unless every column has a place in the lakehouse."""
        scope = {**dict.fromkeys(layers), **tables}
        plan = []
        for layer, only in scope.items():
            local = self._local(layer, only)
            if only is None and not local:              # Mirroring nothing would empty the layer in the store
                raise RuntimeError(f"{layer} holds nothing in the notebook: build it first")
            for name in only or ():
                if name not in local:
                    raise RuntimeError(f"{layer}.{name} is not in the notebook's lakehouse")
            plan += [(layer, table, columns, comment) for table, (columns, comment) in local.items()]
        for layer, table, columns, _ in plan:
            for column, kind in columns:
                if not (kind in LAKEHOUSE_TYPES or kind.startswith("DECIMAL(")):
                    raise TypeError(f"{layer}.{table}.{column}: {kind} has no place in the lakehouse yet")
        with tempfile.TemporaryDirectory() as folder:
            for layer, table, columns, comment in plan:
                parquet = Path(folder) / f"{layer}.{table}.parquet"
                select = ", ".join(f'CAST("{column}" AS DECIMAL(38,0)) AS "{column}"' if kind == "HUGEINT" else
                                   f'"{column}"' for column, kind in columns)   # Parquet has no 128-bit whole number
                self.lake.con.execute(f"COPY (SELECT {select} FROM \"{layer}\".\"{table}\") TO '{parquet}' "
                                      "(FORMAT parquet)")
                staged = f"{STAGING}/{layer}/{table}"
                self.source.put(parquet, f"{staged}/data.parquet")
                parquet.unlink()                        # The local copy has done its work: keep the disk free
                self.lakehouse.load(layer, table, columns, comment, f"s3://{staged}/")
                self.source.remove(staged)
        for layer in layers:                            # A layer named whole is mirrored, not only added to
            built = {table.lower() for table in self._local(layer)}
            for table in self._held(layer):
                if table not in built:
                    self.lakehouse.run(f'DROP TABLE "{layer}"."{table}"')

    # --- count back ---
    def count_back(self, *layers: str, **tables: Sequence[str]) -> pd.DataFrame:
        """Trino counts what was put back: rows and one control total per column, by the same statement the notebook
        runs on its own copy. Any difference stops the notebook and names the table and column."""
        scope = {**dict.fromkeys(layers), **tables}
        return self._table({layer: self._compare(layer, only) for layer, only in scope.items()}, "Counted Back")

    def _table(self, compared: dict[str, tuple[list[str], int, int, int]], verb: str) -> pd.DataFrame:
        """One line per layer, shown only when nothing differs."""
        differences = [difference for found, *_ in compared.values() for difference in found]
        if differences:
            raise RuntimeError("The lakehouse and the notebook do not hold the same:\n  " + "\n  ".join(differences))
        counted = []
        for layer, (_, tables, rows, totals) in compared.items():
            position = self.lake.layers.index(layer) + 1 if layer in self.lake.layers else None
            counted.append((f"{position} · {layer.title()}" if position else layer.title(), f"{LAKEHOUSE}.{layer}",
                            tables, rows, f"{totals:,} of {totals:,}", "✅"))
        return pd.DataFrame(counted, columns=["Layer", "Iceberg Schema", "Tables", "Rows", "Control Totals", verb])

    def _local(self, layer: str,
               only: Sequence[str] | None = None) -> dict[str, tuple[list[tuple[str, str]], str | None]]:
        """The notebook's own objects in a layer: {name: ([(column, DuckDB type)], catalog description)}."""
        con = self.lake.con
        objects = con.execute("""
            SELECT table_name, comment FROM duckdb_tables() WHERE schema_name = $1
            UNION ALL SELECT view_name, comment FROM duckdb_views() WHERE schema_name = $1 AND NOT internal
            ORDER BY 1""", [layer]).fetchall()
        columns = con.execute("SELECT table_name, column_name, data_type FROM duckdb_columns() "
                              "WHERE schema_name = $1 ORDER BY table_name, column_index", [layer]).fetchall()
        return {name: ([(column, kind) for table, column, kind in columns if table == name], comment)
                for name, comment in objects if only is None or name in only}

    def _held(self, layer: str, only: Sequence[str] | None = None) -> list[str]:
        """The tables the lakehouse holds in a layer."""
        held = self.lakehouse.run(f"SELECT table_name FROM information_schema.tables "
                                  f"WHERE table_schema = '{layer}' ORDER BY table_name")
        return [name for (name,) in held if only is None or name in only]

    def _compare(self, layer: str, only: Sequence[str] | None) -> tuple[list[str], int, int, int]:
        """A layer in the notebook against the same layer in the lakehouse: every difference (a table on one side
        only, rows, a control total), then the number of tables, rows and control totals compared."""
        local, held = self._local(layer, only), self._held(layer, only)
        names = {name.lower(): name for name in local}
        found = [f"{layer}.{names[name]}: in the notebook, not in the lakehouse" for name in names if name not in held]
        found += [f"{layer}.{name}: in the lakehouse, not in the notebook" for name in held if name not in names]
        found += [f"{layer}.{name}: named, but in neither place" for name in only or () if name not in names
                  and name not in held]
        both = {names[name]: local[names[name]][0] for name in names if name in held}
        if not both:
            return found, 0, 0, 0
        here = {table: (rows, totals)
                for table, rows, totals in self.lake.con.execute(count_query(layer, both)).fetchall()}
        there = {table: (rows, totals)
                 for table, rows, totals in self.lakehouse.run(count_query(layer, both, lakehouse=True))}
        for table, columns in both.items():
            (ours, our_totals), (theirs, their_totals) = here[table], there[table]
            if ours != theirs:
                found.append(f"{layer}.{table}: {ours:,} rows in the notebook, {theirs:,} in the lakehouse")
            found += [f"{layer}.{table}.{column}: control total {a or 'none'} in the notebook, "
                      f"{b or 'none'} in the lakehouse"
                      for (column, kind), a, b in zip(columns, our_totals.split("|"), their_totals.split("|"))
                      if not same(a, b, kind)]
        return (found, len(both), sum(rows for rows, _ in there.values()),
                sum(len(columns) for columns in both.values()))

    def close(self) -> None:
        for adapter in (self._source, self._lakehouse):
            if adapter is not None:
                adapter.close()
        self._source = self._lakehouse = None
