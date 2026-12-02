from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.users.models import Friendship, User


class IsOwnerOrAdmin(BasePermission):
    """Object is owning for users and admin user."""
    
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user and request.user.is_authenticated)
    
    def has_object_permission(self, request: Request, view: APIView, obj: User) -> bool:
        return request.user.is_staff or obj == request.user
    

class IsFriendshipReceiver(BasePermission):
    """Only the recipient can accept or decline a request, as long as it has not yet been processed."""
    
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user and request.user.is_authenticated)
    
    def has_object_permission(self, request: Request, view: APIView, obj: Friendship) -> bool:
        return obj.to_user == request.user and obj.status == Friendship.STATUS_PENDING
    
    
class IsEmailVerified(BasePermission):
    message = 'Email is not verified.'
    
    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_email_verified)