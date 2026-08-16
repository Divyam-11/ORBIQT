"""HTTP helpers shared by routers."""

from __future__ import annotations

from fastapi import HTTPException, Request


def services_from(request: Request):
    return request.app.state.services


def not_found(message: str, code: str = "NOT_FOUND") -> HTTPException:
    return HTTPException(status_code=404, detail={"code": code, "message": message})


def bad_request(message: str, code: str = "BAD_REQUEST") -> HTTPException:
    return HTTPException(status_code=400, detail={"code": code, "message": message})


def service_error(message: str, code: str = "SERVICE_ERROR", status: int = 500) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})

