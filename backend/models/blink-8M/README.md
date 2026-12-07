# blink-8M

Vendored, unmodified model assets for expanded theme search. Stored directly in Git,
not Git LFS, so a normal clone and Docker build require no model download.

- Source: [minishlab/blink-8M](https://huggingface.co/minishlab/blink-8M).
- Pinned revision: `54c84674b9493639220a4762db2ce261a61daa4d`.
- Authors: [Minish](https://minish.ai), Stephan Tulkens and Thomas van Dongen.
- Format: 30,000 × 256 float32 token embeddings with mean pooling and normalised output.
- Licence: the [pinned model card](https://huggingface.co/minishlab/blink-8M/blob/54c84674b9493639220a4762db2ce261a61daa4d/README.md)
  declares `license: mit`. That revision contains no separate licence file.
  [`LICENSE`](LICENSE) preserves the MIT notice from the linked
  [Model2Vec project](https://github.com/MinishLab/model2vec/blob/439527a6dfdb33b618cff6e45f23adde485874bd/LICENSE).

## SHA-256 checksums

```text
daa72b103b89a3fe0a5620710f518b5723347301a0142eef7b0413600382fa9a  config.json
e10d60e7e4b2cbaafaf3282f1eec108b597047f8013088f77178aa2ef0055866  model.safetensors
37cd76732f3877bd1863b9dbc209984ebd70f8361e4e322f8d06426848e0ced1  tokenizer.json
```

When replacing the model, update the pinned revision and checksums here and check
search relevance before reusing the current similarity threshold.
