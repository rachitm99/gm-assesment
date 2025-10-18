from datetime import datetime
from uuid import uuid4

from django.conf import settings
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework import status

from pymongo import MongoClient

from .serializers import InvoiceExtractionSerializer, InvoiceListItemSerializer
from .services import pdf_or_image_to_text, extract_fields_with_llm


class MongoService:
    def __init__(self):
        self.client = MongoClient(settings.MONGO_URI)
        self.db = self.client[settings.MONGO_DB]
        self.col = self.db['invoices']

    def insert(self, doc):
        r = self.col.insert_one(doc)
        return str(r.inserted_id)

    def list_for_user(self, user_id):
        cur = self.col.find({"user": user_id}).sort("created_at", -1)
        return [self._sanitize(x) for x in cur]

    def get(self, _id, user_id):
        from bson import ObjectId
        x = self.col.find_one({"_id": ObjectId(_id), "user": user_id})
        return self._sanitize(x) if x else None

    def _sanitize(self, x):
        if not x:
            return None
        x['id'] = str(x.pop('_id'))
        return x


def get_mongo():
    return MongoService()


class InvoiceUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        try:
            f = request.FILES.get('file')
            if not f:
                return Response({"detail": "No file"}, status=status.HTTP_400_BAD_REQUEST)
            content = f.read()
            text, mime = pdf_or_image_to_text(content, f.name)

            # LLM-only extract
            llm_res, model_used = extract_fields_with_llm(text)

            doc = {
                'filename': f.name,
                'raw_text': text,
                'model': model_used,
                'invoice_date': llm_res.get('invoice_date'),
                'invoice_number': llm_res.get('invoice_number'),
                'amount': llm_res.get('amount'),
                'due_date': llm_res.get('due_date'),
                'created_at': timezone.now().isoformat(),
                'user': str(request.user.id),
            }
            mongo = get_mongo()
            _id = mongo.insert(doc)
            resp = {
                'id': _id,
                'filename': doc['filename'],
                'invoice_date': doc['invoice_date'],
                'invoice_number': doc['invoice_number'],
                'amount': doc['amount'],
                'due_date': doc['due_date'],
                'model': doc['model'],
                'created_at': doc['created_at'],
            }
            return Response(resp, status=status.HTTP_201_CREATED)
        except Exception as e:
            # Return error message to client for visibility (still logged by Django)
            return Response({"detail": f"Upload failed: {e.__class__.__name__}: {e}"}, status=500)


class InvoiceListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        mongo = get_mongo()
        data = mongo.list_for_user(str(request.user.id))
        return Response(data)


class InvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, invoice_id: str):
        mongo = get_mongo()
        doc = mongo.get(invoice_id, str(request.user.id))
        if not doc:
            return Response({"detail": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(doc)


from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


class RegisterView(APIView):
    permission_classes = []

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')
        if not username or not password:
            return Response({"detail": "username and password required"}, status=400)
        if User.objects.filter(username=username).exists():
            return Response({"detail": "username already exists"}, status=400)
        if not settings.DEBUG:
            try:
                validate_password(password)
            except ValidationError as e:
                return Response({"detail": e.messages}, status=400)
        user = User.objects.create_user(username=username, password=password)
        return Response({"id": user.id, "username": user.username}, status=201)
