# Local AI prototype for a Mac

Runs EventMarshal's own AI features against a model on the same Mac, using the
synthetic test event. It is an experiment, not part of the product or the
container image.

- `bridge.py` connects EventMarshal's two AI sockets to `mlx_lm.server`.
- `bench.py` starts the model server, runs two judge feedback requests, one note
  tidy and ten organizer questions, then writes timings, memory and answers.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r agent-requirements.txt mlx-lm==0.32.2
HF_HOME="$PWD/../models" python prototype/mac-local-ai/bench.py \
  --model <mlx-community model id> --out ../results.json --log ../mlx-server.log
```

Everything stays in the folders above. Delete them to remove the prototype.
