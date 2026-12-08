from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class CableProduct(TimeStampedModel):
    product_archive_id = models.BigIntegerField(unique=True)
    label = models.CharField(max_length=255)
    product_brand = models.CharField(max_length=255, blank=True)
    product_model = models.CharField(max_length=255, blank=True)
    abbr = models.CharField(max_length=255, blank=True)
    category_a = models.CharField(max_length=128, db_index=True)
    category_b = models.CharField(max_length=128, db_index=True)
    kingdee_code = models.CharField(max_length=128, blank=True)
    product_images = models.JSONField(default=list, blank=True)
    plan_para = models.TextField(blank=True)
    spec_text = models.CharField(max_length=512, blank=True)
    length_m = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    quantity_unit = models.CharField(max_length=32, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    distributor_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    budget_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    comments = models.TextField(blank=True)
    phase = models.IntegerField(db_index=True)
    archive_updated_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "cable_mall_cableproduct"
        ordering = ["category_a", "category_b", "product_archive_id"]

    def __str__(self):
        return f"{self.abbr or self.label} ({self.product_model})"
