Create a complete `README.md`.

Your README must include:

- project overview,
- setup instructions,
- commands to run the agent,
- commands to run evaluations,
- commands to generate reports,
- architecture overview,
- versioned components,
- guardrail design,
- sandbox design,
- HITL workflow,
- logging and tracing design,
- known limitations,
- recommendations for production hardening.

The README should be detailed enough that another engineer can understand and run your project.

It should also explain what production hardening would still be needed before deploying the system in a real environment, such as:

- stronger authentication and authorization,
- external secrets management,
- production-grade observability,
- persistent state storage,
- more robust sandboxing,
- stronger data access controls,
- CI/CD quality gates,
- deployment packaging,
- more extensive evaluation coverage.

The final README should cover architecture, operational decisions, limitations, and production hardening recommendations, which are required by the project rubric.

## Prototype Review

The notebook demonstrates the intended SalesOps workflow, but it is not a reproducible or controlled agentic application:

- The agent is created in the notebook with `create_agent`, a hardcoded model name, System prompt, and a fixed tool list. The prompt and tool implementations are not versioned outside the notebook.
- Data is loaded directly from JSON files in `data/` at notebook startup. There is no repository abstract, data validation, access policy, or audit trail around CRM reads.
- The prototype exposes lookup tools for accounts, contacts, opportunities, activities, support tickets, product usage, and pipeline summaries. It also exposes unrestricted HR and financial tools that can return all loaded internal data.
- There is no input or output guardrails for sentisitive questions or data or output. The HR and financial tools can be invoked based on the model's tool selection, and their returned data could be repeated in a response.
- Email drafting reads CRM context and selects a primary or fallback contact, but does not verify purpose, recipient authorization, or content. `send_email` appends a message marked `sent` to `email_outbox.json` without human approval, confirmation, delivery integration, or robust error handling.
- The notebook has no evaluation suite, regression report, structured logs, local traces, monitoring report, persistent state, or reproducible CLI entry point. It also does not provide sandboxed code execution.
- The current agent creation is limited to openAI agents and we need to change the proccess to allow other LLM providers into our codebase. 