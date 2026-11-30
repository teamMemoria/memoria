"""Recognizers for the ABCD dataset's transcripts.

These modules are the only place that knows how ABCD agents and customers word
requests, replies and actions. They turn a transcript into evidence for the
general rules in ``backend.entities``. Scoring another dataset
means writing another package like this one, not changing the entities.
"""
