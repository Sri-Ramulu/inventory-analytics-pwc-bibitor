# Olive Grove · The Stack Around the Notebooks

SeaweedFS keeps the sources and the Iceberg tables, the notebooks do the work, Trino loads the lakehouse and counts it back. All of it runs on this computer: one Kubernetes node (k3s) inside Docker Desktop.

| Where | What it holds | Written by |
|---|---|---|
| SeaweedFS on k3s · bucket `raw` | PwC's six files as delivered, and `control.csv`: bytes and MD5 per file | `platform/up.py`, once |
| The notebooks · `data/raw/` and `data/lakehouse/` | The six files, and every layer while it is built (DuckDB over Parquet) | Notebooks 01 to 05 |
| SeaweedFS · table bucket `lakehouse`, Trino catalog `lakehouse` | `bronze` · `silver` · `gold` · `catalog` · `forecast`: every layer the notebooks put back, as Iceberg tables | Notebooks 01 to 05, loaded by Trino |

## Three verbs · `src/stack.py`

| Verb | What it does | What stops it |
|---|---|---|
| `bring()` | Copies each file of the bucket `raw` to `data/raw/`. A file whose MD5 already equals the control file's is kept. | A landed file that is not the one the bucket recorded |
| `put_back(…)` | Stages each table as one Parquet file in the bucket `staging`; Trino reads it in place and loads the Iceberg table (`INSERT … SELECT`). Names go in lower case; each column's comment keeps its original name and type. | A column type with no place in the lakehouse, before anything is loaded |
| `count_back(…)` | Trino counts the rows and one control total per column; the notebook runs the same statement on its own copy. | Any difference, named by table and column |
| `bring("gold", …)` | Notebooks 02 to 05 fetch what they read when the local lakehouse lacks it or differs: the Iceberg table's own data files, as Trino lists them. | The same comparison as `count_back` |

## Bring-up, once per computer

1. **Docker Desktop**, running, with 12 GB of memory or more for its engine (Settings → Resources).
2. **PwC's files.** Download the six zips into `data/raw/` (`README.md`, How to run).
3. **Two Python packages.** `pip install trino s3fs`.
4. **The stack.** `python platform/up.py` starts the node, makes the object store's access key (kept in `platform/.env`, readable by you only), applies the two workloads in `platform/k3s/`, waits until SeaweedFS and Trino answer, and copies the six files into the bucket `raw`. The first run downloads three images and k3s's own small ones (about 1.6 GB).
5. **Run** Notebooks 01 to 05, in that order.

## What stops by itself

| What | When | To start it again |
|---|---|---|
| The whole stack | When Docker Desktop is closed | Open Docker Desktop: the node and both workloads come back by themselves, with their data. `python platform/up.py` waits until they answer. |
| Nothing else | No trial, no idle limit, no account | |

**Cost:** $0. Everything is open source and runs on this computer; the two ports (8333, 8080) answer to this computer only.

**Start over:** `docker compose -f platform/docker-compose.yml down -v` removes the node with its buckets, tables and images. Delete `platform/.env` with it (the object store keeps the key it was first started with), then run `python platform/up.py`.

## Simplified here

| Here | In production |
|---|---|
| One node, one copy of every object | Several nodes, with replicated or erasure-coded volumes |
| One access key for the notebooks and Trino | One identity per reader and writer, with bucket policies |
| Trino without sign-in, plain HTTP on this computer | TLS and sign-in in front of Trino and the object store |
| Each table reloaded whole on every run | Incremental loads (`MERGE`) and snapshot expiry |
