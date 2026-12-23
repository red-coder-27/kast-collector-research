# KAST Collector Research

### Reliable Ballot Collection · Transaction Integrity · Fault Recovery · Distributed Voting

<p align="center">
  <strong>An independent engineering research prototype exploring reliable ballot collection for distributed electronic voting systems.</strong>
</p>

<p align="center">
  <a href="https://github.com/red-coder-27/kast-collector-research">
    <img src="https://img.shields.io/badge/GitHub-kast--collector--research-181717?logo=github" alt="GitHub Repository" />
  </a>
  <img src="https://img.shields.io/badge/Language-Python%203-blue?logo=python" alt="Python 3" />
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite" alt="SQLite" />
  <img src="https://img.shields.io/badge/Testing-Unittest-success" alt="Unittest" />
  <img src="https://img.shields.io/badge/Status-Research%20Prototype-orange" alt="Research Prototype" />
  <img src="https://img.shields.io/badge/ElectionGuard-Not%20Integrated-lightgrey" alt="ElectionGuard Not Integrated" />
</p>

---

## 1. Overview

**KAST Collector Research** is an independent engineering research project investigating the reliability and persistence requirements of a host-operated ballot collection architecture for electronic voting applications.

The project explores a fundamental distributed-systems problem:

> How can a voting application reliably receive, persist, and acknowledge encrypted ballot submissions when communication failures, duplicate messages, concurrent operations, and election lifecycle changes occur?

The prototype models a designated election host acting as a ballot collector. Participants submit encrypted ballot payloads, and the collector manages submission state using a persistent SQLite database.

The initial implementation focuses on correctness at the collection and storage layer before introducing XMPP transport or integrating an ElectionGuard implementation.

This research is relevant to KAST architecture discussions and potential Season of KDE contributions. It is an independent prototype, not an official KDE or KAST component.

## 2. Problem Statement

A distributed voting application must handle more than simply receiving a ballot.

Consider the following situations:

- A participant submits a ballot, but the acknowledgement is lost.
- The participant retries because they cannot determine whether the original submission succeeded.
- Two submissions arrive concurrently.
- A database operation fails halfway through ballot processing.
- An election closes while a participant is submitting a ballot.
- The collector restarts after accepting submissions.

Without appropriate safeguards, these situations can result in duplicate records, inconsistent voter state, lost submissions, or acceptance of ballots after election closure.

This project investigates these problems through an incremental implementation and a collection of reliability experiments.

## 3. System Architecture

The prototype explores a **host-as-collector model**.

A meeting host operates the collector, while participants submit encrypted ballot payloads through a communication layer.

### Current prototype architecture

```mermaid
flowchart TB
    subgraph CLIENT["Participant Layer"]
        A["Participant A"]
        B["Participant B"]
        C["Participant N"]
    end

    subgraph COLLECTOR["Implemented Collector"]
        API["Ballot Submission Handler"]
        VALIDATE["Submission Validation"]
        IDEMPOTENCY["Duplicate and Retry Detection"]
        LIFECYCLE["Election Lifecycle Check"]
        TX["SQLite Transaction Manager"]
    end

    subgraph STORAGE["Persistent Storage"]
        DB[("SQLite Database")]
        E["Elections"]
        V["Voters"]
        BAL["Ballots"]
    end

    A --> API
    B --> API
    C --> API

    API --> VALIDATE
    VALIDATE --> IDEMPOTENCY
    IDEMPOTENCY --> LIFECYCLE
    LIFECYCLE --> TX

    TX --> DB
    DB --> E
    DB --> V
    DB --> BAL

    classDef implemented fill:#d1fae5,stroke:#059669,color:#064e3b
    class API,VALIDATE,IDEMPOTENCY,LIFECYCLE,TX,DB,E,V,BAL implemented
```

### Proposed future transport architecture

