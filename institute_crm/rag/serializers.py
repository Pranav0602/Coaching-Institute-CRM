from rest_framework import serializers
from rag.models import KnowledgeDocument, DocumentChunk, IngestionJob, RagQueryAudit


class KnowledgeDocumentSerializer(serializers.ModelSerializer):
    chunks_count = serializers.IntegerField(source='chunks.count', read_only=True)
    metadata_json = serializers.JSONField(required=False, default=dict)

    class Meta:
        model = KnowledgeDocument
        fields = [
            'id', 'title', 'category', 'content', 'source_url', 
            'branch', 'target_role', 'is_published', 'version', 
            'metadata_json', 'chunks_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class RagQueryInputSerializer(serializers.Serializer):
    query = serializers.CharField(max_length=1000, required=True)
    session_id = serializers.CharField(max_length=128, required=False, allow_blank=True)


class RagQueryAuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = RagQueryAudit
        fields = [
            'id', 'prompt', 'response_text', 'confidence_score', 
            'response_time_ms', 'user_feedback_rating', 'created_at'
        ]


class IngestionJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = IngestionJob
        fields = '__all__'


class RagCitationSerializer(serializers.Serializer):
    chunk_id = serializers.CharField()
    title = serializers.CharField()
    category = serializers.CharField()
    excerpt = serializers.CharField()
    score = serializers.FloatField()


class RagQueryResponseSerializer(serializers.Serializer):
    query = serializers.CharField()
    answer = serializers.CharField()
    confidence = serializers.FloatField()
    response_time_ms = serializers.IntegerField()
    citations = RagCitationSerializer(many=True)
    suggested_questions = serializers.ListField(child=serializers.CharField())


class RagStatsResponseSerializer(serializers.Serializer):
    documents_count = serializers.IntegerField()
    chunks_count = serializers.IntegerField()
    queries_served = serializers.IntegerField()
    status = serializers.CharField()


class DocumentTextExtractionRequestSerializer(serializers.Serializer):
    file = serializers.FileField()


class DocumentTextExtractionResponseSerializer(serializers.Serializer):
    file_name = serializers.CharField(allow_null=True)
    text = serializers.CharField()
    file_url = serializers.CharField(allow_null=True)
