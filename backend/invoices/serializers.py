from rest_framework import serializers

class InvoiceExtractionSerializer(serializers.Serializer):
    invoice_date = serializers.CharField(allow_null=True, allow_blank=True)
    invoice_number = serializers.CharField(allow_null=True, allow_blank=True)
    amount = serializers.CharField(allow_null=True, allow_blank=True)
    due_date = serializers.CharField(allow_null=True, allow_blank=True)
    raw_text = serializers.CharField()
    model = serializers.CharField()

class InvoiceListItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    filename = serializers.CharField()
    created_at = serializers.DateTimeField()
    user = serializers.CharField(allow_null=True)
    invoice_date = serializers.CharField(allow_null=True, allow_blank=True)
    invoice_number = serializers.CharField(allow_null=True, allow_blank=True)
    amount = serializers.CharField(allow_null=True, allow_blank=True)
    due_date = serializers.CharField(allow_null=True, allow_blank=True)
