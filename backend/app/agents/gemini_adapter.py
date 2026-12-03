"""Gemini free-tier adapter using the official google-genai SDK.

Status: NOT IMPLEMENTED — owner: Soultane, ticket AI-01/AI-02.

Free tier only — never enable billing. Model id comes from GEMINI_MODEL after the
AI-01 spike verifies availability, structured output and function calling.
Instantiated only when Settings.llm_enabled is True.
"""
