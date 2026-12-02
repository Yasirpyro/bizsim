# Decisions

- Use FastAPI to define the HTTP routes and publish OpenAPI. Use Pydantic to validate the request, response, and stream models.
- Use openapi-typescript to generate the frontend types from OpenAPI. This gives the Python and TypeScript code one contract.
- Use Ruff for lint and format checks and mypy for static type checks. Use Python unittest for contract checks.
- Use setuptools to install the Python package and its dependencies into a development environment.
- Use integer PKR and basis points in the API. Store the run seed as an unsigned 32-bit integer so browsers can pass it without precision loss.
- Include the expected day in advance requests. This gives the server a way to reject stale requests without advancing the run twice.
- Use Uvicorn to serve FastAPI locally. Use Hypothesis to exercise the product finance invariants across many seeds.
- Keep Phase 1 runs in process memory. Each successful day appends a snapshot and ledger records. This supports a local demo while Supabase setup is pending.
- Use Next.js, React, Tailwind, Three.js, and React Three Fiber for the workspace. Use Lucide for control icons. Use ESLint to check the frontend and Playwright Core to verify the preview in an installed browser.
- Use GSAP and Lenis for the onboarding reveal and scroll motion. Disable the effects when reduced motion is enabled.
- Self-host Manrope and Instrument Serif through Fontsource. Manrope supplies the workspace and wordmark. Instrument Serif Italic gives the hero an editorial accent.
- Use the Google GenAI SDK for the World and Coach tools and structured proposals. Validate results before they affect demand or appear as cited advice.
- Self-host Noto Sans Arabic for Urdu controls. Use browser printing to export the report with the same content as its on-screen view.
