# Case study: Coverage Check

Coverage Check asks a payer, thousands of times over, whether a patient's insurance is active. The payer is slow, rate-limited and often fails. This is what the project set out to prove, why it is built the way it is, and the evidence.

## The problem

Before a visit, a refill or a shipment, someone needs to know whether coverage is active. Asked in bulk, against an API with one limit for the whole account, the usual batch script fails in familiar ways: more workers push it over the limit; a retry after a timeout sends a check twice; a crash loses part of the batch; "member not found" is retried ten times while a server error gives up after one; and what's left over is an errors file nobody owns.

The claim is narrow and testable: **the payer never sees more than its limit, and every check ends exactly once, as covered, not covered or an exception with a reason, even while the machines running it are being killed.** Six invariants say it precisely ([spec §6](spec.md#6-invariants-and-failure-modes)), and the rest of the project keeps them true or proves they are.

## What a public eligibility API tells you to expect

There is no real payer here; the project calls a [mock of its own](mock-payer.md). Its shapes follow public descriptions, one of them a clearinghouse's, [Stedi](https://www.stedi.com/docs/healthcare/api-reference): limits per account on both requests per second and requests in flight, refused with 429; payers that can take [up to about a minute](https://www.stedi.com/docs/healthcare/send-eligibility-checks); and connectivity failures that are [worth retrying, while other errors are not](https://www.stedi.com/docs/healthcare/eligibility-troubleshooting). The rates, delays and limits in the mock are this project's own choices, not measured from any payer.

Those facts drive most of the design.

## Why it is built this way

**One limit means one limiter.** A limit that each worker enforces on itself holds only if every worker knows how many others exist, and during a rollout that is wrong by definition. The token bucket and the in-flight cap live in Postgres, on the database's clock, and a worker that gets neither waits ([ADR 0005](adr/0005-shared-limiter-in-postgres.md)). The limiter is set below the payer's limit, because what the payer sees depends on when requests arrive, not on when they left.

**Silence is not an answer.** A call that times out may still be running at the payer, and may already be billed. So every retry of a check carries the same idempotency key, and the payer replays its answer or says it is still working. There is one long timeout, so a late reply is simply heard. If a request may have arrived and nothing came back, its in-flight slot is left to expire and not handed on, since the payer may still be holding it ([ADR 0010](adr/0010-one-payer-key-per-check.md)).

**A dead worker must lose nothing, and a slow one must not overwrite.** Checks are claimed from Postgres with a lease. An expired lease puts the check back; a worker that comes back after losing it can record what it heard but can't finish the check. The queue, the results and the limiter share one database, so "done" and "result saved" commit together ([ADR 0004](adr/0004-postgres-as-the-job-queue.md)).

**Retry what can change.** Throttling, server errors and timeouts are retried with backoff and jitter, honouring `Retry-After`, up to a cap. "Member not found" goes straight to the exception queue, which people can read and requeue from.

**Don't take the engine's word for it.** The mock payer keeps its own log of every request, and the invariant report reads that log, not the workers' account of themselves.

**Use the platform only where it earns its place.** There is no autoscaling: the limiter sets the pace, so more pods would not finish sooner ([ADR 0012](adr/0012-no-autoscaling.md)). Kubernetes is here because "it survives pods dying" means little until a real scheduler is killing them.

## The evidence

- **Under chaos.** While a batch of 3,000 runs, one worker is killed outright and another deleted, workers are scaled up and down, the database pod is deleted, the payer fails about half its requests for a while, and both API pods are asked to leave (only one is allowed to). All six invariants have passed in every full run, on kind in CI and on EKS ([figures](../README.md#under-chaos), [on AWS](../README.md#on-aws)).
- **The cost of failure is time.** A batch takes about four minutes undisturbed and around five under chaos.
- **Watched.** Metrics, one trace per check and a dashboard, with each alert fired once on purpose and covered in the [runbook](runbook.md).
- **Valid output.** CI checks the FHIR R4 results with HL7's official validator.

## Where it stops

- **The margin under the limit is thin.** The limiter lets at most 18 requests start in a second against a limit of 20, and the payer has seen 19, because requests that set off apart can arrive together. The AWS runs showed the same, but didn't record where pods landed, so they don't say what delay between machines does.
- **Retries wait behind untried checks.** In a large batch a failing payer turns into exceptions late, and the alert for it is late too.
- **The billing promise leans on the payer** keeping idempotency keys for longer than a check can be retried. Real ones expire them.
- **A mock is only as hostile as its profile.** No X12, no real payer, no real data, and a handful of runs.

## What went wrong

- The first design gave each attempt its own key to the payer, so every retry after a timeout could be billed again. Found when planning the workers.
- The mock payer replayed a stored answer for a key it was still handling, against its own documented behaviour. A worker test caught it.
- The planned limiter setting wasted its only token on a late wake-up and ran short of its pace. Measuring showed it.
- Busy workers threw away good grants, because a grant's age was counted from before the wait for the lock. Seen in the logs of a large run.
- A reply of "active" with no plan would have crashed on every retry. Found on re-reading.
- The drill for a stuck lease shut the workers down cleanly first, so nothing was stuck and the alert rightly stayed quiet. CI caught it.
- The deploy role couldn't describe the cluster it had just made. Caught on review, before it could leave a cluster billing.
- A local cluster used far more disk than estimated, and filled it.
- The first AWS window hung for a quarter of an hour on a port-forward that was never really stopped. CI had run the same script, but never piped its output.

## How it was built

Built with Claude Code, in the open: spec and decision records first, then one thin slice per pull request, each planned before it was written, with the choices made and merged by Dan. The [pull requests](https://github.com/djwirz/coverage-check/pulls?q=is%3Apr) are the record.