```mermaid
flowchart TB
    subgraph PARTICIPANTS["Participant Clients"]
        A["Participant A"]
        B["Participant B"]
        C["Participant N"]
    end

    X["XMPP Messaging / Multi-User Chat"]

    subgraph HOST["Host-operated Collector"]
        R["Ballot Message Receiver"]
        V["Ballot Intake and Validation"]
        P["Persistent Storage Interface"]
    end

    DB[("Election Database")]

    A -.-> X
    B -.-> X
    C -.-> X

    X -.-> R
    R --> V
    V --> P
    P --> DB

    classDef planned fill:#fef3c7,stroke:#d97706,color:#78350f
    class X planned
```

*The XMPP architecture is a proposed research direction, not an implemented or confirmed KAST architecture.*

## 4. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3 | Collector implementation and experiments |
| SQLite | Persistent local ballot storage |
| Python `sqlite3` | Database connectivity and transactions |
| Python `unittest` | Automated unit testing |
| `threading` | Concurrent execution experiments |
| `ThreadPoolExecutor` | Concurrent submission testing |
| Git | Source control and experiment tracking |
| Ubuntu on WSL | Development environment |

### Planned technologies

- **Slixmpp:** XMPP client and messaging integration.
- **ElectionGuard:** Research into encrypted ballot validation, casting, and election tallying.
- **XMPP Multi-User Chat:** Investigation of shared ballot transport.

These technologies are not yet integrated.

## 5. Database Design

The current implementation uses three relational tables.

### `elections`

Stores election lifecycle information.

| Column | Description |
|---|---|
| `election_id` | Unique election identifier |
| `status` | Election status: `OPEN` or `CLOSED` |
| `created_at` | Election creation timestamp |

### `voters`

Tracks voter registration and submission status.

| Column | Description |
|---|---|
| `election_id` | Associated election |
| `voter_jid` | Participant's JID |
| `has_voted` | Indicates whether a ballot has been accepted |

Composite primary key:

`(election_id, voter_jid)`

### `ballots`

Stores submitted encrypted ballot payloads.

| Column | Description |
|---|---|
| `ballot_id` | Ballot identifier |
| `election_id` | Associated election |
| `voter_jid` | Associated registered voter |
| `encrypted_ballot` | Encrypted ballot payload |
| `accepted_at` | Ballot acceptance timestamp |

Database constraints include:

- Unique ballot ID.
- One stored ballot per voter per election.
- Foreign-key relationships between elections, voters, and ballots.

**Privacy consideration:** The current schema associates voter JIDs directly with ballot records. Consequently, it does not provide ballot anonymity or unlinkability. This is a simplified collection model, not an appropriate final privacy architecture for a real election.

## 6. Ballot Submission Workflow

The submission process follows this sequence:

1. Receive the ballot submission.
2. Validate required submission fields.
3. Begin a SQLite write transaction.
4. Verify voter registration.
5. Check for an existing submission.
6. Handle an identical retry or reject a different second ballot.
7. Verify that the election is open for new submissions.
8. Insert the ballot record.
9. Update the voter's submission status.
10. Commit the transaction and return the submission receipt.

### Submission sequence diagram

```mermaid
sequenceDiagram
    autonumber
    participant P as Participant
    participant C as Collector
    participant DB as SQLite Database

    P->>C: Submit encrypted ballot
    C->>DB: BEGIN IMMEDIATE

    C->>DB: Verify voter registration
    DB-->>C: Voter record

    C->>DB: Check existing ballot

    alt Identical ballot already exists
        DB-->>C: Existing ballot and receipt
        C-->>P: Return original receipt
    else Different ballot already exists
        DB-->>C: Existing submission found
        C-->>P: Reject second submission
    else No existing ballot
        C->>DB: Verify election is OPEN
        DB-->>C: Election status

        C->>DB: Insert encrypted ballot
        C->>DB: Update voter has_voted = 1

        C->>DB: COMMIT
        DB-->>C: Transaction committed

        C-->>P: Return acceptance receipt
    end
```

### Transaction integrity

The ballot insertion and voter-state update are performed within the same transaction.

