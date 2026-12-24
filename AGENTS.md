# EventMarshal source

Work in an isolated branch and use disposable event data. Preserve server-side
role authorization, Live/Rehearsal isolation, session invalidation and database
schema guards. Never commit real databases, credentials, logs, screenshots,
participant data or deployment-specific endpoints. The one exception is the
website's product screenshots in `website/screens/`: they may be committed only
as WebP files produced by `tools/website-screens.cjs`, which runs a throwaway
local event with made-up names. Regenerate them with that script; never
replace them with captures from a real event or deployment.

Run the Python unit suite, `npm run lint` and `npm test`. Authentication,
authorization and migration changes require an independent review. Optional AI,
mail, push and agent integrations must remain environment-driven and fail closed.
