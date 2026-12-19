"""Serve the checked-in normative API v1 contract."""
import json
from pathlib import Path
from django.http import JsonResponse
from rest_framework.decorators import api_view

@api_view(['GET'])
def schema(request):
    from .api import check_params
    check_params(request)
    return JsonResponse(json.loads((Path(__file__).parent / 'data/openapi-v1.json').read_text(encoding='utf-8')))