If either operation fails, the transaction must not leave a partially updated database state.

The implementation uses SQLite's `BEGIN IMMEDIATE` transaction mode to acquire a write reservation before processing the submission.

### Idempotent submission handling

A network acknowledgement can be lost even after the database has successfully committed a ballot.

If the participant retries an identical submission, the collector checks the existing record and returns the original acceptance receipt rather than inserting another ballot.

The current prototype identifies an identical retry using the ballot ID and encrypted payload.

This is an initial idempotency strategy. A production protocol would require a carefully specified submission identifier, payload-integrity checks, and authenticated request handling.

## 7. Reliability and Fault-Injection Experiments

The project includes independent experiments designed to investigate important failure scenarios.

### Experiment 1 — Unit Testing

**Objective:** Verify core collector functionality.

Tests cover:

- First ballot submission.
- Identical submission retry.
- Different second ballot rejection.
- Unregistered voter rejection.
- Submission after election closure.
- Retry after election closure.
- Voter-state updates.
- Duplicate prevention.

**Result:** 10/10 tests passed.

### Experiment 2 — Concurrent Submissions

**Objective:** Investigate simultaneous ballot submissions using independent SQLite connections.

Scenarios:

- Concurrent identical submissions.
- Concurrent different submissions.

**Result:** Both experiments passed in the local threaded test environment.

### Experiment 3 — Process-Restart Persistence

**Objective:** Verify that ballot data survives separate Python script executions.

The recovery experiment submits a ballot, exits, and executes the submission again in a separate process.

**Result:** The original receipt is returned and the database retains one ballot.

### Experiment 4 — Acknowledgement-Loss Recovery

**Objective:** Simulate a communication failure after a successful database commit.

Experimental sequence:

1. Submit a ballot.
2. Commit the database transaction.
3. Deliberately discard the acknowledgement.
4. Retry the identical submission.
5. Verify the returned receipt and database record count.

**Result:**

- Original submission committed.
- Acknowledgement loss simulated.
- Retry returned the original receipt.
- Exactly one ballot remained stored.

### Experiment 5 — Transaction Rollback

**Objective:** Verify atomicity when a database operation fails during ballot processing.

A SQLite trigger deliberately causes the voter-status update to fail.

Expected behavior:

- Ballot insertion is rolled back.
- Voter status remains unchanged.
- No partial ballot state is persisted.
- A subsequent retry succeeds after removing the injected failure.

**Result:** All assertions passed.

### Experiment 6 — Concurrent Election Closure

**Objective:** Investigate simultaneous ballot submission and election closure.

The experiment runs the submission and closure operations using separate threads.

Observed result:

- Ballot submission committed first.
- Election closure completed afterward.
- Previously accepted ballot remained stored.
- Final election status was `CLOSED`.

**Result:** The observed execution completed successfully.

### Experiment 7 — Deterministic Closure Ordering

**Objective:** Verify both possible sequential operation orders.

| Scenario | Expected outcome | Result |
|---|---|---|
| Submission before closure | Ballot accepted and retained | Passed |
| Closure before submission | New ballot rejected | Passed |

Both scenarios produced the expected database state.

### Acknowledgement-loss recovery

```mermaid
sequenceDiagram
    autonumber
    participant P as Participant
    participant C as Collector
    participant DB as SQLite

    P->>C: Submit ballot B1
    C->>DB: Insert ballot B1
    C->>DB: Update voter state
    C->>DB: COMMIT

    DB-->>C: Commit successful
    C--xP: Acceptance acknowledgement lost

    Note over P: Participant cannot confirm acceptance

    P->>C: Retry identical ballot B1
    C->>DB: Check existing submission
    DB-->>C: Existing ballot B1

    C-->>P: Return original acceptance receipt

    Note over DB: Exactly one ballot remains stored
```

### Transaction rollback

