# Distributed Concurrency

**Distributed concurrency** concerns business invariants that span independently executing and independently failing components. A local transaction makes reads and writes atomic and isolated within one transactional resource, but a business operation crossing **services, databases, queues, or external systems** has no single local concurrency-control boundary. Each participant commits and fails independently.

Consider an order workflow that must:

1. create the order;
2. reserve inventory;
3. charge the customer;
4. arrange delivery.

Each step may be transactional inside its own service, but [transaction isolation](Databases/Fundamentals/02%20Transaction%20Isolation.md) does not extend across the local commits. Other actors can observe or modify business state between steps. Two sources of uncertainty follow:

- **Concurrency:** another workflow may change relevant state while this workflow is still in progress.
- **Partial failure:** one step may succeed while another fails, times out, or becomes unreachable.

Preserving the business invariant therefore requires a defined meaning for visible intermediate state, coordination of conflicting workflows, recovery of partial work, and protection against repeated requests or messages repeating side effects.

## Local Transactions Do Not Create a Distributed Transaction

Suppose an order service and an inventory service use separate databases. Two orders try to reserve the last unit. Initially:

```text
Order 42     = pending
Product X    = 1 unit available
```

| Time | Workflow A | Workflow B | Inventory state |
| --- | --- | --- | --- |
| `t0` | Reads product as available | — | `1 available` |
| `t1` | — | Reads product as available | `1 available` |
| `t2` | Requests reservation | — | `1 available` |
| `t3` | — | Requests reservation | `1 available` |
| `t4` | Inventory commits reservation for A | — | `0 available` |
| `t5` | — | Inventory rejects B | `0 available` |

