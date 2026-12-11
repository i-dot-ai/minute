from fastapi import APIRouter

from .audit import org_audit_router
from .crud import crud_router
from .members import members_router

orgs_router = APIRouter()
orgs_router.include_router(crud_router)
orgs_router.include_router(members_router)
orgs_router.include_router(org_audit_router)
