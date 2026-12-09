"""Private API responses with sanitized validation and explicit no-store headers."""
from fastapi import Request
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

class PrivateRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def handler(request):
            try:
                response = await original(request)
            except StarletteHTTPException as error:
                error.headers = {**(error.headers or {}), 'Cache-Control': 'no-store'}
                raise
            except RequestValidationError as error:
                # Passwords, payment references and notes must not be reflected
                # by Pydantic's default input/error-context response.
                safe = [{'type': e.get('type', 'value_error'), 'loc': e.get('loc', ()),
                         'msg': 'Проверьте значение поля'} for e in error.errors()]
                response = await request_validation_exception_handler(request, RequestValidationError(safe))
            response.headers.update({'Cache-Control': 'no-store', 'Pragma': 'no-cache',
                                      'X-Content-Type-Options': 'nosniff'})
            return response
        return handler

