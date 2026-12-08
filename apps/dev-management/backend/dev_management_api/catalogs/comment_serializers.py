from rest_framework import serializers

from .models import ProductComment, ProductCommentAcceptance


class ProductCommentTargetSerializer(serializers.Serializer):
    productSource = serializers.ChoiceField(choices=ProductComment.PRODUCT_SOURCE_CHOICES)
    productId = serializers.IntegerField(min_value=1)


class ProductCommentSearchSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class ProductCommentListSerializer(ProductCommentTargetSerializer, ProductCommentSearchSerializer):
    pass


class ProductCommentCreateSerializer(ProductCommentTargetSerializer):
    content = serializers.CharField(max_length=2000, trim_whitespace=True, allow_blank=False)


class ProductCommentAcceptorSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source="acceptor_user_id")
    name = serializers.CharField(source="acceptor_name_snapshot")
    acceptedAt = serializers.DateTimeField(source="accepted_at")

    class Meta:
        model = ProductCommentAcceptance
        fields = ("userId", "name", "acceptedAt")
        read_only_fields = fields


class ProductCommentSerializer(serializers.ModelSerializer):
    productSource = serializers.CharField(source="product_source")
    productId = serializers.SerializerMethodField()
    productName = serializers.CharField(source="product_name_snapshot")
    authorUserId = serializers.CharField(source="author_user_id")
    authorName = serializers.CharField(source="author_name_snapshot")
    createdAt = serializers.DateTimeField(source="created_at")
    status = serializers.SerializerMethodField()
    acceptors = ProductCommentAcceptorSerializer(source="acceptances", many=True, read_only=True)
    acceptedByUserId = serializers.SerializerMethodField()
    acceptedByName = serializers.SerializerMethodField()
    acceptedAt = serializers.SerializerMethodField()
    acceptedByMe = serializers.SerializerMethodField()
    canAccept = serializers.SerializerMethodField()
    canComplete = serializers.SerializerMethodField()
    canDelete = serializers.SerializerMethodField()
    isOwn = serializers.SerializerMethodField()

    class Meta:
        model = ProductComment
        fields = (
            "id", "productSource", "productId", "productName", "content",
            "authorUserId", "authorName", "createdAt", "status",
            "acceptors", "acceptedByUserId", "acceptedByName", "acceptedAt", "acceptedByMe",
            "canAccept", "canComplete", "canDelete", "isOwn",
        )
        read_only_fields = fields

    def get_productId(self, obj):
        return obj.product_archive_id or obj.custom_product_id

    def get_status(self, obj):
        from .comment_services import ProductCommentService

        return "accepted" if ProductCommentService.has_acceptances(obj) else "pending"

    @staticmethod
    def first_acceptance(obj):
        from .comment_services import ProductCommentService

        records = ProductCommentService.acceptance_records(obj)
        return records[0] if records else None

    def get_acceptedByUserId(self, obj):
        acceptance = self.first_acceptance(obj)
        return acceptance.acceptor_user_id if acceptance else ""

    def get_acceptedByName(self, obj):
        acceptance = self.first_acceptance(obj)
        return acceptance.acceptor_name_snapshot if acceptance else ""

    def get_acceptedAt(self, obj):
        acceptance = self.first_acceptance(obj)
        if not acceptance:
            return None
        return ProductCommentAcceptorSerializer().fields["acceptedAt"].to_representation(
            acceptance.accepted_at
        )

    def get_acceptedByMe(self, obj):
        from .comment_services import ProductCommentService

        request = self.context.get("request")
        return bool(request and ProductCommentService.is_accepted_by_reader(obj, request))

    def get_canAccept(self, obj):
        from .comment_services import ProductCommentService

        request = self.context.get("request")
        return bool(request and ProductCommentService.can_accept(obj, request))

    def get_canComplete(self, obj):
        from .comment_services import ProductCommentService

        request = self.context.get("request")
        return bool(request and ProductCommentService.can_complete(obj, request))

    def get_canDelete(self, obj):
        from .comment_services import ProductCommentService

        request = self.context.get("request")
        return bool(request and ProductCommentService.can_delete(obj, request))

    def get_isOwn(self, obj):
        from .comment_services import ProductCommentService

        request = self.context.get("request")
        return bool(request and ProductCommentService.is_own(obj, request))
