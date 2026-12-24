# AI connection

AI is optional. EventMarshal uses one connection for every AI feature: an address that
speaks the OpenAI API, an API key when the server needs one, and a model name. The address
can be a model on the same computer or network, a gateway, or a provider. Set it in
**Admin › AI** or in the server environment. Without it everything else works, with fixed
templates in place of AI text.

## In Admin

1. Open **Admin › AI**. The **Start here** list on Admin › Today links to it.
2. Enter the address, or press one of the shortcuts (Ollama, LM Studio, MLX server, OpenAI,
   OpenRouter). An address without a path gets `/v1`.
3. Enter the API key. Most local servers need none.
4. Press **Find models** and choose one, or type its name.
5. Choose which features may use AI and press **Save and test**. The model is asked for one
   word, so you know the address, key and model work together.

The connection is saved with the Live data. It is kept through Go Live and a judging reset,
and is used in Rehearsal too.

## In the environment

| Setting | Meaning |
| --- | --- |
| `EVENTMARSHAL_AI_BASE_URL` | The address, for example `http://localhost:11434/v1` or `https://api.openai.com/v1`. |
| `EVENTMARSHAL_AI_MODEL` | The model name, as the server lists it. |
| `EVENTMARSHAL_AI_API_KEY` | The key, if one is needed: a file in `EVENTMARSHAL_SECRETS_DIR` (preferred) or a variable. |
| `EVENTMARSHAL_AI_SOCKET` | Optional Unix socket of a relay that forwards the requests. |
| `EVENTMARSHAL_ENGAGEMENT_AI_ENABLED`, `EVENTMARSHAL_DESIGN_AI_ENABLED`, `EVENTMARSHAL_ASSISTANT_ENABLED` | `1` or `0` fixes question drafts, the screen designer or the Event Assistant on or off. Unset, the switch in Admin decides. |
| `EVENTMARSHAL_GATEWAY_ENABLED` | `0` turns AI off for the whole server. |

When the address is set here, it wins over the one saved in Admin, and Admin shows it
without letting anyone change it. If a required setting is missing or unusable, AI stays off
and Admin says why. `TM_LLM_GATEWAY_URL` and `TM_LLM_GATEWAY_KEY` still work as the address
and key. With those, a relay socket or `EVENTMARSHAL_GATEWAY_ENABLED=1`, the model defaults to
`tier/mid`, as before.

## Addresses

- The EventMarshal server makes the request, not the browser. `localhost` means the computer
  EventMarshal runs on. In a container, use `http://host.docker.internal:<port>/v1` for a
  model on the host (on Linux, add `host.docker.internal:host-gateway` to `extra_hosts`).
- Plain `http://` works only for this computer and private networks. A server on the internet
  needs `https://` with a valid certificate.
- Cloud metadata addresses are refused, redirects are not followed, and proxy settings in the
  environment are not used.
- On Vercel, use a gateway or provider. The Event Assistant stays off there, because its
  answers are prepared in the background. The public demo never has an AI connection.

## What AI is used for

| Feature | Sent to the AI server |
| --- | --- |
| Judge feedback, note tidying, room debrief | The rubric items, the case, the judge's notes; for the debrief only totals |
| Question drafts | The text or transcript the organizer pasted, after they agree |
| Room screen designer | The request, event name, type, venue, agenda titles and logo colours |
| Event Assistant | The question, event settings, agenda, rules, judge names and summary counts; no participant names or passwords |

Each runs only when someone asks for it. Results are drafts: a judge edits feedback, an
organizer reviews questions and designs, and every change the assistant suggests waits for a
confirmation in the app.

The Event Assistant sends about 10,000 tokens per question, so its model needs a context
window of at least 16,000 tokens. Small local models can handle feedback and notes but often
suggest wrong changes, so switch the assistant off for them. Some local servers start with a
shorter window than the model allows; raise it in their settings.

## The key

A key saved in Admin is encrypted with a key made from `EVENTMARSHAL_SESSION_SECRET` and tied
to its address. Changing the address means entering the key again, so a saved key cannot be
sent somewhere else. No page, log or event backup contains it. If the session secret
changes, enter the key again.
