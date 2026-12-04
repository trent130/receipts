Produce a concise Technical Design Document (TDD) for one engineering decision in the Daftari project.

## Task

Draft a decision-ready TDD for adding a PostgreSQL-backed LedgerRepository to Daftari. The adapter is meant to support a future service deployment.

The document has to separate three things:

- Repository facts: requirements, constraints, interfaces, and decisions the sources support explicitly.
- Proposed decisions: recommendations that follow from those facts.
- Open questions: decisions the available evidence cannot settle.

Do not invent deployment, authentication, multi-tenancy, migration, or operational requirements that the sources do not establish.

## Sources
Use only the following materials:

- README.md
- architecture.md
- crates/daftari-persistence/src/lib.rs
- crates/daftari-sqlite/src/lib.rs
Out of scope explicitly:
- reports.md
- Report generation features

Prior to writing, analyze each source and note down:
- The file being analyzed.
- The facts extracted from it.
- Does the fact support problem, constraints, design or alternatives?

## Required output
Produce a Markdown TDD with these sections:

1. Title
2. Status: Proposed
3. problem statement
4. Objectives
5. Constraints and known facts
6. Proposed Design
- Important elements/components
- Repository API & role
- Interaction sequence (if sources provide)
- Implementation notes from SQLite to PostgreSQL
7. Alternatives considered
- Describe each one shortly and state reason for not considering it.
8. Trade-offs and risks
9. Open questions
10. Next steps

Length should be less than 800 words. Short paragraphs and bullets should be used. Accuracy and traceability is preferred over completeness. The engineer building the adapter is the target audience.

## Evidence rules

- All meaningful design claims must have an attribution or else should be called a proposal.
- Use phrases like "The sources show..." or "Proposed:..." to ensure that the basis is clear.
- If there is a requirement that you need but does not exist, add it into the Open questions section in the form of a question and corresponding decision.
- Assumptions should never be presented as requirements.
## Quality bar
Accept the document only if it:
- focuses on the specific question of PostgreSQL support in LedgerRepository
- accurately represents the given sources
- clearly distinguishes facts from proposals and uncertainties
- defines relevant objectives and non-objectives
- identifies realistic trade-offs and risks
- asks actual decision-relevant questions
- is clear and professional, with no generic template wording

Reject or revise the document if it:
- makes unsubstantiated assumptions about needs or technology
- considers recommendations to be self-evident truths
- does not account for costs or dangers or unknowns
- makes nebulous claims such as “improve scalability” without specifying how or why
- sounds like a general design document and not one based on Daftari’s architecture
## Work documentation
Post-TDD, provide a brief Work Trail comprising:
- sources analyzed along with salient points derived from each of them
- important decisions made in drafting and the reasons behind them
- statements stated as proposals rather than source-driven facts
- areas of uncertainty and doubt becoming open questions

## Run comparison
This is Run 1 of at least two required runs.
After this run, record:
- the prompt and context used
- the resulting TDD
- strengths and weaknesses of the output
- an intentional change for Run 2, like introducing deployment constraints, specifying tenancy assumptions, providing migration requirements, or refining the repository interface

Then run the revised prompt and compare the outputs on:
- factual accuracy and source credibility
- concreteness of the proposed design
- quality of trade-offs and risks
- relevance of open questions
- overall decision-readiness
