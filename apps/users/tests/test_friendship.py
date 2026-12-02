from apps.users.models import Friendship


def test_cannot_friend_yourself(api_client, user):
    api_client.force_authenticate(user)
    response = api_client.post('/api/friendships/', {'to_user': user.pk})
    assert response.status_code == 400
    
    
def test_only_receiver_can_accept(api_client, user, other_user):
    friendship = Friendship.objects.create(from_user=user, to_user=other_user)
    api_client.force_authenticate(user) # otpravitel
    assert api_client.patch(f'/api/friendships/{friendship.pk}/', {'status': 'accepted'}).status_code == 403
    api_client.force_authenticate(other_user) # polushatel
    assert api_client.patch(f'/api/friendships/{friendship.pk}/', {'status': 'accepted'}).status_code == 200
    
    
def test_stranger_cannot_see_friendship(api_client, user, other_user, django_user_model):
    stranger = django_user_model.objects.create_user(username='Margosh', email='margosh@movienight.com', password='margosh2006')
    friendship = Friendship.objects.create(from_user=user, to_user=other_user)
    api_client.force_authenticate(stranger)
    assert api_client.get(f'/api/friendships/{friendship.pk}/').status_code == 404
    
    