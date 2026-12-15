# Reliable Distributed Operations

A distributed operation crosses a communication boundary whose outcome may remain unknown to its caller. A lost response or acknowledgment does not reveal whether the receiver performed the work. Recovery therefore repeats requests or messages, while correctness requires repeated delivery not to repeat an intended business effect.

The mechanisms below separate an operation's **logical identity** from its individual delivery attempts and connect local state changes to durable publication or consumption. They protect effects only within their stated atomic boundaries; they do not turn several services into one transaction.

## Failure Ambiguity

Distributed calls have a fundamental ambiguity: **a missing response does not reveal whether the remote operation happened**.

Suppose a client sends a payment request.

| Time | Client                                   | Payment service             |
| ---- | ---------------------------------------- | --------------------------- |
| `t0` | Sends `charge $100`                      | —                           |
| `t1` | —                                        | Receives request            |
| `t2` | —                                        | Charges `$100` successfully |
| `t3` | Waiting for response                     | Sends success response      |
| `t4` | Connection fails before response arrives | —                           |

From the client's perspective, the result is unknown.

The request may have:

- never reached the service;
- reached the service but failed before executing;
- succeeded while the response was lost;
- still be executing.

A timeout can therefore tell the caller **that it stopped waiting**, but not whether the remote side effect occurred.

This is why retries and idempotency are tightly connected.

## Idempotency

An operation is **idempotent** when repeating the same intended operation does not produce additional business effects after the first successful application.

For example:

```text
increase(1)
```

is not naturally idempotent:

| Attempt | Value before | Value after |
| --- | ---: | ---: |
| first | `10` | `11` |
| retry | `11` | `12` |

Every execution adds another effect.

By contrast:

```text
set(5)
```

is naturally idempotent:

| Attempt | Value before | Value after |
| --- | ---: | ---: |
| first | `10` | `5` |
| retry | `5` | `5` |

Repeating the operation does not compound the state change.

Idempotency is particularly important in distributed systems because retries are often necessary precisely when the result of the previous attempt is unknown. An idempotent interface lets a caller retry without first proving whether the previous attempt completed.

### Idempotency Is About the Logical Operation

Idempotency does not mean that literally nothing changes when an operation is repeated.

A repeated request may still:

- create access logs;
- update metrics;
- perform authentication;
- consume CPU and network resources;
- refresh bookkeeping timestamps.

The important property is that the **intended business effect is not applied again**.

Likewise, two requests with identical payloads are not necessarily retries of the same logical operation. A customer may intentionally buy the same product twice. The system therefore often needs an explicit identity for the operation rather than deduplicating requests merely because their contents look similar.

## Idempotency Keys

A naturally non-idempotent operation can be made idempotent by assigning a stable identifier to the **logical operation**.

For an HTTP API, the client may send:

```http
POST /payments
Idempotency-Key: 8df7c8a4-...
```

The first request executes normally. The server records that the key represents this payment operation and stores enough information to recognize future retries.

A repeated request using the same key is then treated as another delivery of the **same operation**, not as a new payment.

Conceptually:

| Time | Client                              | Server                                          |
| ---- | ----------------------------------- | ----------------------------------------------- |
| `t0` | Sends operation with key `K`        | —                                               |
| `t1` | —                                   | Atomically claims `K`                           |
| `t2` | —                                   | Performs business operation                     |
| `t3` | Response is lost                    | Records result for `K`                          |
| `t4` | Retries with key `K`                | —                                               |
| `t5` | —                                   | Finds existing `K`; does not repeat side effect |
| `t6` | Receives original/equivalent result | —                                               |
|      |                                     |                                                 |

The key must remain stable across retries. Generating a new key for every network attempt defeats the mechanism because the server can no longer distinguish a retry from a genuinely new operation.

### The Idempotency Record Must Be Atomic

The deduplication mechanism introduces its own concurrency problem.

This is unsafe:

```text
if key does not exist:
    // another request with the same key can arrive here
    execute operation
    store key
```

Two concurrent deliveries can both observe that the key is absent and both execute the side effect.

The server therefore needs an atomic boundary that ensures only one actor can successfully claim a key.

For example, a database table can enforce a unique constraint:

```sql
INSERT INTO idempotency_keys (key, status)
VALUES ('K', 'processing');
```

If `key` is unique, only one concurrent request can create the record. Other requests receive a uniqueness conflict and can inspect the existing operation instead of executing a duplicate.

The same principle can be implemented using an atomic conditional write in another database.

