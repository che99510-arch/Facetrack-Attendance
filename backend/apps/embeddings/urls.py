from django.urls import path
from .views import (
    BiometricConsentView,
    TrainAllEmbeddingsView, TrainStudentEmbeddingView,
    EmbeddingStatusView, DeleteStudentEmbeddingView,
    BulkEnrollView, BulkEnrollmentJobListView, BulkEnrollmentJobDetailView,
)
from .c7_views import (
    PublicConsentPolicyView, PublicDPAView, ConsentPolicyListView,
    ConsentEvidenceListView, StudentConsentEvidenceView, StudentsNeedingReconsentView,
    AdminErasePreviewView, AdminDeleteStudentDataView, DeletionReceiptListView,
    DeletionReceiptDetailView, DeletionReceiptExportView,
    DPAStatusView, DPAAcknowledgeView, RetentionConfigView,
)

urlpatterns = [
    # Consent management
    path('consent/', ConsentEvidenceListView.as_view(), name='embeddings-consent-list'),
    path('consent/reconsent-needed/', StudentsNeedingReconsentView.as_view(), name='embeddings-reconsent-needed'),
    path('consent/<uuid:student_id>/evidence/', StudentConsentEvidenceView.as_view(), name='embeddings-consent-evidence'),
    path('consent/<uuid:student_id>/', BiometricConsentView.as_view(), name='biometric-consent'),

    # Bulk CSV + photo-ZIP enrollment (Phase C5)
    path('bulk-enroll/', BulkEnrollView.as_view(), name='embeddings-bulk-enroll'),
    path('bulk-enroll/jobs/', BulkEnrollmentJobListView.as_view(), name='embeddings-bulk-jobs'),
    path('bulk-enroll/jobs/<uuid:job_id>/', BulkEnrollmentJobDetailView.as_view(), name='embeddings-bulk-job-detail'),

    # Training
    path('train/', TrainAllEmbeddingsView.as_view(), name='embeddings-train-all'),
    path('train/<uuid:student_id>/', TrainStudentEmbeddingView.as_view(), name='embeddings-train-student'),

    # Status & deletion
    path('status/', EmbeddingStatusView.as_view(), name='embeddings-status'),
    path('<uuid:student_id>/', DeleteStudentEmbeddingView.as_view(), name='embeddings-delete'),

    # Phase C7 & Phase 6 — consent policy / two-step erasure / deletion receipts / DPA / retention
    path('consent-policy/', ConsentPolicyListView.as_view(), name='embeddings-consent-policy'),
    path('students/<uuid:student_id>/erase-preview/', AdminErasePreviewView.as_view(), name='embeddings-student-erase-preview'),
    path('students/<uuid:student_id>/erase/', AdminDeleteStudentDataView.as_view(), name='embeddings-student-erase'),
    path('deletion-receipts/', DeletionReceiptListView.as_view(), name='embeddings-deletion-receipts'),
    path('deletion-receipts/<str:receipt_number>/export/', DeletionReceiptExportView.as_view(), name='embeddings-deletion-receipt-export'),
    path('deletion-receipts/<str:receipt_number>/', DeletionReceiptDetailView.as_view(), name='embeddings-deletion-receipt-detail'),
    path('dpa/', DPAStatusView.as_view(), name='embeddings-dpa'),
    path('dpa/acknowledge/', DPAAcknowledgeView.as_view(), name='embeddings-dpa-acknowledge'),
    path('retention/', RetentionConfigView.as_view(), name='embeddings-retention'),
]
