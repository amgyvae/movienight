from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from apps.users.models import Friendship, User


@admin.register(User)
class CustomUserAdmin(BaseUserAdmin):
    """Admin for the custom User model (the email is the login)."""

    list_display = (
        'email',
        'username',
        'preferred_language',
        'is_email_verified',
        'is_active',
        'is_staff',
        'created_at',
    )
    list_filter = (
        'is_active',
        'is_staff',
        'is_superuser',
        'is_email_verified',
        'preferred_language',
        'created_at',
    )
    search_fields = ('email', 'username', 'letterboxd_username')
    ordering = ('-created_at',)
    readonly_fields = ('created_at', 'updated_at', 'last_login')
    filter_horizontal = ('groups', 'user_permissions')

    fieldsets = (
        (None, {'fields': ('email', 'username', 'password')}),
        (_('Profile'), {'fields': ('avatar', 'letterboxd_username', 'bio', 'preferred_language')}),
        (
            _('Permissions'),
            {
                'fields': (
                    'is_active',
                    'is_email_verified',
                    'is_staff',
                    'is_superuser',
                    'groups',
                    'user_permissions',
                )
            },
        ),
        (_('Dates'), {'fields': ('last_login', 'created_at', 'updated_at')}),
    )
    add_fieldsets = (
        (None, {'classes': ('wide',), 'fields': ('email', 'username', 'password1', 'password2')}),
    )


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    """Admin for friendship requests."""

    list_display = ('from_user', 'to_user', 'status', 'created_at')
    list_filter = ('status',)
    list_select_related = ('from_user', 'to_user')
    raw_id_fields = ('from_user', 'to_user')
    search_fields = ('from_user__username', 'to_user__username')
    readonly_fields = ('created_at', 'updated_at')
