from django.db import models
from django.utils import timezone


class LiveCatalogManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class CustomProductTree(models.Model):
    PRODUCT_TYPE_HARDWARE = "hardware"
    PRODUCT_TYPE_SOFTWARE = "software"
    PRODUCT_TYPE_CHOICES = (
        (PRODUCT_TYPE_HARDWARE, "硬件"),
        (PRODUCT_TYPE_SOFTWARE, "软件"),
    )

    tree_no = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    product_type = models.CharField(
        max_length=16,
        choices=PRODUCT_TYPE_CHOICES,
        default=PRODUCT_TYPE_HARDWARE,
    )
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveCatalogManager()
    all_objects = models.Manager()

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_custom_product_trees"
        ordering = ["sort_order", "name", "id"]
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        indexes = [
            models.Index(fields=["is_active", "sort_order"], name="idx_dev_custom_tree_active"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(product_type__in=("hardware", "software")),
                name="chk_dev_custom_tree_product_type",
            ),
        ]


class CustomProductNode(models.Model):
    KIND_DOMAIN = "domain"
    KIND_DIRECTORY = "directory"
    KIND_PRODUCT = "product"
    KIND_CHOICES = (
        (KIND_DOMAIN, "产品域"),
        (KIND_DIRECTORY, "目录"),
        (KIND_PRODUCT, "产品"),
    )

    tree = models.ForeignKey(
        CustomProductTree,
        on_delete=models.CASCADE,
        related_name="nodes",
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    name = models.CharField(max_length=255)
    level_label = models.CharField(max_length=64, blank=True, default="")
    depth = models.PositiveIntegerField(default=0)
    path_key = models.CharField(max_length=2048, blank=True, default="")
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    abbreviation = models.CharField(max_length=128, blank=True, default="")
    model = models.CharField(max_length=128, blank=True, default="")
    internal_code = models.CharField(max_length=128, blank=True, default="")
    brand = models.CharField(max_length=128, blank=True, default="")
    lifecycle = models.CharField(max_length=64, blank=True, default="")
    cover_storage_key = models.CharField(max_length=500, blank=True, default="")
    cover_original_name = models.CharField(max_length=255, blank=True, default="")
    cover_content_type = models.CharField(max_length=128, blank=True, default="")
    cover_size_bytes = models.PositiveBigIntegerField(default=0)

    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveCatalogManager()
    all_objects = models.Manager()

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_custom_product_nodes"
        ordering = ["sort_order", "name", "id"]
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        indexes = [
            models.Index(fields=["tree", "parent", "sort_order"], name="idx_dev_custom_node_parent"),
            models.Index(fields=["tree", "kind", "is_active"], name="idx_dev_custom_node_kind"),
            models.Index(fields=["tree", "path_key"], name="idx_dev_custom_node_path"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["tree", "name"],
                condition=models.Q(parent__isnull=True, deleted_at__isnull=True),
                name="uniq_dev_custom_root_name",
            ),
            models.UniqueConstraint(
                fields=["tree", "parent", "name"],
                condition=models.Q(parent__isnull=False, deleted_at__isnull=True),
                name="uniq_dev_custom_sibling_name",
            ),
            models.UniqueConstraint(
                fields=["tree", "internal_code"],
                condition=~models.Q(internal_code="") & models.Q(deleted_at__isnull=True),
                name="uniq_dev_custom_product_code",
            ),
        ]

    @property
    def path_ids(self):
        return [int(value) for value in self.path_key.strip("/").split("/") if value]

    @property
    def is_effectively_active(self):
        if self.deleted_at or self.tree.deleted_at or not self.tree.is_active or not self.is_active:
            return False
        ancestor_ids = self.path_ids[:-1]
        return not self.__class__.all_objects.filter(pk__in=ancestor_ids).filter(
            models.Q(is_active=False) | models.Q(deleted_at__isnull=False)
        ).exists()


class SoftwareProductArchiveLink(models.Model):
    product = models.ForeignKey(
        CustomProductNode, on_delete=models.CASCADE, related_name="archive_links",
    )
    scope_key = models.CharField(max_length=64)
    scope = models.JSONField(default=dict)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_software_product_archive_links"
        ordering = ["id"]
        constraints = [models.UniqueConstraint(
            fields=["product", "scope_key"], name="uniq_dev_software_archive_scope",
        )]


class ProductComment(models.Model):
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SOURCE_CHOICES = (
        (PRODUCT_SOURCE_ARCHIVE, "产品档案"),
        (PRODUCT_SOURCE_CUSTOM, "自定义产品树"),
    )

    product_source = models.CharField(max_length=16, choices=PRODUCT_SOURCE_CHOICES)
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_product = models.ForeignKey(
        CustomProductNode,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    product_name_snapshot = models.CharField(max_length=255)
    content = models.TextField()
    author_user_id = models.CharField(max_length=64)
    author_name_snapshot = models.CharField(max_length=128)
    author_actor_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_product_comments"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["product_source", "product_archive_id", "deleted_at", "created_at"],
                name="idx_dev_comment_archive",
            ),
            models.Index(
                fields=["custom_product", "deleted_at", "created_at"],
                name="idx_dev_comment_custom",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        product_source="archive",
                        product_archive_id__isnull=False,
                        custom_product__isnull=True,
                    )
                    | models.Q(
                        product_source="custom",
                        product_archive_id__isnull=True,
                        custom_product__isnull=False,
                    )
                ),
                name="chk_dev_comment_target",
            ),
        ]


class ProductCommentAcceptance(models.Model):
    comment = models.ForeignKey(
        ProductComment,
        on_delete=models.CASCADE,
        related_name="acceptances",
    )
    acceptor_user_id = models.CharField(max_length=64)
    acceptor_name_snapshot = models.CharField(max_length=128)
    acceptor_actor_user_id = models.CharField(max_length=64)
    accepted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_product_comment_acceptances"
        ordering = ["accepted_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["comment", "acceptor_actor_user_id"],
                name="uniq_dev_comment_accept_actor",
            ),
        ]


__all__ = [
    "CustomProductNode",
    "CustomProductTree",
    "ProductComment",
    "ProductCommentAcceptance",
]
