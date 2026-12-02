from rest_framework import serializers

from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.language import set_user_language
from apps.users.models import Friendship, User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])

    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'email',
            'password',
            'preferred_language',
        )

    def create(self, validated_data: dict) -> User:
        return User.objects.create_user(**validated_data)


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'email',
            'avatar',
            'letterboxd_username',
            'preferred_language',
            'is_email_verified',
        )
        read_only_fields = (
            'id',
            'email',
            'is_email_verified',
        )

    def update(self, instance: User, validated_data: dict) -> User:
        language_changed = 'preferred_language' in validated_data
        instance = super().update(instance, validated_data)
        if language_changed:  # БД уже обновлена, обновляем Redis
            set_user_language(instance.pk, instance.preferred_language)
        return instance


class PublicUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'avatar',
            'letterboxd_username',
        )


class FriendshipSerializer(serializers.ModelSerializer):
    class Meta:
        model = Friendship
        fields = (
            'id',
            'from_user',
            'to_user',
            'status',
            'created_at',
        )
        read_only_fields = (
            'id',
            'from_user',
            'created_at',
        )

    def validate(self, attrs: dict) -> dict:
        request = self.context['request']
        if self.instance is None:  # создание заявки
            attrs.pop('status', None)
            to_user = attrs['to_user']
            if to_user == request.user:
                raise serializers.ValidationError(_('You cannot add yourself as a friend.'))
            exists = Friendship.objects.filter(
                Q(from_user=request.user, to_user=to_user)
                | Q(from_user=to_user, to_user=request.user)
            ).exists()
            if exists:
                raise serializers.ValidationError(_('A friend request already exists.'))
            return attrs
        attrs.pop('to_user', None)  # при обновлении меняется только статус
        allowed = {Friendship.STATUS_ACCEPTED, Friendship.STATUS_REJECTED}
        if attrs.get('status') not in allowed:
            raise serializers.ValidationError(_('Status can only be accepted or rejected.'))
        return attrs


class OtpCodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=10)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()