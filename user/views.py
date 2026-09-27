from rest_framework import status
from rest_framework.renderers import JSONRenderer, BrowsableAPIRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from user.models import User

from .serializers import UserSerializer


# Create your views here.
class UserApiView(APIView):
    """
    this api view manage user operations
    get => get current user information
    get type=logout => logout current user
    post => create new user (future)
    put => update user[pk] information
    delete => delete user[pk] information (future)
    """

    serializer_class = UserSerializer
    renderer_classes = [JSONRenderer, BrowsableAPIRenderer]

    def get(self, request, type=None):
        try:
            if type == 'logout':
                return self.logout(request)
            user = request.user
            return Response(
                self.serializer_class(user).data,
                status=status.HTTP_200_OK
            )
        except User.DoesNotExist:
            return Response(
                {"message": "کاربر یافت نشد"},
                status=status.HTTP_404_NOT_FOUND
            )

    def logout(self, request):
        try:
            refresh_token = request.data.get("refresh")
            if not refresh_token:
                return Response(
                    {"message": "refresh token ارسال نشده است"},
                    status=status.HTTP_400_BAD_REQUEST
                )
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response(
                {"message": "با موفقیت از حساب خود خارج شدید"},
                status=status.HTTP_205_RESET_CONTENT
            )
        except Exception as e:
            print("LOGOUT ERROR:", e)
            return Response(
                {"message": "توکن معتبر نیست یا قبلاً بلاک شده"},
                status=status.HTTP_400_BAD_REQUEST
            )

    def post(self, request):
        pass

    def put(self, request):
        pass

    def delete(self, request):
        pass
