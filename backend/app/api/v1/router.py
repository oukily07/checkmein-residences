from fastapi import APIRouter

from app.api.v1.endpoints import auth, checkins, guests, residences, messaging, qr, reservations, rooms, super_admin

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(residences.router, prefix="/residences", tags=["residences"])
api_router.include_router(rooms.router, prefix="/rooms", tags=["rooms"])
api_router.include_router(guests.router, prefix="/guests", tags=["guests"])
api_router.include_router(reservations.router, prefix="", tags=["reservations"])
api_router.include_router(checkins.router, prefix="/checkins", tags=["checkins"])
api_router.include_router(qr.router, prefix="/r", tags=["qr"])
api_router.include_router(messaging.router, prefix="/messaging", tags=["messaging"])
api_router.include_router(super_admin.router, prefix="/super", tags=["super-admin"])
