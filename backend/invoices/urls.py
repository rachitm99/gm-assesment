from django.urls import path
from .views import InvoiceUploadView, InvoiceListView, InvoiceDetailView, RegisterView

urlpatterns = [
    path('invoices/', InvoiceListView.as_view(), name='invoice-list'),
    path('invoices/upload/', InvoiceUploadView.as_view(), name='invoice-upload'),
    path('invoices/<str:invoice_id>/', InvoiceDetailView.as_view(), name='invoice-detail'),
    path('auth/register/', RegisterView.as_view(), name='register'),
]
