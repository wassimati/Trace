"""Allowlisted domain tools exposed to the Strategist.

Status: NOT IMPLEMENTED — owner: Soultane, ticket AI-04.

get_impact_summary, list_vehicle_options, find_alternative_legs, simulate_plan.
Each wraps EnginePort, validates arguments with Pydantic and returns compact typed
results. No arbitrary code execution, no direct world mutation.
"""
