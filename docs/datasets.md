# External incident datasets

RecallOps uses retrieval and investigation planning, not model training. The importer is opt-in and downloads into `data/datasets/` (ignored by Git and excluded from Docker builds). No external corpus is redistributed with this repository.

| Source | Use | Terms |
| --- | --- | --- |
| [Postmortems.app](https://www.postmortems.app/about) | Public incident summaries, with original report and corpus URLs; reference memory, not engineer-verified outcomes | Corpus GPL-3; original source terms may differ |
| [LogHub](https://github.com/logpai/loghub) | Bounded HDFS 2k raw log excerpt, open diagnostic case only | Research/academic use; check upstream terms before redistribution or other use |
| [RCAEval](https://zenodo.org/records/14590730) | RE1 Online Boutique injected-fault metrics, 31 MB archive, separate open evaluation cases | CC BY 4.0; cite RCAEval authors and benchmark |

## Usage

```sh
python -m backend.app.datasets --postmortems 20 --loghub
python -m backend.app.datasets --postmortems 20 --rcaeval 5 --database data/evaluation.db
```

Use a dedicated evaluation DB and, for live memory experiments, a dedicated Hindsight bank; import historical postmortems into that workspace separately. The source archive path/fault group is written only to `data/datasets/rcaeval-answer-key.json`. Do not submit benchmark gold answers as feedback during evaluation. No automatic accuracy or time-saved metric is claimed. The telemetry summary compares first-half and second-half means, not a validated anomaly detection algorithm; inspect original telemetry and injection timestamps for a formal benchmark. LogHub excerpts are not labeled as verified incidents or fixes. Postmortem corpus summaries may contain errors; verify against originals.

Reference IDs are deterministic and reimports skip existing records. Actual provider sync is explicit (`--sync` with `MEMORY_PROVIDER=hindsight`) or via the authenticated normal memory retry workflow. A failure leaves references in the local outbox for retry. External references do not increase resolved incident or resolution-duration counts. Raw downloads and cached reports are local only; check licenses, redact sensitive data, and obtain approval before sending external data to a remote bank or model.

For the Docker Compose deployment, run the importer inside the rebuilt container (`docker compose exec recallops python -m backend.app.datasets --postmortems 20 --loghub`) so the data lands in its persisted volume rather than the host SQLite database. Use the same environment/provider settings as the application. The AIOps Challenge 2020 dataset is not imported by this pipeline: it has separate non-commercial research terms and a different telemetry format.

For persistent deployment, run the importer in a trusted operator environment with the same DATABASE_URL and settings as the backend. The --database override always selects a separate local SQLite store; RCAEval requires that override and cannot be synced to the live bank. Do not import raw datasets into the frontend or commit cache contents.


## Deployment verification

The sign-in page and dashboard show `/api/datasets/status`: aggregate counts of
public Postmortems.app reference memories and LogHub cases in the live workspace,
plus the recorded isolated RCAEval import check. No incident contents, private
record counts, provider keys, or benchmark answers are returned by this route.
The authenticated Memory Explorer and incident workspace contain the actual
records; a reference marked pending has not been retained in Hindsight. The
RCAEval count is local import evidence, not a model performance result or a
production benchmark corpus.