```mermaid
sequenceDiagram
    autonumber
    participant C as Collector
    participant DB as SQLite

    C->>DB: BEGIN IMMEDIATE
    C->>DB: INSERT ballot
    DB-->>C: Insert successful

    C->>DB: UPDATE voter has_voted = 1
    DB-->>C: Injected database error

    C->>DB: ROLLBACK

    Note over DB: Ballot insertion is undone
    Note over DB: Voter state remains unchanged

    C->>DB: Remove injected failure

    C->>DB: Retry submission
    DB-->>C: Both updates succeed
    C->>DB: COMMIT

    Note over DB: One ballot stored
    Note over DB: Voter marked as voted
```

### Election lifecycle state machine

```mermaid
stateDiagram-v2
    [*] --> OPEN: start_election()

    OPEN --> OPEN: Accept valid ballot
    OPEN --> OPEN: Reject duplicate or invalid submission

    OPEN --> CLOSED: close_election()

    CLOSED --> CLOSED: Reject new ballot submissions

    CLOSED --> [*]: Election lifecycle completed
```

### Experiment summary

| Experiment | Result |
|---|---|
| Unit tests | 10/10 passed |
| Concurrent submissions | Passed |
| Process-restart persistence | Verified |
| Acknowledgement-loss recovery | Passed |
| Transaction rollback | Passed |
| Concurrent closure experiment | Passed |
| Submission-before-closure | Passed |
| Closure-before-submission | Passed |

These results represent local prototype experiments. They are not evidence of production-grade distributed reliability.

## 8. Repository Structure

```text
kast-collector-research/
│
├── collector.py
│
├── test_collector.py
│
├── recovery_test.py
├── ack_loss_test.py
├── rollback_test.py
│
├── closure_race_test.py
├── closure_order_test.py
│
├── archive/
│   └── collector_early_version.py
│
├── README.md
├── .gitignore
│
└── collector.db       # Local database, excluded from Git
```

### File responsibilities

| File | Purpose |
|---|---|
| `collector.py` | Main collector implementation |
| `test_collector.py` | Unit and concurrency tests |
| `recovery_test.py` | Process-restart persistence experiment |
| `ack_loss_test.py` | Acknowledgement-loss experiment |
| `rollback_test.py` | Transaction rollback experiment |
| `closure_race_test.py` | Concurrent closure experiment |
| `closure_order_test.py` | Deterministic closure-order tests |
| `archive/` | Earlier implementation retained for reference |

## 9. Getting Started

### Prerequisites

- Ubuntu or another Linux distribution.
- Python 3.9 or later.
- Git.

### Clone the repository

```bash
git clone https://github.com/red-coder-27/kast-collector-research.git

cd kast-collector-research
```

### Create a virtual environment

```bash
python3 -m venv .venv

source .venv/bin/activate
```

### Run the unit tests

```bash
python3 -m unittest -v test_collector.py
```

### Run reliability experiments

```bash
python3 recovery_test.py

python3 ack_loss_test.py

python3 rollback_test.py

python3 closure_race_test.py

python3 closure_order_test.py
```

The recovery experiment uses the local `collector.db`. Other reliability experiments use temporary databases.

## 10. Security and Engineering Limitations

This prototype focuses on ballot collection and database behavior. It does not implement a complete secure electronic voting system.

Current limitations include:

- No ElectionGuard encryption or cryptographic proof verification.
- No production-grade voter authentication.
- No production-grade eligibility verification.
- Voter identity is stored alongside ballot records.
- No cryptographic anonymity or unlinkability.
- No distributed collector failover.
- No replicated or multi-host database.
- No XMPP transport implementation.
- No authenticated message-delivery protocol.
- No formal verification or security audit.

SQLite transaction behavior and local concurrency tests cannot establish correctness under arbitrary network partitions, multiple independent collector machines, or malicious participants.

These limitations are deliberate research boundaries for the current development stage.

## 11. Development Roadmap

