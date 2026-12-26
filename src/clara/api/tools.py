"""The words of each tool, for the tool lines a client draws."""

from __future__ import annotations

from fastapi import APIRouter, Request

from .common import services

router = APIRouter(prefix="/v1/tools", tags=["tools"])


@router.get("")
def tools(request: Request) -> dict:
    """Every tool the server can have, set up or not (a stored call keeps its words): its Discord label and web note."""
    every = services(request).catalogue
    return {"tools": {name: {"label": tool.label, "note": tool.note} for name, tool in every.items()}}
