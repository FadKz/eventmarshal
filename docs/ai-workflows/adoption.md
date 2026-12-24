# Engagement question drafting

Status: experimental. It needs the Engagement Hub flag and an AI connection
([AI-CONNECTION.md](../AI-CONNECTION.md)), and has its own switch. The development tests
use a synthetic provider only.

- **Workflow:** an Organizer supplies text and explicitly agrees to send it to
  the configured gateway. The gateway returns suggested single, multiple-choice
  or true-or-false questions, either found in a transcript or newly written, with source excerpts. An Organizer reviews and optionally copies the
  suggestions into an unsaved activity draft. Saving and publication are
  separate authorized actions.
- **Model interface:** one call through the shared AI connection. No model can
  invoke tools or execute event commands.
- **Framework:** a single bounded call and deterministic validation need no
  graph or checkpoint; no workflow starter is copied. There is no autonomous
  agent or model-selected tool.
- **Boundaries:** server-side Organizer authorization, current workspace and
  profile context are checked, including after the model returns. Input is at
  most 40,000 characters; output is at most 20 questions and 7,600 model
  tokens. The call has a 90-second timeout, zero automatic retries and shares
  the existing process concurrency limit. The gateway must enforce its own
  consumer budget and rate limits across instances.
- **Data and validation:** only the text supplied for this operation is sent;
  credentials are never included. Model output is untrusted, schema-validated,
  and every evidence excerpt must match the supplied source apart from spacing and letter
  case; suggestions that fail are dropped and counted. Matching
  excerpts are not proof that a proposed answer is correct; human review is
  mandatory. The draft and evidence stay private to authorized event staff.
- **Recovery and qualification:** there is no model-side publication or write
  to replay. An interrupted generation can be repeated deliberately. Before
  activation, qualify the named gateway consumer, route, key, locality, budget,
  latency, errors, injection resistance and content handling with synthetic
  examples; complete independent security review and the product release gates.

The general event product continues to work when the gateway is unavailable.
