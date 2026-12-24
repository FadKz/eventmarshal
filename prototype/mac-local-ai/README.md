# Local AI prototype for a Mac

Runs EventMarshal's own AI features against a model on the same Mac, using the
synthetic test event. It is an experiment, not part of the product or the
container image.

- `bridge.py` connects EventMarshal's two AI sockets to `mlx_lm.server`.
- `apple_server.py` offers Apple's built-in on-device model through Apple's Python SDK.
- `bench.py` starts the model server, runs two judge feedback requests, one note
  tidy and ten organizer questions, then writes timings, memory and answers.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r agent-requirements.txt mlx-lm==0.32.2
HF_HOME="$PWD/../models" python prototype/mac-local-ai/bench.py \
  --model <mlx-community model id> --out ../results.json --log ../mlx-server.log
```

For Apple's on-device model (macOS 27, Xcode installed and its agreement accepted):

```bash
pip install apple-fm-sdk
python prototype/mac-local-ai/bench.py --backend apple --two-step --out ../apple.json --log ../apple-server.log
```

`--two-step` first lets the model choose a command, then sends only that command's
schema. The full Admin prompt does not fit Apple's 8K context without it. Private
Cloud Compute is not used: it needs an Apple entitlement and a signed app.

Everything stays in the folders above. Delete them to remove the prototype.