The inventory service protects its own invariant atomically, for example through [pessimistic or optimistic concurrency control](Backend%20Engineering/Concurrency/01%20Concurrency%20Fundamentals.md#Concurrency%20Control%20Strategies). The order service relies on that protection through the inventory service rather than accessing its database directly.

This prevents both orders from reserving the last unit, but does not make the complete workflow an atomic [distributed transaction](Databases/Fundamentals/06%20Distributed%20Transactions.md). Workflow A may reserve inventory and then fail before payment succeeds; its committed reservation must be completed or reversed.

> **Local transaction isolation protects one transactional resource. Distributed coordination protects a business operation that crosses several transactional resources.**

## Sagas

A **Saga** divides a long-running business operation into local transactions that commit independently. If a later step fails, **compensating actions** correct committed effects where a business correction exists. In the order workflow, the actions might cancel the order, release inventory, refund a charge, or cancel delivery. Which actions are needed depends on the steps that committed and whether their effects remain reversible.

### Orchestration and Choreography

Saga coordination determines where the next action is chosen and how progress is tracked:

- **Orchestration:** A controller tracks workflow state and sends commands to participants. Explicit transitions make complex branching and recovery easier to follow. The controller still needs durable state and recovery infrastructure; progress held only in its process disappears on a crash.
- **Choreography:** Participants react to events and publish events that trigger subsequent work. This removes the central controller, but the end-to-end flow is distributed across handlers. Dependencies, cycles, and failures become harder to track as the workflow grows.

Both approaches require correlation identifiers, reliable message publication, and duplicate-safe handlers. [Saga coordination approaches](https://learn.microsoft.com/en-us/azure/architecture/patterns/saga) differ in where coordination runs; neither makes the local commits atomic or isolated as a group, nor removes the need for recovery.

### Durable Progress and Crash Recovery

An in-memory sequence of remote calls loses its progress if the process disappears after a participant commits but before the workflow records success. Recovery requires durable evidence that distinguishes completed, pending, and unresolved steps:

- **Workflow identity:** A stable Saga identifier correlates commands, responses, and compensations with the same business operation.
- **Step history:** Durable records retain completed steps, their results, and the information needed for compensation.
- **Recovery position:** The current forward or compensation position survives a crash, allowing recovery to resume unfinished work rather than restart every side effect.

An outbox records an outgoing command alongside the local workflow transition, closing the gap between changing local state and publishing the command. It does not determine whether the remote participant executed an unanswered command. Recovery must then account for distinct unresolved outcomes:

- **Unanswered command:** After restart, retry it with duplicate protection or query its outcome. During a partition, the step remains unresolved until communication recovers or a business recovery policy applies.
- **Failed compensation:** Keep it durably tracked for retry or manual escalation rather than record it as terminal success. [Compensation recovery](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction) depends on retaining that progress.

Retries do not guarantee progress when a participant remains unavailable or an operation cannot succeed.

### Intermediate State Is Real State

Because each Saga step commits independently, its intermediate state is visible before the whole operation completes. Suppose inventory is reserved before payment completes:

| Time | Order Saga | Another customer | Inventory state |
| --- | --- | --- | --- |
| `t0` | Reserves last unit | — | `reserved` |
| `t1` | Begins payment | Tries to buy same product | `reserved` |
| `t2` | Payment fails | Cannot reserve product | `reserved` |
| `t3` | Releases inventory as compensation | — | `available` |

The other customer cannot reserve the unit even though the first Saga eventually fails. That is not necessarily incorrect: the reservation may be the intended concurrency-control mechanism. The application must define **which intermediate states are externally visible and what they mean** instead of treating the Saga as isolated.

## Compensation Is Not Rollback

A local transaction rolls back uncommitted changes. A distributed compensation instead runs **after** an earlier transaction committed. For example:

```text
charge customer → committed
shipping fails
refund customer → new operation
```

The refund does not erase the charge: both operations happened. Treating compensation as a new operation has several consequences:

- The charge and refund may appear separately in financial records, audit logs, notifications, and external systems.
- Compensation itself can fail and require retries.
- Some effects cannot be perfectly reversed: an email cannot be unsent, a package may have left a warehouse, and a market order may already have changed the external world.

These limits make an operation's recovery behavior part of Saga design:

- **Compensable operations:** A meaningful business correction exists, even if it cannot restore the exact original state.
- **Retriable operations:** Repeating the same logical operation safely makes progress if the underlying failure is transient.
- **Irreversible operations:** No adequate correction exists. Delay them until the required validations and reservations have succeeded.

### Forward Recovery, Backward Recovery, and the Pivot

When a step fails, the valid business outcome determines the direction of recovery:

- **Backward recovery:** Compensate completed steps when the business operation should be abandoned. The original sequential Saga model compensates in reverse order; independent business corrections can follow another order if their dependencies permit it.
- **Forward recovery:** Retry or otherwise complete the remaining work when fulfilling the operation remains the valid business outcome.

The **pivot** is the point of no return in a workflow designed around these directions. Failure before the pivot leads to compensation of the completed prefix; after the pivot succeeds, the remaining steps require forward recovery. An irreversible action therefore needs a credible path to completion, not merely a retry loop. [Saga pivot and retryable steps](https://learn.microsoft.com/en-us/azure/architecture/patterns/saga) make this boundary explicit.

> [!warning] Compensation races with ordinary work
> Compensation must account for concurrent changes and an original action whose outcome remains uncertain:
>
> - Target the action's own effect rather than restore an old snapshot over concurrent changes. Release reservation `R` instead of resetting available inventory to the quantity observed before `R`.
> - Reject or reconcile a delayed successful reservation that arrives after cancellation begins. Neither a timeout nor sending a compensation proves that the original action stopped.

The original [Sagas model](https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf) permits interleaving and uses semantic compensation rather than restoring a pre-Saga database image. A Saga is appropriate only when intermediate visibility and the remaining consequences of irreversible effects are acceptable. Strict all-or-nothing visibility requires a different transactional boundary.

## Concurrent Sagas

A Saga handles partial completion, but does not isolate concurrent workflows. Suppose two Sagas read the same booking before either tries to reserve it. Initially:

```text
booking.status = available
```

| Time | Saga A | Saga B | Booking state |
| --- | --- | --- | --- |
| `t0` | Reads `available` | — | `available` |
| `t1` | — | Reads `available` | `available` |
| `t2` | Attempts reservation | — | `available` |
| `t3` | — | Attempts reservation | `available` |

If reservation uses a blind write, both Sagas may believe they succeeded. The [optimistic concurrency](Backend%20Engineering/Concurrency/01%20Concurrency%20Fundamentals.md#Optimistic%20Concurrency%20Control) rule still applies: final validation and the state transition must share one atomic boundary. The service that owns the booking can enforce this with a conditional write:

```sql
UPDATE bookings
SET status = 'reserved'
WHERE id = 123
  AND status = 'available';
```

Only one Saga changes `available` to `reserved`; the other modifies zero rows and must handle the conflict. The conditional write protects that reservation, not the whole Saga:

- **Intermediate-state exposure:** Another Saga can act on a committed intermediate value or change state between steps.
- **Compensation scope:** Compensation does not automatically undo another Saga's decisions.
- **Per-transition validation:** A check only at the Saga's start cannot protect later state transitions.

**Each service protects its immediate invariants where authoritative state changes; the workflow coordinates the consequences across services.**

## Semantic Locks

A **semantic lock** restricts conflicting business operations through visible domain state rather than a database lock held across the workflow. For example:

```text
order.status = PAYMENT_PENDING
```

Under a rule that prohibits cancellation or fulfillment while payment is pending, other services inspect `PAYMENT_PENDING` to decide whether those operations are valid. This expresses a restriction lasting seconds, minutes, or longer without holding a database lock across network calls, which would couple participants and create contention.

The restriction needs enforcement and recovery at the authoritative state boundary:

- **Atomic enforcement:** Every conflicting operation must check the state and update it atomically. A read before a later write leaves a race.
- **Protection identity:** A workflow or reservation identity prevents a delayed command from releasing another workflow's protection.
- **Crash recovery:** If the workflow crashes in `PAYMENT_PENDING`, a timeout, reconciliation process, or another recovery mechanism must determine the next state.

## Try-Confirm/Cancel

**Try-Confirm/Cancel (TCC)** makes reservation an explicit contract with each participant. Rather than commit the final business effect and later compensate it, participants reserve what completion requires:

1. **Try:** Validate the request and reserve the resources needed for completion, for example by changing a seat from `AVAILABLE` to `RESERVED`.
2. **Resolve:** Choose one terminal outcome for that reservation:
    - **Confirm:** Consume the reservation and finalize the effect, such as changing the seat to `SOLD`.
    - **Cancel:** Release the reservation if the operation is abandoned, making the seat available again.

Confirm and Cancel are alternatives for the same reservation. The participant must serialize competing terminal transitions and recognize repeated commands by reservation identity. [TCC reservation semantics](https://docs.oracle.com/en/database/oracle/transaction-manager-for-microservices/26.1/tmmdv/tcc-transaction-model.html) depend on application-defined resources and participant behavior.

Compared with general Saga compensation, TCC reduces the need to reverse completed effects. The trade-off is that reservations hold business capacity while the decision is pending, and every participant must implement the protocol. Inventory, seats, and authorized funds have meaningful reservation semantics; arbitrary external effects do not necessarily have them.

The reservation and its terminal decision remain subject to distributed failure:

- **Expiry:** A timeout bounds how long abandoned work consumes capacity. Expiry and Confirm must compete through an atomic state transition; a late Confirm cannot assume an expired reservation still exists. Expiry policy must agree with the workflow's decision and recovery rules, rather than silently release resources needed by an already chosen completion path.
- **Outcome ambiguity:** A lost Confirm response does not prove that confirmation failed. Query or retry the same reservation before deciding recovery; sending Cancel does not prove that a concurrent Confirm was undone.
- **Partial completion:** During a partition, some participants can remain reserved while others have finalized. Durable decision tracking and retries are still required. Reservation APIs alone provide neither universal atomic commit nor isolation across all participants.

## Reliable Cross-Service Handoffs

A lost response leaves the participant's outcome unknown: it may have acted before its acknowledgment disappeared. A stable operation identity lets the workflow retry without treating each delivery as new work, provided the participant handles duplicates safely. Two [reliable-delivery mechanisms](Backend%20Engineering/06%20Reliable%20Distributed%20Operations.md) protect different local handoffs:

- **Transactional outbox:** Records publication intent with the sender's local state change.
- **Processed-message record:** Records message identity with the receiver's local effect, preventing redelivery from repeating that protected effect.

Neither mechanism makes the whole workflow atomic or determines an unknown remote outcome by itself. A timeout means the caller stopped waiting, not that the participant's action failed.

## Reconciliation

A **reconciliation process** compares actual distributed state with expected business invariants. It repairs or escalates discrepancies left when the normal workflow does not finish correctly.

For example, it may find:

```text
order = PAID
inventory = RESERVED
shipment = missing
```

The process may then retry shipment creation. Unlike compensation for a known failed step, reconciliation first detects the discrepancy. Durable workflow state, operation identifiers, timestamps, and audit records provide evidence of which actions already occurred.

## Invariant Protection Across Boundaries

A distributed system cannot rely on one global lock or one local ACID transaction to make every business operation instantaneous. Instead, each mechanism protects a particular boundary or stage of the operation:

- **Local invariants:** Each service protects the state and invariants it owns.
- **Concurrent updates:** Pessimistic or optimistic concurrency control protects conflicting changes where appropriate.
- **Workflow visibility:** Long-running workflows make their intermediate states explicit.
- **Failure recovery:** Retries or compensating actions address failed steps.
- **Duplicate delivery:** Idempotency or deduplication prevents repeated business effects.
- **Message publication:** Patterns such as the outbox connect local database changes to publication intent.
- **Residual discrepancies:** Reconciliation repairs states that escape the normal workflow.

The design question is:

> **Which business invariants must hold immediately, which may be temporarily violated, and what mechanism eventually restores or confirms them?**

Local [transaction isolation](Databases/Fundamentals/02%20Transaction%20Isolation.md) protects each transactional boundary; coordinating across those boundaries protects the business operation.
