---
name: mcp-builder
description: Guide for creating high-quality MCP (Model Context Protocol) servers that enable LLMs to interact with external services through well-designed tools. Use when building MCP servers to integrate external APIs or services, whether in Python (FastMCP) or Node/TypeScript (MCP SDK).
---
# Build an MCP server

See [LICENSE.txt](LICENSE.txt). Design tools around real tasks an agent can complete. Review the [MCP specification](https://modelcontextprotocol.io/sitemap.xml), relevant protocol and transport pages, [best practices](reference/mcp_best_practices.md), the current SDK and the service's API, authentication and data model.

Plan common operations first. Prefer composable API coverage when uncertain. Add workflow tools when they save work for the intended client. Use consistent service prefixes and action verbs. Describe when to use each tool, its inputs and what comes back.

Prefer [TypeScript](reference/node_mcp_server.md) with Zod or [Python](reference/python_mcp_server.md) with Pydantic. Use stdio locally and prefer stateless Streamable HTTP with JSON responses remotely. Share authenticated clients, error handling, formatting and pagination. Use async I/O. Constrain fields, describe them and give examples. Support filtering and bounded pages to limit context. Declare outputSchema where possible and return matching structuredContent plus text. Give specific recovery steps on errors. Set readOnlyHint, destructiveHint, idempotentHint and openWorldHint to match each operation.

Review types, consistency and duplication. Run npm run build or python -m py_compile on the server, then exercise it with MCP Inspector.

Follow the [evaluation guide](reference/evaluation.md). Inspect tools and explore data only through independently verified read-only operations. Write ten independent realistic questions requiring multiple calls, each with a stable, exact answer. Verify each answer using those operations. Deliver XML with an evaluation root and qa_pair elements containing question and answer.

Run the evaluator only on a trusted server with restricted test data. Require the operator to specify an available Claude model with `--model` and repeat `--read-only-tool` for each exact name they trust for all inputs. Server annotations alone never authorize calls. The evaluator sends questions, approved tool definitions and results to Anthropic.