```mermaid
flowchart TD
    A["Phase 1: Persistent Ballot Collection"]
    B["Phase 2: XMPP Transport Integration"]
    C["Phase 3: ElectionGuard Integration Research"]
    D["Phase 4: Security and Reliability Evaluation"]

    A --> B
    B --> C
    C --> D

    A1["SQLite persistence"]
    A2["Idempotency"]
    A3["Transaction rollback"]
    A4["Election lifecycle"]

    B1["Slixmpp clients"]
    B2["MUC investigation"]
    B3["Ballot message handling"]
    B4["Reconnect handling"]

    C1["Ballot encryption"]
    C2["Cast / spoil workflow"]
    C3["Ballot validation"]
    C4["Guardian workflow"]

    D1["Privacy"]
    D2["Authentication"]
    D3["Recovery"]
    D4["Failure testing"]

    A --- A1
    A --- A2
    A --- A3
    A --- A4

    B --- B1
    B --- B2
    B --- B3
    B --- B4

    C --- C1
    C --- C2
    C --- C3
    C --- C4

    D --- D1
    D --- D2
    D --- D3
    D --- D4
```

### Phase 1 — Persistent Ballot Collection

- [x] Election lifecycle management.
- [x] Voter registration.
- [x] Persistent ballot storage.
- [x] Duplicate submission prevention.
- [x] Idempotent retry handling.
- [x] Transaction rollback testing.
- [x] Process-restart persistence testing.
- [x] Election closure ordering experiments.

### Phase 2 — XMPP Transport Integration

- [ ] Study Slixmpp architecture.
- [ ] Build participant and collector XMPP clients.
- [ ] Understand XMPP JIDs and message routing.
- [ ] Explore Multi-User Chat ballot transport.
- [ ] Receive encrypted ballot payloads through XMPP.
- [ ] Connect XMPP message handling to SQLite storage.
- [ ] Investigate duplicate delivery and reconnect behavior.
- [ ] Evaluate offline message delivery limitations.

### Phase 3 — ElectionGuard Integration Research

- [ ] Study ElectionGuard ballot structures.
- [ ] Understand plaintext and ciphertext ballot representations.
- [ ] Investigate ballot encryption and validation.
- [ ] Study cast and spoiled ballot workflows.
- [ ] Explore ballot-box integration.
- [ ] Investigate guardian key ceremonies and threshold decryption.
- [ ] Evaluate implementation and packaging options for KAST.

### Phase 4 — Security and Reliability

- [ ] Investigate voter eligibility and identity separation.
- [ ] Design privacy-preserving ballot storage.
- [ ] Evaluate authenticated collector communication.
- [ ] Study collector restart and recovery.
- [ ] Investigate persistent election-state integrity.
- [ ] Test failure scenarios around message delivery and database commits.
- [ ] Review architecture with project maintainers.

## 12. Research Questions

The project investigates several open engineering questions:

1. How should a host-operated collector handle participant reconnections?
2. Should encrypted ballot payloads be transported through XMPP MUC or addressed messages?
3. How should the collector distinguish legitimate retries from altered duplicate submissions?
4. What should happen if the host collector disconnects during an election?
5. How can offline message delivery be distinguished from durable election-state storage?
6. How should voter eligibility be established independently of ballot encryption?
7. How can ballot privacy be maintained while enforcing one accepted ballot per eligible participant?
8. How should ElectionGuard cryptographic operations fit into a client-side voting architecture?

These questions require further investigation and maintainer discussion.

## 13. Project Scope and Disclaimer

This repository is an independent engineering research prototype.

It explores selected reliability and storage concerns relevant to distributed ballot collection and potential KAST architecture discussions.

It is:

- Not an official KDE project component.
- Not an official KAST implementation.
- Not production election software.
- Not a complete ElectionGuard implementation.
- Not intended for conducting real elections.

Architecture decisions and future integration work remain subject to technical investigation and maintainer guidance.

---

<p align="center">
  <strong>Reliable Ballot Collection · Transaction Integrity · Fault Recovery · Distributed Voting Research</strong>
</p>

<p align="center">
  <a href="https://github.com/red-coder-27/kast-collector-research">View Repository</a>
</p>
