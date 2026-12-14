# Compare saved project scans

Run the evaluator from the repository root with Python 3.9 or later and Git. It reads existing reports and never starts the checker.

```sh
python3 -B benchmarks/bounded-model/evaluate.py \
	--projects checkouts --labels labels.json --before before.json \
	--config policy.yaml --reports reports --output comparison.json
```

## Inputs

Each service has a Git checkout at `checkouts/<service>`. Use the same clean revision for all scans. The evaluator checks the current HEAD against the old commit and warns about local Java or POM changes. Saved reports cannot prove which revision or policy produced them. The evaluator records the SHA-256 of the supplied policy file.

`labels.json` contains a JSON array. Each service, file, and rule combination needs a unique verdict. The commit can be a prefix. The line and rationale identify the example for review.

```json
[
  {"service":"orders","commit":"abc1234","file":"app/pom.xml","line":17,"rule":"DDD005","expected":false,"why":"The adapter has runtime scope."}
]
```

`before.json` maps each service to its full commit, input file count, rule counts, and original diagnostic locations. Keep repeated occurrences.

```json
{
  "orders": {
    "commit":"abc1234567890123456789012345678901234567",
    "files":12,
    "counts":{"DDD005":1},
    "locations":[["app/pom.xml:17","DDD005"]]
  }
}
```

Save each new report under `reports/<service>/`. Use `check --full --no-baseline --format json --config policy.yaml` for all five runs. Keep the classpath fixed across deep runs.

| File | Additional flags |
| --- | --- |
| `fast.json` | None |
| `strict.json` | `--disable-component policy` |
| `deep.json` | `--deep` |
| `no-call.json` | `--deep --disable-component call-graph` |
| `no-types.json` | `--deep --disable-component type-resolution` |

The filename `strict.json` identifies the run without project policy. The checker flag `--strict` changes the exit threshold.

## Read the comparison

Start with `warnings`. A different file count can change the comparison. Matching counts alone cannot establish identical inputs. Partial scans retain observed outcomes, including provisional misses. Disabling type resolution also removes checks that require resolved types. Zero compiler errors in that run says nothing about type coverage.

- `variants` contains raw diagnostic counts by severity and rule, both overall and per service. The old format lacks severity and completeness data, so it uses `UNKNOWN` and `null`.
- `labels[].outcomes` compares all six runs. Any hit on the same service, file, and rule counts once, even on a different line. A match can refer to a different violation in that file.
- `tp`, `tn`, `fp`, and `fn` count reviewed labels. Each entry in `errors` includes the rationale, reference line, and observed lines.
- `unclassified` counts findings outside the labels and distinct file-rule pairs by rule. These findings remain unjudged. The reviewed sample cannot establish accuracy across the projects.

Exit code 0 means the evaluator wrote a comparison. Inspect partial results before drawing conclusions. Invalid inputs or missing reports exit with code 2.
