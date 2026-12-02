import pytest
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.core.constants import RateLimitScope, RatePeriod
from apps.core.ratelimit import rate_limit


class PingView(APIView):
    permission_classes = [AllowAny]
    
    @rate_limit(scope=RateLimitScope.IP, limit=2, per=RatePeriod.MINUTE)
    def get(self, request):
        return Response({'ok': True})
    
    
def test_third_request_is_limited():
    factory = APIRequestFactory()
    view = PingView.as_view()
    codes = [view(factory.get('/ping/')).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    

def test_limited_response_has_retry_after():
    factory = APIRequestFactory()
    view = PingView.as_view()
    for _ in range(2):
        view(factory.get('/ping/'))
    response = view(factory.get('/ping/'))
    assert response['Retry-After']
    
    