This follows the same rule described in [Optimistic Concurrency Control](Backend%20Engineering/Concurrency/01%20Concurrency%20Fundamentals.md#Optimistic%20Concurrency%20Control): **validation and state transition must happen atomically**.

### Idempotency Key Scope

An idempotency key needs a well-defined scope.

The system must know what uniqueness means, for example:

```text
(customer, idempotency_key)
```

or:

```text
(API operation, idempotency_key)
```

A globally unique key may also be used.

The important property is that two unrelated operations must not accidentally collide while retries of the same operation resolve to the same identity.

The server should also associate the key with the original operation's relevant parameters. If the same key is later reused with a materially different request, silently returning the old result can hide a client bug. A common policy is to reject reuse of the key with different parameters.

### Storing the Result

Deduplication is stronger when the server stores the outcome associated with the key, not merely that the key was seen.

For example:

```text
K → succeeded → payment_id=456
```

A retry can then return the original result instead of merely saying that the duplicate was ignored.

The record may need to represent several states:

```text
processing
succeeded
failed
```

A concurrent retry that sees `processing` should not start the operation again. It may wait, return a retryable response, or query the operation later depending on the API design.

An API may also explicitly indicate that a response came from a previous execution, for example with an implementation-specific header such as:

```http
Idempotency-Replayed: true
```

This is not required for idempotency itself; it is only a diagnostic or API-level signal that the server recognized the request as a retry.

### Naturally Idempotent Write Patterns

Not every idempotent write requires a separate idempotency-key table.

An **upsert-style write** can be naturally idempotent when it deterministically converges on the same state. For example:

```sql
INSERT INTO user_preferences (user_id, theme)
VALUES (123, 'dark')
ON CONFLICT (user_id)
DO UPDATE SET theme = 'dark';
```

Repeating the same logical operation does not create additional preference records or compound the effect; the state converges on `theme = 'dark'`.

The same idea applies to set-like operations such as:

```text
set status = CLOSED
ensure membership exists
replace configuration with version V
```

Whether such an operation is truly idempotent depends on its **business semantics**, not merely on the database syntax. An upsert that increments a counter or appends another child record on every conflict would still be non-idempotent.

### Idempotency Retention

Idempotency records cannot necessarily be stored forever.

Systems often retain keys for a bounded period. After expiration, the same key may be treated as new.

That retention period becomes part of the API's semantics: a retry is protected only while the server still remembers the logical operation.

The appropriate duration depends on how long delayed or repeated deliveries may realistically occur and how expensive duplicate execution would be.

## Message Delivery and Duplicate Processing

Asynchronous systems have the same [failure ambiguity](#Failure%20Ambiguity) as request-response communication, but it can appear on **both sides of the broker**.

On the producer side, the application needs confirmation that responsibility for a message successfully moved to the broker. If the broker accepts a message but its confirmation is lost, the producer cannot distinguish that case from one in which the message never reached the broker.

| Time | Producer | Broker |
| --- | --- | --- |
| `t0` | Sends `M1` | — |
| `t1` | — | Accepts `M1` |
| `t2` | Waits for confirmation | Sends confirmation |
| `t3` | Connection fails before receiving it | Already accepted `M1` |
| `t4` | Retries `M1` | Receives the publication again |

The retry happens because the result is **ambiguous**, not because the producer knows that the original publication failed.

Some brokers can recognize particular producer retransmissions and avoid storing another copy. This is another form of idempotency, but its identity belongs to the messaging protocol rather than to the business operation. It does not determine whether two independent publications represent the same logical purchase, payment, or order.

On the consumer side, the broker must determine whether a delivered message was successfully processed. If processing cannot be confirmed, reliable messaging systems commonly make the work available again rather than risk losing it. This deliberately introduces the possibility of duplicate processing.

### Queue-Based Redelivery

In queue-oriented messaging, delivering a message usually gives a consumer temporary responsibility for processing it. The broker keeps enough state to determine that processing has not yet been confirmed.

If completion is not confirmed, the message can become eligible for delivery again. Different brokers determine this point differently.

> [!example] SQS and RabbitMQ
> **Amazon SQS** temporarily hides a received message from other consumers. If the consumer does not complete processing and remove the message before this visibility period expires, the message becomes visible and can be delivered again.
>
> **RabbitMQ** instead tracks whether a delivery has been acknowledged. If a consumer disappears while a message remains unacknowledged, or explicitly asks for it to be requeued, the message can be delivered again.
>
> Both mechanisms solve the same problem: the broker cannot assume that delivering a message means its business effect completed successfully.

Suppose a consumer processes `M1` and commits its business effect, but fails before confirming completion to the broker.

| Time | Consumer | Broker |
| --- | --- | --- |
| `t0` | Receives `M1` | Considers `M1` in progress |
| `t1` | Commits business effect | Waits for completion |
| `t2` | Crashes before confirming completion | Still considers delivery incomplete |
| `t3` | — | Makes `M1` eligible for delivery again |
| `t4` | Receives `M1` again | — |

The broker faces a fundamental trade-off. If it assumes success, it can lose work that actually failed. If it retries, it can repeat work that actually succeeded. **At-least-once delivery chooses the second trade-off:** preserve the work even if duplicate processing must be tolerated.

Without deduplication, the business effect can therefore occur twice. The consumer can instead treat the message ID as an [idempotency key](#Idempotency%20Keys) and atomically record that the logical message has already been applied.

### Log-Based Replay

Log-oriented messaging uses a different model. Consuming a message does not necessarily remove it from the broker. Messages remain in an ordered log, while consumers separately record how far through that log they have successfully processed.

If a consumer applies a business effect but fails before recording its new progress, a later consumer can resume from the older position and process the same message again.

| Time | Consumer | Business state | Recorded progress |
| --- | --- | --- | --- |
| `t0` | Reads `M1` | Unchanged | Before `M1` |
| `t1` | Applies business effect | Changed | Before `M1` |
| `t2` | Crashes | Changed | Before `M1` |
| `t3` | Restarts | Changed | Before `M1` |
| `t4` | Reads `M1` again | Effect may repeat | Before `M1` |

Kafka is a common example of this model. It records consumer progress using **offsets**. The message itself does not need to be requeued: it remained in the log, and the consumer simply resumes from a position from which that message is still visible.

> [!example] Kafka Producer Idempotency
> Kafka can distinguish a producer retry from a new publication by associating publications with a producer identity and sequence information. If the producer retransmits the same publication because its acknowledgement was lost, Kafka can recognize the retransmission instead of appending another copy.
>
> This is different from an application-level [idempotency key](#Idempotency%20Keys). Two explicit publications from the application are still two messages, even if their payloads are identical. Kafka cannot infer whether they mean “retry purchase A” or “the customer bought the same product again.” That distinction requires a business identity such as an order or payment ID.

Queue redelivery and log replay therefore reach the same application-level consequence through different transport mechanisms: **the same logical operation may be processed more than once**. This is why at-least-once messaging requires idempotent processing or equivalent deduplication whenever duplicate effects are unsafe.

## Atomic Boundaries Around Message Delivery

A message-driven business change crosses two local atomicity boundaries. The producer must retain publication intent when it commits its state change; the consumer must retain processing evidence when it commits the message's effect. The outbox and inbox patterns protect those boundaries separately. They do not make broker delivery and both databases one transaction.

### Transactional Outbox

A database commit and a broker publication are separate operations. Committing first risks a state change with no message if the process crashes before publishing. Publishing first risks a message about a change whose database transaction later fails.

The **transactional outbox** ties publication intent to the local commit, not broker acceptance to that commit:

1. In one database transaction, write the business change and an outbox record describing the outgoing message. Both commit or neither does.
2. A separate relay reads committed outbox records and publishes their messages to the broker.
3. After publication is acknowledged, the relay records completion so it can continue with pending messages.

The relay can crash after the broker accepts a message but before it records completion. Retrying may publish that message again, so consumers still need duplicate-safe processing. The atomic guarantee covers only the business change and outbox record in the local database. [Transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) publication progresses while the relay keeps retrying and the broker becomes reachable; it does not guarantee exactly-once execution across the distributed system.

### Inbox / Processed-Message Pattern

Recording a message as processed and applying its business update are separate writes unless the consumer joins them in one transaction. Applying the update first risks repeating it after a crash; recording the message first risks skipping an update that never committed.

The **inbox**, or **processed-message**, pattern ties processing evidence to the local business effect. Its database-backed form requires an atomic guarantee that at most one transaction commits a given message identity, commonly enforced by a unique constraint. A separate read-then-insert check does not provide that guarantee.

1. Begin a database transaction and try to insert a processed-message record for the message identity.
2. If the insert succeeds, apply the business update and commit both writes together. If the identity was already committed, skip the update.
3. Acknowledge the delivery after confirming either the new commit or a previously processed identity.

If the consumer crashes after commit but before acknowledgment, the broker may redeliver the message. On redelivery, the consumer tries the same insert; once it confirms that the identity was committed, it skips the business update and acknowledges this delivery. If the first transaction rolled back, neither write exists and the new delivery can process the message.

Concurrent deliveries do not need to see each other's uncommitted records. The database-enforced identity guarantee prevents both transactions from committing the same identity; if one rolls back, the other can proceed.

- **Retention:** Deduplication lasts only while the message identity is retained.
- **Atomic boundary:** The transaction protects only its local state; an external service call needs its own idempotency or coordination mechanism.
- **Progress:** Deduplication does not ensure that processing eventually succeeds.

## Exactly-Once Delivery vs. Exactly-Once Effect

The phrase **exactly once** is easy to misinterpret.

A network cannot generally prevent every duplicate transmission while also recovering transparently from all ambiguous failures. Messages and requests may be retried because neither side can always know what the other side observed before a failure.

What applications usually need is not "the bytes were delivered exactly once", but:

> **the logical business effect is applied exactly once despite possible duplicate delivery.**

Idempotency keys, unique constraints, transactional inboxes, conditional writes, and deduplication records are mechanisms for achieving that property within a defined state boundary.

The distinction is important because a transport can redeliver a message while the application still produces only one durable effect.
