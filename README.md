# Quant Corpus · Portfolio Edition

A focused extraction of the original structure-aware Markdown chunker. Small fictional documents power a lexical retrieval fixture with source, heading and chunk identifiers.

## Architecture

```mermaid
flowchart LR
  A[Fictional Markdown] --> B[Metadata and section parser]
  B --> C[Structure-aware chunker]
  C --> D[Lexical scoring]
  D --> E[Ranked excerpts with provenance]
```

## Run locally

Python 3.10 or newer. From this directory:

```sh
python demo.py "chronological holdout"
python demo.py "document identity" --limit 2
```

## Tests

```sh
python -m unittest -v
```

## Scope

No original corpus, downloaders, conversion jobs, embeddings or graph stores are included. The demo tests lexical retrieval only. Exceptional math blocks can split to enforce the hard size limit.
