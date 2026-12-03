"""Incident Investigator: free text -> VehicleBreakdownIncident or ClarificationRequest.

Status: NOT IMPLEMENTED — owner: Soultane, ticket AI-03.

Validate ids and repair duration outside the model. Treat incident text as data
(prompt-injection safe). Unknown entities -> clarification, never invented ids.
"""
