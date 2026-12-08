from django.contrib import admin

from .models import (
    ProductArchiveBomPermission,
    ProductArchiveBomGroup,
    ProductArchiveCategory,
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveCertificateProduct,
    ProductArchiveDomainFieldConfig,
    ProductArchiveFieldDefinition,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveParameter,
    ProductArchiveProductBomCombination,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
    ProductArchiveProductParameter,
    ProductArchiveProduct,
    ProductArchiveSensitiveWord,
)


@admin.register(ProductArchiveProduct)
class ProductArchiveProductAdmin(admin.ModelAdmin):
    list_display = ("id", "kingdee_code", "name", "product_domain", "level_two", "category", "status", "updated_at")
    search_fields = ("kingdee_code", "name", "short_name", "model", "brand")
    list_filter = ("product_domain", "level_two", "status")


@admin.register(ProductArchiveParameter)
class ProductArchiveParameterAdmin(admin.ModelAdmin):
    list_display = ("code", "tag", "updated_at")
    search_fields = ("code", "bid", "tender", "scheme")
    list_filter = ("tag",)


@admin.register(ProductArchiveProductParameter)
class ProductArchiveProductParameterAdmin(admin.ModelAdmin):
    list_display = ("code", "product_id", "source_parameter_id", "tag", "updated_at")
    search_fields = ("code", "product_id", "source_parameter_id", "bid", "tender", "scheme")
    list_filter = ("tag",)


@admin.register(ProductArchiveSensitiveWord)
class ProductArchiveSensitiveWordAdmin(admin.ModelAdmin):
    list_display = ("word", "updated_by", "updated_at")
    search_fields = ("word", "normalized_word", "created_by", "updated_by")


@admin.register(ProductArchiveProductBomCombination)
class ProductArchiveProductBomCombinationAdmin(admin.ModelAdmin):
    list_display = ("product_id", "bom_group_id", "name", "sort_order", "updated_by", "updated_at")
    search_fields = ("product_id", "name", "bom_group__name", "created_by", "updated_by")
    list_filter = ("bom_group",)


@admin.register(ProductArchiveProductOptionalGroup)
class ProductArchiveProductOptionalGroupAdmin(admin.ModelAdmin):
    list_display = ("product_id", "name", "selection_type", "required", "sort_order", "updated_at")
    search_fields = ("product_id", "name")
    list_filter = ("selection_type", "required")


@admin.register(ProductArchiveProductOptionalItem)
class ProductArchiveProductOptionalItemAdmin(admin.ModelAdmin):
    list_display = ("group_id", "option_product_id", "quantity", "sort_order", "updated_at")
    search_fields = ("group_id", "option_product_id")


@admin.register(ProductArchiveBomGroup)
class ProductArchiveBomGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "updated_by", "updated_at")
    search_fields = ("name", "created_by", "updated_by")


@admin.register(ProductArchiveBomPermission)
class ProductArchiveBomPermissionAdmin(admin.ModelAdmin):
    list_display = ("key", "updated_by", "updated_at")
    search_fields = ("key", "updated_by")


@admin.register(ProductArchiveCertificate)
class ProductArchiveCertificateAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "material_type", "product_type", "owner_product_id", "status", "updated_at")
    search_fields = ("code", "name", "product_type", "owner_product_id")
    list_filter = ("material_type", "product_type", "status")


@admin.register(ProductArchiveCertificateProduct)
class ProductArchiveCertificateProductAdmin(admin.ModelAdmin):
    list_display = ("certificate_id", "product_id", "is_owner", "sort_order", "updated_at")
    search_fields = ("certificate_id", "product_id")
    list_filter = ("is_owner",)


@admin.register(ProductArchiveCategoryTree)
class ProductArchiveCategoryTreeAdmin(admin.ModelAdmin):
    list_display = ("key", "updated_at")
    search_fields = ("key",)


@admin.register(ProductArchiveCategory)
class ProductArchiveCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "key", "name", "level", "parent_id", "sort_order", "updated_at")
    search_fields = ("key", "name")
    list_filter = ("level",)


@admin.register(ProductArchiveHistory)
class ProductArchiveHistoryAdmin(admin.ModelAdmin):
    list_display = ("code", "target_type", "target_id", "action", "operator", "time_text")
    search_fields = ("code", "target_id", "action", "operator")
    list_filter = ("target_type",)


@admin.register(ProductArchiveFieldDefinition)
class ProductArchiveFieldDefinitionAdmin(admin.ModelAdmin):
    list_display = ("key", "label", "field_type", "is_system", "enabled", "sort_order", "updated_at")
    search_fields = ("key", "label")
    list_filter = ("is_system", "enabled", "field_type")


@admin.register(ProductArchiveDomainFieldConfig)
class ProductArchiveDomainFieldConfigAdmin(admin.ModelAdmin):
    list_display = ("key", "updated_at")
    search_fields = ("key",)


@admin.register(ProductArchiveFieldPermissionGroup)
class ProductArchiveFieldPermissionGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "enabled", "sort_order", "updated_by", "updated_at")
    search_fields = ("name", "created_by", "updated_by")
    list_filter = ("enabled",)
