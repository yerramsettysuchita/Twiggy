"""Twiggy commerce service layer.

Pure functions over a database session: no HTTP, no MCP, no LLM. REST, the MCP server
and Genie all call these functions, so every guardrail lives here exactly once.
"""
